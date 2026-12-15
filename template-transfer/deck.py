"""python deck.py deck.pptx  OR  python deck.py plan.json output.pptx"""
from pathlib import Path
import json,sys
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
import math,re,hashlib
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

def chart_data(c):
    data=CategoryChartData()
    data.categories=c['categories']
    require(c['categories'] and c['series'],'empty chart')
    for title,values in c['series'].items():
        require(len(values)==len(c['categories']) and all(v is None or math.isfinite(v) for v in values),'invalid chart series')
        data.add_series(title,values)
    return data
from pptx.util import Inches
from pptx.enum.shapes import MSO_SHAPE_TYPE as Type

def require(ok,message):
    if not ok: raise ValueError(message)

def chart_values(ch):
    return dict(categories=[v.label for v in ch.plots[0].categories],series=[dict(name=v.name,values=list(v.values)) for v in ch.series])

def describe(s):
    info=dict(id=s.shape_id,name=s.name,kind=str(s.shape_type),box=[round((v or 0)/914400,3) for v in (s.left,s.top,s.width,s.height)])
    if s.is_placeholder: info.update(idx=s.placeholder_format.idx,role=str(s.placeholder_format.type))
    if s.has_text_frame: info['text']=s.text
    if s.has_chart:
        try: info['chart']=chart_values(s.chart)
        except (AttributeError,ValueError,TypeError):info['chart']='inspect unsupported plot manually'
    if s.has_table: info['table']=[[c.text for c in row.cells] for row in s.table.rows]
    if s.shape_type==Type.PICTURE: info['crop']=[s.crop_left,s.crop_top,s.crop_right,s.crop_bottom]
    if s.shape_type==Type.GROUP: info['children']=[describe(x) for x in s.shapes]
    return info

def inventory(p):
    return dict(inches=[p.slide_width/914400,p.slide_height/914400],
        masters=[[dict(layout=l.name,slots=[describe(s) for s in l.placeholders]) for l in m.slide_layouts] for m in p.slide_masters],
        pages=[dict(layout=s.slide_layout.name,objects=[describe(q) for q in s.shapes]) for s in p.slides])

def by_id(slide,key):
    obj,=[s for s in slide.shapes if s.shape_id==key]
    return obj

def assign(shape,text):
    require(shape.has_text_frame and isinstance(text,str),'non-text slot')
    # Preserve the placeholder and inherited paragraph styles.
    paragraphs=shape.text_frame.paragraphs
    if len(paragraphs)==1 and len(paragraphs[0].runs)==1 and '\n' not in text:
        paragraphs[0].runs[0].text=text
    else: shape.text_frame.text=text

def template_link(slide):
    layout=slide.slide_layout
    master=layout.slide_master
    theme=master.part.part_related_by(RT.THEME)
    return dict(master=str(master.part.partname),layout=str(layout.part.partname),
                layout_name=layout.name,master_sha256=hashlib.sha256(master.part.blob).hexdigest(),
                layout_sha256=hashlib.sha256(layout.part.blob).hexdigest(),theme_sha256=hashlib.sha256(theme.blob).hexdigest(),
                slots={s.placeholder_format.idx:str(s.placeholder_format.type) for s in layout.placeholders})

def error_bars(chart):
    from lxml import etree
    return [[etree.tostring(e,method='c14n',exclusive=True) for e in series._element.xpath('./c:errBars')] for series in chart.series]

def copy_errors(original,target):
    from copy import deepcopy
    from pptx.oxml.ns import qn
    for src,dst in zip(original.series,target.series,strict=True):
        for node in src._element.xpath('./c:errBars'):
            require(node.find('.//'+qn('c:numRef')) is None and all(v.get('val')!='cust' for v in node.iter(qn('c:errValType'))),'custom error bars need native migration')
            at=next(j for j,v in enumerate(dst._element) if v.tag in (qn('c:cat'),qn('c:val')))
            dst._element.insert(at,deepcopy(node))

