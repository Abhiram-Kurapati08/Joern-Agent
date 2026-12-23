import json, os, re, shutil, subprocess, time, uuid
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parent
TYPES = {'AST':'ast','CFG':'cfg','DDG':'ddg','CDG':'cdg','PDG':'pdg','CPG':'all'}
DEFAULT_URL = 'https://github.com/spring-projects/spring-petclinic'

def run(args, timeout=300):
    args = [str(a) for a in args]
    # Windows batch launchers are interpreted by cmd; reject shell metacharacters.
    if os.name == 'nt' and args[0].lower().endswith('.bat'):
        if any(re.search(r'[&|<>^%!"\r\n]', a) for a in args):
            raise ValueError('Unsupported shell metacharacter in batch arguments')
        args = 'cmd.exe /d /s /c "' + ' '.join('"'+a+'"' for a in args) + '"'
    p = subprocess.run(args, capture_output=True, text=True, errors='replace', timeout=timeout, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:
        raise RuntimeError(f'Exit {p.returncode}: {p.stderr[-5000:]}\n{p.stdout[-3000:]}')
    return p.stdout.strip()

def q(s):
    return json.dumps(str(s), ensure_ascii=False)

def write_dot(path, edges, nodes=()):
    lines = ['digraph G {', 'rankdir=LR;']
    lines += [f'{q(n)};' for n in sorted(set(nodes))]
    lines += [f'{q(a)} -> {q(b)} [label={q(c)}];' for a,b,c in sorted(set(edges))]
    path.write_text('\n'.join(lines+['}']), encoding='utf-8')

def derived_graphs(graphml, out, filename, selected=("Call Graph","Dependency Graph")):
    root = ET.parse(graphml).getroot()
    ns = {'g':'http://graphml.graphdrawing.org/xmlns'}
    keys = {k.get('id'):k.get('attr.name', k.get('id')) for k in root.findall('g:key',ns)}
    def props(e):
        p = {keys.get(d.get('key'),d.get('key')).upper(): (d.text or '').strip() for d in e.findall('g:data',ns)}
        p.update({k.upper():v for k,v in e.attrib.items()})
        return p
    nodes = {n.get('id'):props(n) for n in root.findall('.//g:node',ns)}
    edges = [(e.get('source'),e.get('target'),props(e)) for e in root.findall('.//g:edge',ns)]
    def label(p): return p.get('LABEL',p.get('LABELV',p.get('TYPE',''))).upper()
    def elabel(p): return p.get('LABEL',p.get('LABELE',p.get('TYPE',''))).upper()
    if not nodes or not any(label(p)=='METHOD' for p in nodes.values()):
        raise ValueError('GraphML schema not recognized: inspect node label keys: '+str(list(keys.values())))
    parents = {b:a for a,b,p in edges if elabel(p)=='AST'}
    targets = {}
    for a,b,p in edges:
        if elabel(p)=='CALL': targets.setdefault(a,[]).append(b)
    def owner(n):
        seen=set()
        while n in nodes and n not in seen:
            seen.add(n)
            if label(nodes[n])=='METHOD': return n
            n=parents.get(n)
        return None
    def name(n): return nodes[n].get('FULL_NAME') or nodes[n].get('NAME') or n
    calls=[]; deps=[]; methods=[]
    for n,p in nodes.items():
        typ=label(p)
        if typ=='METHOD' and p.get('IS_EXTERNAL','false').lower()!='true' and p.get('FILENAME','').replace('\\','/').endswith(filename): methods.append(name(n))
        if typ=='CALL':
            m=owner(n)
            if not m: continue
            target=p.get('METHOD_FULL_NAME') or p.get('NAME') or '<unknown>'
            if target.startswith('<operator>'): continue
            for t in targets.get(n,[]):
                if t in nodes: calls.append((name(m),name(t),'CPG CALL edge'))
            if not targets.get(n): calls.append((name(m),target,'symbolic target; unverified'))
            deps.append((filename,target,'method reference'))
        if typ=='IMPORT':
            target=p.get('IMPORTED_ENTITY') or p.get('CODE')
            if target: deps.append((filename,target,'import'))
        if typ in {'LOCAL','MEMBER','METHOD_PARAMETER_IN','METHOD_RETURN','TYPE_REF'}:
            target=p.get('TYPE_FULL_NAME')
            if target and target not in {'ANY','void','int','boolean','long','double','float','short','byte','char'}: deps.append((filename,target,'type reference'))
    for folder, rows, isolated in [('call_graph',calls,methods),('dependency_graph',deps,[filename])]:
        if folder.replace('_',' ').title() not in selected: continue
        d=out/folder; d.mkdir(exist_ok=True)
        write_dot(d/'graph.dot',rows,isolated)
        (d/'edges.json').write_text(json.dumps([{'source':a,'target':b,'relation':c} for a,b,c in sorted(set(rows))],indent=2),encoding='utf-8')
    return {'call_edges':len(set(calls)), 'dependency_edges':len(set(deps))}

def extract(url, filename, joern, dot, selected, progress):
    if not re.fullmatch(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?',url): raise ValueError('Use a public GitHub repository URL, not a blob URL.')
    if not re.fullmatch(r'[A-Za-z0-9_$.-]+\.java',filename): raise ValueError('Enter a Java basename.')
    job=ROOT/'outputs'/uuid.uuid4().hex[:12]; job.mkdir(parents=True)
    repo=job/'repo'; source=job/'input'; source.mkdir(); out=job/'graphs'; out.mkdir()
    progress('Cloning repository'); run(['git','-c','core.hooksPath=NUL' if os.name=='nt' else 'core.hooksPath=/dev/null','clone','--depth','1','--',url,repo],300)
    commit=run(['git','-C',repo,'rev-parse','HEAD'])
    matches=[p for p in repo.rglob(filename) if p.is_file() and p.resolve().is_relative_to(repo.resolve())]
    if len(matches)!=1: raise ValueError(f'Expected exactly one matching file; found {len(matches)}: '+', '.join(str(p.relative_to(repo)) for p in matches[:20]))
    shutil.copyfile(matches[0],source/filename)
    cpg=job/'cpg.bin'; progress('Parsing Java'); run([joern/'joern-parse.bat',source,'--language','JAVASRC','--output',cpg],600)
    if not cpg.is_file(): raise RuntimeError('CPG file missing')
    return export_job(job,joern,dot,selected,progress,url,commit,filename,matches[0])

def export_job(job,joern,dot,selected,progress,url,commit,filename,match):
    repo=job/'repo'
    out=job/'graphs'
    cpg=job/'cpg.bin'
    report={'url':url,'commit':commit,'source':str(match.relative_to(repo)),'scope':'isolated file','graphs':{},'warnings':[]}
    def export(rep,fmt,dest): run([joern/'joern-export.bat',cpg,'--repr',rep,'--format',fmt,'--out',dest],300)
    for g,rep in TYPES.items():
        if g not in selected: continue
        progress('Exporting '+g)
        try: export(rep,'dot',out/g.lower())
        except Exception as e: report['warnings'].append(f'{g}: {e}')
    if {'Call Graph','Dependency Graph'} & set(selected):
        progress('Extracting call and dependency relationships')
        try:
            export('all','graphml',job/'graphml')
            files=[f for f in (job/'graphml').rglob('*') if f.suffix.lower() in {'.graphml','.xml'}]
            if len(files)!=1: raise ValueError(f'Expected one GraphML file, got {len(files)}')
            report.update(derived_graphs(files[0],out,filename,selected))
        except Exception as e: report['warnings'].append(f'Derived graphs: {e}')
    return render(job,dot,progress,report,sorted(out.iterdir()))

def render_preview(f, dot="dot"):
    """Only create a missing preview. Never replace an existing analysis file."""
    from uuid import uuid4
    d = f.parent
    target = f.with_suffix(".svg")
    if target.exists():
        return target
    svg = d / (uuid4().hex + ".tmp.svg")
    try:
        run([dot,'-Ksfdp' if d.name=='cpg' else '-Kdot','-Gbgcolor=#f8fafc','-Gpad=0.35','-Gnodesep=0.42','-Granksep=0.7',
                     '-Nfontname=Arial','-Nshape=box','-Nstyle=rounded,filled','-Nfillcolor=#e0f2fe',
                     '-Ncolor=#38a3c4','-Nfontcolor=#123456','-Nmargin=0.17,0.11',
                     '-Efontname=Arial','-Efontsize=11','-Ecolor=#637b99','-Efontcolor=#08665d','-Earrowsize=0.7','-Tsvg',f,'-o',svg],30)
        ET.parse(svg)
        if not target.exists():
            svg.rename(target)
        return target
    finally:
        svg.unlink(missing_ok=True)


def render(job,dot,progress,report,folders):
    from graph_quality import inventory, skip_reason, summary
    joern = report.get("engine") != "Tree-sitter Java"
    rows, methods, issues = inventory(job) if joern else ({},{},[])
    for d in folders:
        stats={'rendered':0,'empty':0,'failed':0,'skipped':0}
        for f in sorted(d.glob('*.dot')):
            entry=rows.get(f,{})
            reason=skip_reason(entry) if entry else None
            if reason or f.stat().st_size>2_000_000:
                stats['skipped']+=1
                entry.update(render_status="skipped",reason=reason or "SIZE_LIMIT")
                if reason=="EMPTY":
                    stats["empty"]+=1
                continue
            progress('Rendering '+d.name+'/'+f.name)
            try:
                svg=render_preview(f,dot)
                count=sum(e.get('class')=='node' for e in ET.parse(svg).iter())
                stats['empty' if count==0 else 'rendered']+=1
                entry.update(render_status="rendered",svg=True)
            except Exception as e:
                stats['failed']+=1
                entry.update(render_status="failed",reason=str(e))
                report['warnings'].append(f'{f.name}: {e}')
        report['graphs'][d.name]=stats
    if joern:
        report["graph_quality"]=summary(rows,methods,issues)
        report["previews"]={p.relative_to(job/"graphs").as_posix():e for p,e in rows.items()}
    (job/'manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return job
