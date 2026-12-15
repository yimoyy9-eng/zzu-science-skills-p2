"""python audit.py /input/case.json [/app/output]"""
import sys, json, hashlib
from pathlib import Path
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def digest(f):
    h=hashlib.sha256()
    with f.open('rb') as stream:
        for b in iter(lambda:stream.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def check(root):
    case=read(root)
    contract=case.get('output_contract',{})
    print(json.dumps(dict(case_id=case['case_id'],output_contract=contract),ensure_ascii=False))
    if len(sys.argv)==2:
        for f in sorted(root.parent.rglob('*')):
            if f.is_file() and not f.is_symlink():print(f.relative_to(root.parent),f.stat().st_size)
        return
    out=Path(sys.argv[2])
    result=read(out/'result.json')
    if case['case_id']!=result['case_id']:raise ValueError('case_id mismatch')
    required=contract.get('required',[]) if isinstance(contract,dict) else []
    if isinstance(required,list) and all(isinstance(k,str) for k in required):
        missing=[k for k in required if k not in result]
        if missing:raise ValueError('missing contract fields '+str(missing))
    types={'string':str,'object':dict,'array':list,'number':(int,float),'integer':int,'boolean':bool}
    if isinstance(contract,dict):
        for k,rule in contract.get('properties',{}).items():
            if not isinstance(rule,dict) or k not in result:continue
            t=rule.get('type')
            if isinstance(t,str) and t in types and (not isinstance(result[k],types[t]) or t in ('integer','number') and isinstance(result[k],bool)):raise ValueError('wrong type '+k)
    def refs(x):
        if isinstance(x,dict):
            for v in x.values():refs(v)
        elif isinstance(x,list):
            for v in x:refs(v)
        elif isinstance(x,str) and x.lower().endswith(('.pptx','.svg','.pdf','.png')) and not x.startswith(('https://','http://','/input/')) and not any(c in x for c in ('\\n','\\r')):
            candidate=(out/x).resolve()
            if not candidate.is_relative_to(out.resolve()) or not candidate.is_file(): raise ValueError('check file reference '+x)
    for key in ('artifacts','files','output_files','main_result','deliverables','preview','pptx','svg','pdf','png','output_path'):
        if key in result:refs(result[key])
    files=[f for f in out.rglob('*') if f.is_file() and not f.is_symlink() and f.name!='result.json']
    suffixes={f.suffix.lower() for f in files}
    if not {'.svg','.png','.pdf'}<=suffixes:raise ValueError('missing editable source or rendered preview')
    for f in files:
        if f.stat().st_size==0:raise ValueError('empty '+f.name)
        ext=f.suffix.lower()
        if ext=='.svg':
            from xml.etree.ElementTree import parse
            tree=parse(f)
            ids=[v.get('id') for v in tree.iter() if 'id' in v.attrib]
            if len(ids)!=len(set(ids)) or not tree.getroot().tag.endswith('svg'):raise ValueError('SVG structure')
        if ext=='.pptx':
            from zipfile import ZipFile
            with ZipFile(f) as z:
                if z.testzip() or 'ppt/presentation.xml' not in z.namelist():raise ValueError('broken pptx')
        if ext in ('.pdf','.png'):
            with f.open('rb') as h:
                if not h.read(8).startswith(b'%PDF' if ext=='.pdf' else b'\x89PNG'):raise ValueError('format mismatch')
        print(f.relative_to(out),digest(f))
if __name__=='__main__':check(Path(sys.argv[1]))
