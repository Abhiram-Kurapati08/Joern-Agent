import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

from bridge import ROOT, BASE
from engine import run, render
from parsers.treesitter_engine import parse, syntax_dot, references
from validation.syntax_comparator import compare


def analyze(request):
    job = BASE/'outputs'/uuid.uuid4().hex[:12]
    source = job/'input'
    source.mkdir(parents=True)
    original = None
    if request.get('saved'):
        original = ROOT/'outputs'/request['saved']
        if original.resolve().parent != (ROOT/'outputs').resolve():
            raise ValueError('Invalid saved analysis')
        meta = json.loads((original/'manifest.json').read_text())
        filename = Path(meta['source']).name
        path = original/'input'/filename
        report = {k:meta[k] for k in ('url','source','commit')}
    else:
        url, filename = request['url'].strip(), request['filename'].strip()
        if not re.fullmatch(r'https://github\.com/[\w.-]+/[\w.-]+/?',url):
            raise ValueError('Enter a public GitHub repository URL.')
        if not re.fullmatch(r'[\w$.-]+\.java',filename):
            raise ValueError('Enter a Java filename, without folders.')
        repo = job/'repo'
        run(['git','-c','core.hooksPath=NUL','clone','--depth','1','--',url,repo])
        matches = [p for p in repo.rglob(filename) if p.is_file() and not p.is_symlink()
                   and p.resolve().is_relative_to(repo.resolve())]
        if len(matches)!=1:
            raise ValueError(f'Expected one matching Java file. Found {len(matches)}.')
        path = matches[0]
        report = dict(url=url, source=str(path.relative_to(repo)), commit=run(['git','-C',repo,'rev-parse','HEAD']))
    data = path.read_bytes()
    data.decode('utf8')
    (source/filename).write_bytes(data)
    info, scopes = parse(data)
    report.update(engine='Tree-sitter Java', sha256=hashlib.sha256(data).hexdigest(),
                  graphs={}, warnings=[], methods=len(info['methods']), imports=len(info['imports']),
                  calls=len(info['calls']), diagnostics=info['diagnostics'])
    if info['has_errors']:
        report['warnings'].append('Syntax errors detected. Results may be incomplete.')
    if original:
        xml = next((p for p in (original/'graphml').rglob('*') if p.suffix in ('.xml','.graphml')),None)
        if xml:
            try:
                report['comparison'] = compare(xml,info['methods'])
            except Exception as exc:
                report['warnings'].append('Comparison unavailable: '+str(exc))
        else:
            report['comparison'] = {'status':'No saved GraphML. Include Call Graph in a Joern run to create it.'}
    (job/'syntax.json').write_text(json.dumps(info,indent=2),encoding='utf8')
    graphs = job/'graphs'
    for key in ('named','cst','calls','imports'):
        folder = graphs/key
        folder.mkdir(parents=True)
        if key in ('named','cst'):
            for i,(label,node) in enumerate(scopes):
                (folder/f'{i:05}.dot').write_text(syntax_dot(node,label,key=='named'),encoding='utf8')
        else:
            (folder/'file.dot').write_text(references(info,filename,key),encoding='utf8')
    return render(job,'dot',lambda message: None,report,sorted(graphs.iterdir()))


if __name__ == '__main__':
    print(analyze(json.load(sys.stdin)))
