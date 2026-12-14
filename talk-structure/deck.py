"""python deck.py deck.pptx  OR  python deck.py plan.json output.pptx"""
from pathlib import Path
import json,sys
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
import math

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

def describe(s):
    info=dict(id=s.shape_id,name=s.name,kind=str(s.shape_type),box=[round((v or 0)/914400,3) for v in (s.left,s.top,s.width,s.height)])
    if s.is_placeholder: info.update(idx=s.placeholder_format.idx,role=str(s.placeholder_format.type))
    if s.has_text_frame: info['text']=s.text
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
    shape.text_frame.text=text

def build(c,dest):
    ref=Path(c['base'])
    require(dest.resolve()!=ref.resolve(),'protect original')
    p=Presentation(ref)
    original=len(p.slides)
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
    require(all(v.get('question','').strip() for v in c['pages']) and all(v.get('transition','').strip() for v in c['pages'][:-1]) and any(v.get('qa','').strip() for v in c['pages']),'incomplete talk plan')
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
        diff=[]
        for rule in item.get('conversions',[]):
            require(rule['factor']>0 and len(rule['old'])==len(rule['new']) and rule['old'] and all(math.isclose(a*rule['factor'],b) for a,b in zip(rule['old'],rule['new'])),'unit conversion')
            require(rule['source'].strip() and rule['checked'],'check dependent objects')
        for change in item.get('chart_updates',[]):
            obj=by_id(slide,change['id'])
            require(obj.has_chart and [s.name for s in obj.chart.series]==change['before_names'],'chart target')
            obj.chart.replace_data(chart_data(change))
            diff.append(dict(id=obj.shape_id,updated='series',source=change['source']))
        for op in item.get('replace',[]):
            obj=by_id(slide,op['id'])
            require(obj.text==op['before'],'stale text')
            if 'run' in op:
                para,run=op['run']
                obj.text_frame.paragraphs[para].runs[run].text=op['after']
            else: assign(obj,op['after'])
            diff.append(dict(id=obj.shape_id,before=op['before'],after=obj.text))
        used=set()
        for key,value in item.get('slots',{}).items():
            obj=slide.placeholders[int(key)]
            if isinstance(value,dict):
                require(source is not None and 1<=value['page']<=len(source.slides),'missing source page')
                pending.discard((value['page'],value['id']))
                value=by_id(source.slides[value['page']-1],value['id']).text
            old=obj.text
            assign(obj,value)
            used.add(obj.shape_id)
            diff.append(dict(id=obj.shape_id,before=old,after=obj.text))
        for asset in item.get('assets',[]):
            origin=None
            if 'slot' in asset:
                ph=slide.placeholders[asset['slot']]
                require(ph.shape_id not in used and not getattr(ph,'text',''),'occupied slot')
                x,y,w,h=ph.left,ph.top,ph.width,ph.height
            else: x,y,w,h=map(Inches,asset['box'])
            require(x>=0 and y>=0 and min(w,h)>0 and x+w<=p.slide_width+1 and y+h<=p.slide_height+1,'out of bounds')
            if 'origin' in asset:
                page,ident=asset['origin']
                require(source is not None and 1<=page<=len(source.slides),'source object')
                origin=by_id(source.slides[page-1],ident)
                if origin.has_chart:
                    chart=origin.chart
                    kinds={XL_CHART_TYPE.COLUMN_CLUSTERED:'bar',XL_CHART_TYPE.LINE_MARKERS:'line'}
                    require(chart.chart_type in kinds and len(chart.plots)==1,'manual chart migration required')
                    series={s.name:list(s.values) for s in chart.series}
                    require(len(series)==len(chart.series),'ambiguous series')
                    asset['chart']=dict(kind=kinds[chart.chart_type],categories=[v.label for v in chart.plots[0].categories],series=series,unit=asset['unit'])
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
                    for key in ('minimum_scale','maximum_scale','major_unit','minor_unit','reverse_order'):
                        setattr(obj.chart.value_axis,key,getattr(origin.chart.value_axis,key))
                transferred.append((num,obj.shape_id,origin))
            obj.name=asset['source']
            diff.append(dict(id=obj.shape_id,added=obj.name))
        require(item['source'].strip() and item['claim'].strip() and item['seconds']>0,'missing evidence or time')
        if 'notes' in item:
            notes=[item['notes']]
            for k in ('question','transition','qa'):
                if item.get(k): notes.append(k+' — '+item[k])
            slide.notes_slide.notes_text_frame.text='\n'.join(notes+[item['source']])
        actual_notes=slide.notes_slide.notes_text_frame.text
        require(actual_notes.strip(),'empty speaker notes')
        elapsed+=item['seconds']
        log.append(dict(page=num,start=elapsed-item['seconds'],end=elapsed,spoken=actual_notes,layout=slide.slide_layout.name,changes=diff,plan=item))
    require(len(seen)==c['count'],'include unchanged slides in timing')
    require(len(p.slides)==c['count'] and elapsed<=c['seconds'],'page or time budget')
    p.save(dest)
    verify=Presentation(dest)
    require(len(verify.slides)==c['count'],'reopen')
    dest.with_suffix('.notes.txt').write_text('\n\n'.join(f"{v['page']} [{v['start']}-{v['end']} s]\n{v['spoken']}" for v in log),encoding='utf8')
    for num,ident,origin in transferred:
        obj=by_id(verify.slides[num-1],ident)
        if origin.has_chart:
            for key in ('minimum_scale','maximum_scale','major_unit','minor_unit','reverse_order'):
                require(getattr(obj.chart.value_axis,key)==getattr(origin.chart.value_axis,key),'changed chart axis')
            require([list(s.values) for s in obj.chart.series]==[list(s.values) for s in origin.chart.series],'changed data')
        if origin.shape_type==Type.PICTURE:
            for prop in ('crop_left','crop_top','crop_right','crop_bottom'):
                require(abs(getattr(obj,prop)-getattr(origin,prop))<1e-5,'changed crop')
    for j,item in enumerate(c['pages']):
        page=verify.slides[j]
        for rule in item.get('conversions',[]):
            require(rule.get('targets') and all(by_id(page,v['id']).text==v['text'] for v in rule['targets']),'converted object mismatch')
        require(all(any(obj.name==key and (obj.has_chart or obj.has_table or obj.shape_type==Type.PICTURE) for obj in page.shapes) for key in item.get('required_assets',[])),'missing evidence object')
    report=dict(unmapped=sorted(pending),total_seconds=elapsed,mode=mode,base=str(ref),base_pages=original,audience=c['audience'],pages=log,unlisted=sorted(set(range(1,c['count']+1))-seen),actual=inventory(verify))
    dest.with_suffix('.map.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')

    require(not pending,'partial migration, see unmapped in map.json')

if __name__=='__main__':
    if len(sys.argv)==2: print(json.dumps(inventory(Presentation(sys.argv[1])),ensure_ascii=False,indent=2))
    else: build(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')),Path(sys.argv[2]))
