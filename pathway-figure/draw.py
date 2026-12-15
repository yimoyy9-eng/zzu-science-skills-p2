"""python draw.py scene.json result.svg"""
import json, math, re, sys
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree

def add(p,tag,**kw):
    return SubElement(p,tag,{k.replace('_','-'):str(v) for k,v in kw.items()})

def require(test, label):
    if not test: raise ValueError(label)

def pattern(e):
    return e.get('dash') or ('7 5' if e.get('uncertain') or e['kind']=='association' else '')

def render(s,out):
    for e in s['edges']:
        kinds={'activate':'flow','inhibit':'inhibit','associate':'association','bind':'bind','transport':'flow','modify':'flow'}
        require(e.get('effect') in kinds,'invalid effect')
        require(e['kind']==kinds[e['effect']],'effect mismatch')
        if e.get('uncertain'): require('at' in e,'place uncertainty label')
    if 'entities' in s or s.get('check_evidence'):
        entities=s.get('entities',{})
        require(set(entities)=={n['id'] for n in s['nodes']},'entity coverage')
        for n in s['nodes']:
            require(entities[n['id']]==[n.get(k,'') for k in ('entity','label','state','parent','condition','source')],'entity mismatch '+n['id'])
        require('evidence' in s,'edge evidence missing')
    if 'evidence' in s:
        records=s['evidence']
        require(set(records)=={e['id'] for e in s['edges']},'unmatched evidence')
        for e in s['edges']:
            r=records[e['id']]
            require(r['locator'].strip() and r['locator']==e['source'],'source mismatch '+e['id'])
            require([e['start'][0],e['effect'],e['end'][0]]==r['relation'],'relation mismatch '+e['id'])
            require(r['certainty'] in ('reported','hypothesis') and
                    (r['certainty']=='hypothesis')==bool(e.get('uncertain')),'certainty mismatch '+e['id'])
    for k,n in enumerate(s['nodes']):
        x,y,a,b=n['box']
        for other in s['nodes'][:k]:
            u,v,c,d=other['box']
            if min(x+a,u+c)>max(x,u) and min(y+b,v+d)>max(y,v):
                require(n.get('overlap_reason') or other.get('overlap_reason'),'overlap '+n['id']+' '+other['id'])
    for e in s['edges']:
        require(e['start']!=e['end'],'coincident endpoints')

    compartments={r['id']:r['box'] for r in s.get('regions',[])}
    nodes={n['id']:n for n in s['nodes']}
    for n in s['nodes']:
        if compartments or n.get('parent') or s.get('require_compartments'):
            require(n.get('parent') in compartments,'unknown compartment '+n['id'])
            x,y,a,b=n['box']
            u,v,c,d=compartments[n['parent']]
            if n.get('boundary'):
                cross={'L':x<u<x+a,'R':x<u+c<x+a,'T':y<v<y+b,'B':y<v+d<y+b}
                side=n['boundary']
                require(a<c and b<d and side in cross and cross[side] and sum(cross.values())==1 and x<u+c and x+a>u and y<v+d and y+b>v,'boundary placement')
            else: require(u<=x and v<=y and u+c>=x+a and v+d>=y+b,'outside compartment '+n['id'])
    for e in s['edges']:
        a,b=[nodes[e[k][0]] for k in ('start','end')]
        if e['effect']=='transport':
            require(a.get('parent')!=b.get('parent') and a.get('entity') and a['entity']==b.get('entity'),'transport identity or compartment')
        if e['effect'] in ('modify','transport'): require(e.get('label','').strip(),'label process')
    w,h=s['size']
    root=Element('svg',xmlns='http://www.w3.org/2000/svg',width=str(w),height=str(h),viewBox=f'0 0 {w} {h}')
    add(root,'title').text=s['title']
    add(root,'rect',width=w,height=h,fill='white')
    ids={}
    def group(o):
        key=o['id']
        require(re.fullmatch('[A-Za-z][A-Za-z0-9_-]*',key) and key not in ids and o['source'].strip(),key)
        ids[key]=o
        g=add(root,'g',id=key,data_source=o['source'])
        add(g,'title').text=o['source']
        return g
    def caption(g,t,x,y,fs,anchor='middle'):
        require(0<=x<=w and 0<=y<=h,'label outside canvas')
        key=g.get('id')+'-label-'+str(len(g))
        require(key not in ids,'duplicate label id')
        ids[key]=dict(source=g.get('data-source'),text=t,parent=g.get('id'))
        add(g,'text',id=key,x=x,y=y,font_size=fs,font_family=s.get('font','DejaVu Sans'),text_anchor=anchor,fill='#172e46').text=t
    ports={}
    for n in s.get('regions',[])+s['nodes']:
        g=group(n)
        x,y,a,b=n['box']
        require(a>0 and b>0 and x>=0 and y>=0 and x+a<=w and y+b<=h,n['id']+' bounds')
        u,v=x+a/2,y+b/2
        ports[n['id']]={'L':(x,v),'R':(x+a,v),'T':(u,y),'B':(u,y+b)}
        style=dict(stroke=n.get('stroke','#146d70'),stroke_width=2,fill=n.get('fill','#e0f4f1'))
        shape=n.get('shape','box')
        if shape=='oval': add(g,'ellipse',cx=u,cy=v,rx=a/2,ry=b/2,**style)
        elif shape=='box': add(g,'rect',x=x,y=y,width=a,height=b,rx=n.get('radius',9),**style)
        elif shape=='path': add(g,'path',d=n['d'],**style)
        else: require(shape=='text',shape)
        fs=n.get('fs',20)
        lines=n['label'].split('\n')
        if n in s.get('regions',[]): caption(g,n['label'],x+12,y+fs+6,fs,'start')
        else:
            for i,line in enumerate(lines): caption(g,line,u,v+fs*(.34+1.17*(i-(len(lines)-1)/2)),fs)
    for e in s['edges']:
        g=group(e)
        color=e.get('stroke','#354862')
        start,end=[ports[q][p] for q,p in (e['start'],e['end'])]
        pts=[start,*e.get('via',[]),end]
        require(all(0<=x<=w and 0<=y<=h for x,y in pts),'route outside')
        require(all(tuple(a)!=tuple(b) for a,b in zip(pts,pts[1:])),'duplicate route point')
        kind=e['kind']
        require(kind in ('flow','inhibit','bind','association','line'),kind)
        for n in s['nodes']:
            if n['id'] not in (e['start'][0],e['end'][0]) and e.get('crossings',{}).get(n['id'],'').strip():continue
            l,t,a,b=n['box']
            for (x0,y0),(x1,y1) in zip(pts,pts[1:]):
                if n.get('shape') in ('oval','meter'):
                    u0,v0=(x0-l)*2/a-1,(y0-t)*2/b-1
                    du,dv=(x1-x0)*2/a,(y1-y0)*2/b
                    k=min(1,max(0,-(u0*du+v0*dv)/(du*du+dv*dv)))
                    require((u0+k*du)**2+(v0+k*dv)**2>=1-1e-9,'route crosses '+n['id'])
                    continue
                lo,hi=0,1
                for p,delta,left,right in ((x0,x1-x0,l,l+a),(y0,y1-y0,t,t+b)):
                    if not delta:
                        if not left<p<right:hi=-1
                    else:
                        near,far=sorted(((left-p)/delta,(right-p)/delta))
                        lo,hi=max(near,lo),min(far,hi)
                require(lo>=hi,'route crosses '+n['id'])
        line=add(g,'polyline',points=' '.join(f'{x},{y}' for x,y in pts),fill='none',stroke=color,stroke_width=3,stroke_linejoin='round')
        if pattern(e): line.set('stroke-dasharray',pattern(e))
        x,y=end
        dx,dy=x-pts[-2][0],y-pts[-2][1]
        require(math.hypot(dx,dy)>13,'short terminal segment')
        turn=f'translate({x} {y}) rotate({math.degrees(math.atan2(dy,dx))})'
        if kind=='flow': add(g,'path',d='M0 0 L-13 -6 L-13 6 Z',fill=color,transform=turn)
        if kind=='inhibit': add(g,'path',d='M-2 -10 L-2 10',stroke=color,stroke_width=4,transform=turn)
        if 'label' in e or e.get('uncertain'):
            label=e.get('label',e['effect'])
            if e.get('uncertain'): label=label.rstrip(' ?')+' ?'
            caption(g,label,*e['at'],e.get('fs',16))
    styles={}
    for e in s['edges']:
        key=e.get('medium',e.get('effect'))
        style=(e.get('stroke','#354862'),e['kind'],pattern(e))
        if e.get('uncertain'): key='? '+key
        require(key not in styles or styles[key]==style,'inconsistent legend '+str(key))
        styles[key]=style
    if styles:
        pitch=(w-48)/len(styles)
        require(pitch>=130 and all(n['box'][1]+n['box'][3]<=h-60 for n in s['nodes']+s.get('regions',[])),'allow footer for legend')
        for j,(key,(col,kind,dash)) in enumerate(styles.items()):
            x,y=26+pitch*j,h-31
            name=s.get('legend',{}).get(key,key)
            if key.startswith('? '): name='? '+s.get('legend',{}).get(key[2:],key[2:])
            g=group(dict(id='legend-'+str(j),source='encoding '+str(key),label=name,stroke=col,kind=kind,dash=dash))
            sym=add(g,'path',d=f'M{x} {y} h42',stroke=col,stroke_width=3,fill='none')
            if dash:sym.set('stroke-dasharray',dash)
            if kind=='flow':add(g,'path',d=f'M{x+42} {y} l-11 -5 v10 Z',fill=col)
            if kind=='inhibit':add(g,'path',d=f'M{x+42} {y-9} v18',stroke=col,stroke_width=4)
            caption(g,name,x+53,y+5,16,'start')
    ElementTree(root).write(out,encoding='utf-8',xml_declaration=True)
    out.with_suffix('.map.json').write_text(json.dumps(ids,ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':
    render(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')),Path(sys.argv[2]))
