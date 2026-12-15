"""python chart.py data.csv style.json plot.svg"""
import csv,json,math,sys,hashlib
from pathlib import Path
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt


def verify_svg(file,rows,limits,mode):
    """Read exported geometry through the SVG plot clip and linear data limits."""
    import re
    from xml.etree.ElementTree import parse
    root=parse(file)
    rect=root.find('.//{*}clipPath/{*}rect')
    if rect is None:raise ValueError('missing plot rectangle')
    left,top,width,height=[float(rect.get(k)) for k in ('x','y','width','height')]
    (xmin,xmax),(ymin,ymax)=limits
    groups={node.get('id'):node for node in root.iter() if 'id' in node.attrib}
    def path(group):
        cmd=group.find('{*}path').get('d')
        return [(float(a),float(b)) for a,b in re.findall(r'[ML]\s*([-\d.eE+]+)\s+([-\d.eE+]+)',cmd)]
    def check(x,y,u,v):
        px=left+(x-xmin)*width/(xmax-xmin)
        py=top+(ymax-y)*height/(ymax-ymin)
        if not all(math.isfinite(z) for z in (px,py,u,v)) or max(abs(px-u),abs(py-v))>.002:
            raise ValueError('geometry mismatch '+key)
    for key,row in rows.items():
        if (key in groups)!=('plotted' in row) or (key+'-error' in groups)!=('endpoints' in row):
            raise ValueError('SVG mismatch '+key)
        if 'plotted' not in row:continue
        x,y=row['plotted']
        if mode=='bar':
            a,b,c,d=path(groups[key])
            u,v=(a[0]+b[0])/2,c[1]
            half=row['bar_width']/2
            for pt,dx,height_value in zip((a,b,c,d),(-half,half,half,-half),(0,0,y,y)):
                check(x+dx,height_value,*pt)
        else:
            mark=groups[key].find('.//{*}use')
            u,v=float(mark.get('x')),float(mark.get('y'))
        check(x,y,u,v)
        row['svg_xy_pt']=[u,v]
        if 'endpoints' in row:
            coords=path(groups[key+'-error'])
            if len(coords)!=2:raise ValueError('error segment '+key)
            for expected,point in zip(row['endpoints'],coords):check(x,expected,*point)

    if mode=='line':
        names=list(dict.fromkeys(r['series'] for r in rows.values()))
        for j,name in enumerate(names):
            group=groups[f'trend-{j}']
            coords=path(group)
            commands=re.findall('[ML]',group.find('{*}path').get('d'))
            expected=[]
            move=True
            for row in rows.values():
                if row['series']!=name:continue
                if 'plotted' not in row:move=True;continue
                expected.append(('M' if move else 'L',row['plotted']))
                move=False
            if commands!=[v[0] for v in expected] or len(coords)!=len(expected):raise ValueError('line continuity '+name)
            for (_,point),xy in zip(expected,coords):check(*point,*xy)

def chart(csvfile,c,out):
    mpl.rcParams.update({'path.simplify':False,'svg.fonttype':'none','pdf.fonttype':42,'font.family':c.get('font','DejaVu Sans'),'font.size':c.get('pt',11)})
    fig,ax=plt.subplots(figsize=c['inches'],layout='constrained')
    series={}
    with csvfile.open(encoding='utf-8-sig',newline='') as f:
        for i,r in enumerate(csv.DictReader(f),2):
            if not r['source'].strip() or not r['series'].strip(): raise ValueError(i)
            series.setdefault(r['series'],[]).append((i,r))
    if not series or set(series)!=set(c['colors']): raise ValueError('legend mismatch')
    log={}
    mode=c['kind']
    if mode not in ('scatter','line','bar'): raise ValueError(mode)
    if mode=='bar':
        centers=sorted({float(r['x']) for rows in series.values() for _,r in rows})
        if not math.isfinite(c['group_width']) or any(b-a+1e-12<c['group_width'] for a,b in zip(centers,centers[1:])):
            raise ValueError('overlapping bar groups')
    for k,(name,rows) in enumerate(series.items()):
        color=c['colors'][name]
        xs,ys=[],[]
        first=True
        for i,r in rows:
            key=f'row-{i}'
            log[key]=dict(r)
            x=float(r['x'])
            if not math.isfinite(x): raise ValueError(key)
            if mode=='line' and xs and x<=xs[-1]: raise ValueError('check line ordering')
            if mode=='bar' and (x in xs or c['group_width']<=0): raise ValueError('duplicate or invalid bar position')
            xs.append(x)
            if r['y'].strip() in ('','NA'):
                if any(r.get(k,'').strip() not in ('','NA') for k in ('low','high','error')):raise ValueError('interval without value')
                ys.append(math.nan)
                log[key]['omitted']='missing'
                continue
            y=float(r['y'])
            if not math.isfinite(y): raise ValueError(key)
            ys.append(y)
            label=name if first else '_nolegend_'
            first=False
            if mode=='bar':
                width=c['group_width']/len(series)
                x+=width*(k-(len(series)-1)/2)
                log[key]['bar_width']=width
                mark=ax.bar(x,y,width,color=color,label=label)[0]
            else:
                mark,=ax.plot(x,y,marker='os^DvP'[k%6],linestyle='none',ms=7,color=color,label=label)
            mark.set_gid(key)
            log[key]['plotted']=[x,y]
            def optional(key):
                value=(r.get(key) or '').strip()
                return '' if value=='NA' else value
            lo,hi=optional('low'),optional('high')
            if lo or hi:
                if not (lo and hi and c.get('error_type')) or optional('error'): raise ValueError('ambiguous interval')
                low,high=float(lo),float(hi)
                if not (math.isfinite(low) and math.isfinite(high) and low<=y<=high): raise ValueError('interval bounds')
                e=ax.errorbar(x,y,[[y-low],[high-y]],fmt='none',ecolor=color,capsize=3)
                e.lines[2][0].set_gid(key+'-error')
                log[key]['endpoints']=[low,high]
            elif optional('error'):
                err=float(r['error'])
                if not c.get('error_type') or not math.isfinite(err) or err<0: raise ValueError('error definition')
                log[key]['endpoints']=[y-err,y+err]
                e=ax.errorbar(x,y,err,fmt='none',ecolor=color,capsize=3)
                e.lines[2][0].set_gid(key+'-error')
        if first: raise ValueError('empty series '+name)
        if mode=='line': ax.plot(xs,ys,color=color,zorder=1,gid=f'trend-{k}')
    ax.set(xlabel=c['xlabel'],ylabel=c['ylabel'],title=c.get('title',''))
    if 'ticks' in c: ax.set_xticks([float(x) for x in c['ticks']],list(c['ticks'].values()))
    ax.spines[['top','right']].set_visible(False)
    ax.grid(axis='y',alpha=.18)
    ax.set_axisbelow(True)
    ax.legend(frameon=False,title=c.get('error_type'))
    fig.savefig(out.with_suffix('.svg'),dpi=c['dpi'])
    limits=[list(ax.get_xlim()),list(ax.get_ylim())]
    verify_svg(out.with_suffix('.svg'),log,limits,mode)
    for ext in ('.pdf','.png'): fig.savefig(out.with_suffix(ext),dpi=c['dpi'])
    out.with_suffix('.map.json').write_text(json.dumps(dict(limits=limits,style=c,rows=log,input_sha256=hashlib.sha256(csvfile.read_bytes()).hexdigest()),ensure_ascii=False,indent=2),encoding='utf8')
    plt.close(fig)

if __name__=='__main__':
    chart(Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_text(encoding='utf8')),Path(sys.argv[3]))