def build(c,dest):
    ref=Path(c['base'])
    require(dest.resolve()!=ref.resolve(),'protect original')
    p=Presentation(ref)
    original=len(p.slides)
    before=Presentation(ref) if c['mode']=='edit' else None
    require(c.get('reserve',0)>=0 and c['count']>0,'reserve or count')
    mode=c['mode']
    require(mode in ('edit','new','transfer'),'mode')
    source=None
    if mode=='transfer':
        require(dest.resolve()!=Path(c['source_deck']).resolve(),'protect source deck')
        source=Presentation(c['source_deck'])
    if mode!='edit':
        # Use a copy of the target template. Remove example pages only.
        for sid in list(p.slides._sldIdLst):
            p.part.drop_rel(sid.rId)
            p.slides._sldIdLst.remove(sid)
    pending={(i,s.shape_id) for i,page in enumerate(source.slides,1) for s in page.shapes if not (s.is_placeholder and s.has_text_frame and not s.text.strip())} if source is not None else set()
    transferred=[]
    elapsed=c.get('reserve',0)
    log=[]
    seen=set()
    for j,item in enumerate(c['pages'],1):
        num=item.get('page',j)
        require(0<num<=c['count'] and num not in seen,'page number')
        seen.add(num)
        require(num==j and (mode=='edit' or item.get('notes','').strip()),'supply ordered pages and speaker notes')
        if mode=='edit': slide=p.slides[num-1]
        else:
            require(num==j,'page order')
            slide=p.slides.add_slide(p.slide_masters[item.get('master',0)].slide_layouts[item['layout']])
        link=template_link(slide)
        diff=[]
        for rule in item.get('conversions',[]):
            require(rule['factor']>0 and len(rule['old'])==len(rule['new']) and rule['old'] and all(math.isclose(a*rule['factor'],b) for a,b in zip(rule['old'],rule['new'])),'unit conversion')
            require(rule['source'].strip() and rule['checked'],'check dependent objects')
        for change in item.get('chart_updates',[]):
            obj=by_id(slide,change['id'])
            require(obj.has_chart and [s.name for s in obj.chart.series]==change['before_names'],'chart target')
            require(len(obj.chart.plots)==1,'single category chart required')
            actual=chart_values(obj.chart)
            if 'before_data' in change:require(actual==change['before_data'],'stale chart data')
            obj.chart.replace_data(chart_data(change))
            axis=obj.chart.value_axis
            if 'axis_factor' in change:
                scale=change['axis_factor']
                require(math.isfinite(scale) and scale>0,'invalid axis factor')
                for k in ('minimum_scale','maximum_scale','major_unit','minor_unit'):
                    value=getattr(axis,k)
                    if value is not None:setattr(axis,k,value*scale)
            if 'number_format' in change:axis.tick_labels.number_format=change['number_format']
            for series in obj.chart.series:
                for val in series.values:
                    if val is not None:
                        require((axis.minimum_scale is None or val>=axis.minimum_scale) and (axis.maximum_scale is None or val<=axis.maximum_scale),'value outside fixed axis')
            if change.get('unit'):
                obj.chart.value_axis.has_title=True
                obj.chart.value_axis.axis_title.text_frame.text=change['unit']
            diff.append(dict(id=obj.shape_id,updated='series',source=change['source']))
        for op in item.get('cells',[]):
            obj=by_id(slide,op['id'])
            require(obj.has_table and 0<=op['row']<len(obj.table.rows) and 0<=op['col']<len(obj.table.columns),'table target')
            cell=obj.table.cell(op['row'],op['col'])
            require(not cell.is_spanned and cell.text==op['before'],'stale table cell')
            runs=cell.text_frame.paragraphs[0].runs
            if len(cell.text_frame.paragraphs)==1 and len(runs)==1:runs[0].text=op['after']
            else:cell.text=op['after']
            diff.append(dict(id=op['id'],row=op['row'],col=op['col'],before=op['before'],after=cell.text))
        for op in item.get('replace',[]):
            obj=by_id(slide,op['id'])
            require(obj.text==op['before'],'stale text')
            if 'run' in op:
                para,run=op['run']
                obj.text_frame.paragraphs[para].runs[run].text=op['after']
            else: assign(obj,op['after'])
            diff.append(dict(id=obj.shape_id,before=op['before'],after=obj.text))
        used=set()
        reserved=set()
        for key,value in item.get('slots',{}).items():
            obj=slide.placeholders[int(key)]
            if isinstance(value,dict):
                require(source is not None and 1<=value['page']<=len(source.slides),'missing source page')
                pending.discard((value['page'],value['id']))
                value=by_id(source.slides[value['page']-1],value['id']).text
            old=obj.text
            assign(obj,value)
            used.add(obj.shape_id)
            v=item['slots'][key]
            diff.append(dict(id=obj.shape_id,before=old,after=obj.text,slot=int(key),origin=[v['page'],v['id']] if isinstance(v,dict) else None))
        for asset in item.get('assets',[]):
            asset=dict(asset)
            origin=None
            if 'slot' in asset:
                require(asset['slot'] not in reserved,'occupied slot')
                reserved.add(asset['slot'])
                ph=slide.placeholders[asset['slot']]
                require(ph.shape_id not in used and not getattr(ph,'text',''),'occupied slot')
                used.add(ph.shape_id)
                x,y,w,h=ph.left,ph.top,ph.width,ph.height
            else: x,y,w,h=map(Inches,asset['box'])
            require(x>=0 and y>=0 and min(w,h)>0 and x+w<=p.slide_width+1 and y+h<=p.slide_height+1,'out of bounds')
            if 'origin' in asset:
                require(not any(k in asset for k in ('file','chart','table')),'ambiguous origin')
                page,ident=asset['origin']
                require(source is not None and 1<=page<=len(source.slides),'source object')
                origin=by_id(source.slides[page-1],ident)
                if origin.has_chart:
                    chart=origin.chart
                    require(not asset.get('original_axis_title') or chart.value_axis.has_title,'missing source axis title')
                    if chart.value_axis.has_title:
                        unit=chart.value_axis.axis_title.text_frame.text.strip()
                        require(unit==asset.get('original_axis_title',asset['unit']),'source axis title mismatch')
                    kinds={XL_CHART_TYPE.COLUMN_CLUSTERED:'bar',XL_CHART_TYPE.LINE_MARKERS:'line'}
                    require(chart.chart_type in kinds and len(chart.plots)==1,'manual chart migration required')
                    series={s.name:list(s.values) for s in chart.series}
                    require(len(series)==len(chart.series),'ambiguous series')
                    asset['chart']=dict(kind=kinds[chart.chart_type],categories=[v.label for v in chart.plots[0].categories],series=series,unit=asset.get('original_axis_title') or asset['unit'])
                elif origin.has_table:
                    asset['table']=[[cell.text for cell in row.cells] for row in origin.table.rows]
                elif origin.shape_type==Type.PICTURE:
                    from io import BytesIO
                    asset=dict(asset,file=BytesIO(origin.image.blob))
                else: raise ValueError('unsupported object, preserve separately')
                pending.discard((page,ident))
            if 'chart' in asset:
                desc=asset['chart']
                kind={'bar':XL_CHART_TYPE.COLUMN_CLUSTERED,'line':XL_CHART_TYPE.LINE_MARKERS}[desc['kind']]
                obj=slide.shapes.add_chart(kind,x,y,w,h,chart_data(desc))
                obj.chart.has_legend=True
                obj.chart.value_axis.has_title=True
                obj.chart.value_axis.axis_title.text_frame.text=desc['unit']
            elif 'table' in asset:
                data=asset['table']
                require(all(len(r)==len(data[0]) for r in data),'table row length')
                obj=slide.shapes.add_table(len(data),len(data[0]),x,y,w,h)
                for r,row in enumerate(data):
                    for col,val in enumerate(row): obj.table.cell(r,col).text=str(val)
            else:
                obj=slide.shapes.add_picture(asset['file'],x,y)
                if origin is not None:
                    obj.width,obj.height=origin.width,origin.height
                    for prop in ('crop_left','crop_top','crop_right','crop_bottom'):
                        setattr(obj,prop,getattr(origin,prop))
                f=min(w/obj.width,h/obj.height)
                obj.width,obj.height=round(obj.width*f),round(obj.height*f)
                obj.left,obj.top=x+(w-obj.width)//2,y+(h-obj.height)//2
            if origin is not None:
                if origin.has_chart:
                    copy_errors(origin.chart,obj.chart)
                    ticks=origin.chart.value_axis.tick_labels
                    if not ticks.number_format_is_linked:
                        obj.chart.value_axis.tick_labels.number_format=ticks.number_format
                    for key in ('minimum_scale','maximum_scale','major_unit','minor_unit','reverse_order'):
                        setattr(obj.chart.value_axis,key,getattr(origin.chart.value_axis,key))
                transferred.append((num,obj.shape_id,origin))
            if 'slot' in asset and mode!='edit':
                # Reuse template geometry; retain native text placeholders elsewhere.
                ph._element.getparent().remove(ph._element)
            obj.name=asset['source']
            diff.append(dict(id=obj.shape_id,added=obj.name,origin=asset.get('origin'),slot=asset.get('slot'),box=[int(x),int(y),int(w),int(h)]))
        require(item['source'].strip() and item['claim'].strip() and item['seconds']>0,'missing evidence or time')
        if 'notes' in item:
            require(item['notes'].strip(),'empty speaker notes')
            notes=[item['notes']]
            for k in ('question','transition','qa'):
                if item.get(k): notes.append(k+' — '+item[k])
            slide.notes_slide.notes_text_frame.text='\n'.join(notes+[item['source']])
        actual_notes=slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ''
        if mode!='edit' or 'notes' in item or c.get('require_notes'):
            require(actual_notes.strip(),'empty speaker notes')
        elapsed+=item['seconds']
        log.append(dict(page=num,start=elapsed-item['seconds'],end=elapsed,spoken=actual_notes,template=link,layout=slide.slide_layout.name,changes=diff,plan=item))
    require(len(seen)==c['count'],'include unchanged slides in timing')
    require(len(p.slides)==c['count'] and elapsed<=c['seconds'],'page or time budget')
    p.save(dest)
    verify=Presentation(dest)
    require(len(verify.slides)==c['count'],'reopen')
    dest.with_suffix('.notes.txt').write_text('\n\n'.join(f"{v['page']} [{v['start']}-{v['end']} s]\n{v['spoken']}" for v in log),encoding='utf8')
    for num,ident,origin in transferred:
        obj=by_id(verify.slides[num-1],ident)
        if origin.has_chart:
            require(error_bars(origin.chart)==error_bars(obj.chart),'error bars changed')
            ticks=origin.chart.value_axis.tick_labels
            if not ticks.number_format_is_linked:
                require(obj.chart.value_axis.tick_labels.number_format==ticks.number_format,'tick format changed')
            for key in ('minimum_scale','maximum_scale','major_unit','minor_unit','reverse_order'):
                require(getattr(obj.chart.value_axis,key)==getattr(origin.chart.value_axis,key),'changed chart axis')
            require(chart_values(obj.chart)==chart_values(origin.chart),'changed categories or series')
        if origin.has_table: require(describe(origin)['table']==describe(obj)['table'],'table migration mismatch')
        if origin.shape_type==Type.PICTURE:
            for prop in ('crop_left','crop_top','crop_right','crop_bottom'):
                require(abs(getattr(obj,prop)-getattr(origin,prop))<1e-5,'changed crop')
    for j,item in enumerate(c['pages']):
        page=verify.slides[j]
        require(template_link(page)==log[j]['template'],'master, layout or theme changed')
        for key,value in item.get('slots',{}).items():
            expected=by_id(source.slides[value['page']-1],value['id']).text if isinstance(value,dict) else value
            require(page.placeholders[int(key)].text==expected,'slot text changed')
        require((page.notes_slide.notes_text_frame.text if page.has_notes_slide else '')==log[j]['spoken'],'notes did not persist')
        for op in item.get('cells',[]):
            require(by_id(page,op['id']).table.cell(op['row'],op['col']).text==op['after'],'cell mismatch')
        for op in item.get('chart_updates',[]):
            ch=by_id(page,op['id']).chart
            require(chart_values(ch)==dict(categories=list(map(str,op['categories'])),series=[dict(name=k,values=v) for k,v in op['series'].items()]),'chart series mismatch')
            if 'axis_factor' in op and before is not None:
                old_axis=by_id(before.slides[j],op['id']).chart.value_axis
                for k in ('minimum_scale','maximum_scale','major_unit','minor_unit'):
                    value=getattr(old_axis,k)
                    if value is not None:require(math.isclose(getattr(ch.value_axis,k),value*op['axis_factor']),'axis scale mismatch')
            if 'number_format' in op:require(ch.value_axis.tick_labels.number_format==op['number_format'],'tick format')
            if op.get('unit'):require(ch.value_axis.axis_title.text_frame.text==op['unit'],'chart axis unit')
        if before is not None:
            prev=before.slides[j]
            touched={v['id'] for v in log[j]['changes']}
            if 'notes' not in item:
                require((prev.notes_slide.notes_text_frame.text if prev.has_notes_slide else '')==log[j]['spoken'],'unexpected note change')
            require(prev.slide_layout.part.partname==page.slide_layout.part.partname,'unexpected layout change')
            unchanged=[]
            for shape in prev.shapes:
                if shape.shape_id not in touched:
                    require(shape._element.xml==by_id(page,shape.shape_id)._element.xml,'unexpected shape change')
                    target=by_id(page,shape.shape_id)
                    if shape.has_chart:
                        require(shape.chart.part.blob==target.chart.part.blob,'unexpected chart XML')
                        def embedded(part):
                            return sorted(r.target_part.blob for r in part.rels.values() if not r.is_external)
                        require(embedded(shape.chart.part)==embedded(target.chart.part),'unexpected chart media')
                    if shape.shape_type==Type.PICTURE:require(shape.image.blob==target.image.blob,'unexpected image')
                    unchanged.append(shape.shape_id)
            log[j]['unchanged_ids']=unchanged
            if 'allowed_ids' in item:require(touched<=set(item['allowed_ids']),'edit outside scope')
            for op in item.get('replace',[]):
                if 'run' not in op: require(by_id(page,op['id']).text==op['after'],'replacement mismatch')
        for rule in item.get('conversions',[]):
            require(rule.get('targets') and all(by_id(page,v['id']).text==v['text'] for v in rule['targets']),'converted object mismatch')
        require(all(any(obj.name==key and (obj.has_chart or obj.has_table or obj.shape_type==Type.PICTURE) for obj in page.shapes) for key in item.get('required_assets',[])),'missing evidence object')
    report=dict(unmapped=sorted(pending),total_seconds=elapsed,mode=mode,base=str(ref),base_pages=original,audience=c['audience'],pages=log,unlisted=sorted(set(range(1,c['count']+1))-seen),actual=inventory(verify))
    report['migration']=[dict(page=e['page'],object=d['id'],origin=d['origin'],slot=d.get('slot'))
                         for e in log for d in e['changes'] if d.get('origin')]
    report['qa']=[dict(page=k+1,source=v['source'],answer=v['qa']) for k,v in enumerate(c['pages']) if v.get('qa')]
    report['review']=[]
    for entry,actual in zip(log,report['actual']['pages']):
        if not entry['spoken'].strip():report['review'].append([entry['page'],'no original notes'])
        if 'notes' in entry['plan']:
            text=' '.join(entry['plan'].get(k,'') for k in ('notes','transition'))
            cjk=len(re.findall(r'[\u3400-\u9fff]',text))
            words=len(re.findall(r"[A-Za-z0-9]+(?:[.'-][A-Za-z0-9]+)*",text))
            duration=cjk/3.6+words/2.1+entry['plan'].get('pause_seconds',0)
            entry['estimated_speech_seconds']=round(duration,1)
            if duration>entry['plan']['seconds']:report['review'].append([entry['page'],'rehearse and shorten'])
        for obj in actual['objects']:
            x,y,w,h=obj['box']
            if min(x,y)<-.01 or x+w>verify.slide_width/914400+.01 or y+h>verify.slide_height/914400+.01:
                report['review'].append([entry['page'],obj['id'],'outside slide'])
    dest.with_suffix('.map.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')

    require(not pending,'partial migration, see unmapped in map.json')

if __name__=='__main__':
    if len(sys.argv)==2: print(json.dumps(inventory(Presentation(sys.argv[1])),ensure_ascii=False,indent=2))
    else: build(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')),Path(sys.argv[2]))
