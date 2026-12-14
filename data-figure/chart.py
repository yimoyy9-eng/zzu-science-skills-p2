"""python chart.py data.csv style.json plot.svg"""
import csv,json,math,sys
from pathlib import Path
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt

def chart(csvfile,c,out):
    mpl.rcParams.update({'svg.fonttype':'none','pdf.fonttype':42,'font.family':c.get('font','DejaVu Sans'),'font.size':c.get('pt',11)})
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
                mark=ax.bar(x,y,width,color=color,label=label)[0]
            else:
                mark,=ax.plot(x,y,marker='os^DvP'[k%6],linestyle='none',ms=7,color=color,label=label)
            mark.set_gid(key)
            log[key]['plotted']=[x,y]
            if r.get('error','').strip():
                err=float(r['error'])
                if not c.get('error_type') or not math.isfinite(err) or err<0: raise ValueError('error definition')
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
    for ext in ('.svg','.pdf','.png'): fig.savefig(out.with_suffix(ext),dpi=c['dpi'])
    out.with_suffix('.map.json').write_text(json.dumps(dict(style=c,rows=log),ensure_ascii=False,indent=2),encoding='utf8')
    plt.close(fig)

if __name__=='__main__':
    chart(Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_text(encoding='utf8')),Path(sys.argv[3]))
