"""python draw.py scene.json result.svg"""
import json, math, re, sys
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree

def add(p,tag,**kw):
    return SubElement(p,tag,{k.replace('_','-'):str(v) for k,v in kw.items()})

def require(test, label):
    if not test: raise ValueError(label)

def render(s,out):
    require({'question','method','evidence','conclusion'}<={n.get('role') for n in s['nodes']},'incomplete story')
    for n in s['nodes']:
        require(n['label'].strip(),'empty story content')
    for k,n in enumerate(s['nodes']):
        x,y,a,b=n['box']
        for other in s['nodes'][:k]:
            u,v,c,d=other['box']
            if min(x+a,u+c)>max(x,u) and min(y+b,v+d)>max(y,v):
                require(n.get('overlap_reason') or other.get('overlap_reason'),'overlap '+n['id']+' '+other['id'])
    for e in s['edges']:
        require(e['start']!=e['end'],'coincident endpoints')

    for n in s['nodes']:
        if 'bars' in n:
            require(n['box'][2]>100 and len(n['bars'])*24+14<=n['box'][3] and all(math.isfinite(v) for v in n['bars']),'unreadable bar geometry')
            require('values_by_label' in n and dict(zip(n['labels'],n['bars']))==n['values_by_label'] and len(set(n['labels']))==len(n['labels']),'label and value mismatch')
    for story in s.get('stories',[]):
        roles={n['id']:n['role'] for n in s['nodes']}
        require([roles.get(k) for k in story]==['question','method','evidence','conclusion'],'story order')
        links={(e['start'][0],e['end'][0]) for e in s['edges'] if e['kind']=='line'}
        require(all(pair in links for pair in zip(story,story[1:])),'disconnected evidence')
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
        if 'bars' in n:
            vals=n['bars']
            require(n['role']=='evidence' and vals and max(vals)>0 and min(vals)>=0 and len(vals)==len(n['labels']) and n['unit'],'bar values')
            step=(b-14)/len(vals)
            for k,val in enumerate(vals):
                top=y+7+k*step
                length=(a-100)*val/max(vals)
                add(g,'rect',x=x+12,y=top+4,width=length,height=step-8,fill='#196d79',data_value=val)
                caption(g,n['labels'][k]+' '+str(val)+' '+n['unit'],x+a-44,top+.68*step,15)
            continue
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
        if e.get('dash'): line.set('stroke-dasharray',e['dash'])
        if e.get('uncertain') or kind=='association': line.set('stroke-dasharray','7 5')
        x,y=end
        dx,dy=x-pts[-2][0],y-pts[-2][1]
        require(math.hypot(dx,dy)>13,'short terminal segment')
        turn=f'translate({x} {y}) rotate({math.degrees(math.atan2(dy,dx))})'
        if kind=='flow': add(g,'path',d='M0 0 L-13 -6 L-13 6 Z',fill=color,transform=turn)
        if kind=='inhibit': add(g,'path',d='M-2 -10 L-2 10',stroke=color,stroke_width=4,transform=turn)
        if 'label' in e: caption(g,e['label'],*e['at'],e.get('fs',16))
    ElementTree(root).write(out,encoding='utf-8',xml_declaration=True)
    out.with_suffix('.map.json').write_text(json.dumps(ids,ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':
    render(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')),Path(sys.argv[2]))
