"""python vector.py in.svg out.svg patch.json OR python vector.py file.svg [scale]"""
from pathlib import Path
import sys, json, shutil, subprocess

def patch(src,dest,changes):
    from lxml import etree as ET
    if src.resolve()==dest.resolve(): raise ValueError('keep source')
    tree=ET.parse(str(src),ET.XMLParser(resolve_entities=False,no_network=True))
    for c in changes:
        node,=tree.xpath('//*[@id=$id]',id=c['id'])
        key=c['key']
        if key not in ['text','fill','stroke','stroke-width','font-size','transform','d','points','x','y']:
            raise ValueError(key)
        if key not in ('text','d','points') and (tree.xpath('//*[local-name()="style"]') or tree.xpath('//processing-instruction("xml-stylesheet")')):
            raise ValueError('stylesheet precedence: resolve CSS on a copy and verify rendering first')
        if key=='text':
            if ET.QName(node).localname not in ['text','tspan'] or len(node): raise ValueError('target a text leaf')
            old=node.text
        else:
            old=node.get(key)
            parts=node.get('style','').split(';')
            matches=[i for i,v in enumerate(parts) if v.partition(':')[0].strip()==key]
            if matches:
                if len(matches)!=1: raise ValueError('ambiguous inline style')
                i=matches[0]
                old=parts[i].partition(':')[2].strip()
                if '!' in old: raise ValueError('check priority')
                parts[i]=key+':'+c['after']
                node.set('style',';'.join(parts))
        if old!=c['before'] or not c['source'].strip(): raise ValueError(c['id']+' stale or ungrounded')
        if key=='text': node.text=c['after']
        elif not matches or node.get(key)==old: node.set(key,c['after'])
    tree.write(str(dest),encoding='utf-8',xml_declaration=True)
    dest.with_suffix('.changes.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf8')

def export(svg,scale):
    pdf,png=svg.with_suffix('.pdf'),svg.with_suffix('.png')
    if shutil.which('inkscape'):
        for f in [pdf,png]:
            subprocess.run(['inkscape',str(svg),'--export-area-page','--export-filename='+str(f),'--export-dpi='+str(96*scale)],check=True)
    else:
        try: import cairosvg
        except (ImportError,OSError): cairosvg=None
        if cairosvg:
            cairosvg.svg2pdf(url=str(svg),write_to=str(pdf))
            cairosvg.svg2png(url=str(svg),write_to=str(png),scale=scale)
        else:
            import pypdfium2 as pdfium
            from svglib.svglib import svg2rlg
            from reportlab.graphics import renderPDF
            renderPDF.drawToFile(svg2rlg(str(svg)),str(pdf))
            doc=pdfium.PdfDocument(str(pdf))
            doc[0].render(scale=scale*96/72).to_pil().save(png)
            doc.close()
    if not pdf.read_bytes().startswith(b'%PDF') or not png.read_bytes().startswith(b'\x89PNG'): raise ValueError('export')
    print(pdf,png)

if __name__=='__main__':
    src=Path(sys.argv[1])
    if len(sys.argv)==4: patch(src,Path(sys.argv[2]),json.loads(Path(sys.argv[3]).read_text(encoding='utf8')))
    else: export(src,float(sys.argv[2]) if len(sys.argv)>2 else 2)
