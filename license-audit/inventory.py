"""Rebuild local inventory without network access or importing third-party packages.
Manual assessment in README.md applies only to the reviewed versions.
"""
import csv, re, zipfile, hashlib, collections
from pathlib import Path
from importlib import metadata
from xml.etree import ElementTree as ET
out = Path(__file__).resolve().parent
root = out.parent
joern = Path('E:/Syneren Graphs/joern-cli')
def save(name, rows):
    with (out / name).open('w', encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def norm(n):
    return re.sub('[-_.]+','-',n.lower())
def reqs(path):
    return {norm(re.split('[=><]',s)[0]):s.split('==')[-1] for s in (root/path).read_text().splitlines() if s and not s.startswith('#')}
pins=reqs('requirements.lock.txt') | reqs('TreeSitter/requirements.txt')
direct=reqs('requirements.txt') | reqs('TreeSitter/requirements.txt')
rows=[]
for env in ['.venv','TreeSitter/.venv']:
    packages={norm(d.name):d for d in metadata.distributions(path=[str(root/env/'Lib/site-packages')])}
    parents=collections.defaultdict(set)
    for name,d in packages.items():
        for req in d.requires or []:
            dep=norm(re.match(r'[A-Za-z0-9_.-]+',req)[0])
            if dep in packages and 'extra ==' not in req:
                parents[dep].add(name)
    for name,d in sorted(packages.items()):
        a=d.metadata
        lic=a.get('License-Expression') or a.get('License') or ''
        lic={'Apache License 2.0':'Apache-2.0'}.get(lic,lic)
        if not lic:
            lic={('tree-sitter','0.27.0'):'MIT',('itsdangerous','2.2.0'):'BSD-3-Clause',('jinja2','3.1.6'):'BSD-3-Clause'}.get((name,d.version),'unknown')
        status='MATCH' if lic in ['MIT','Apache-2.0'] else 'SELECT Apache-2.0' if lic=='Apache-2.0 OR BSD-2-Clause' else 'REVIEW' if lic=='unknown' else 'OUTSIDE'
        scope=('Setup tool' if name=='pip' else 'Desktop' if name in ['pyside6-essentials','shiboken6'] else 'Tree-sitter worker' if env.startswith('Tree') else 'Normalization and web' if name=='typing-extensions' else 'Normalization' if name in ['pydantic','pydantic-core','annotated-types','typing-inspection'] else 'Web environment')
        notes={'streamlit':'Bundled JS and fonts need separate review','pyarrow':'Bundled license text lists BSD portions. Review before shipping','pip':'Vendored packages have additional terms. Exclude setup tools from application package','pillow':'MIT-CMU differs from MIT','packaging':'Select and document Apache-2.0','pydantic':'Requires typing-extensions (PSF-2.0)','pydantic-core':'Requires typing-extensions (PSF-2.0)','typing-inspection':'Requires typing-extensions (PSF-2.0)'}.get(name,'')
        refs=[str(i.relative_to(root)) for i in d._path.rglob('*') if i.is_file() and re.search(r'license|notice|copying',i.name,re.I)]
        rows.append(dict(package=d.name,version=d.version,scope=scope,level='direct' if name in direct else 'tool' if name=='pip' else 'indirect',declared_license=lic,package_only=status,installed_parent_candidates=', '.join(sorted(parents[name])),pin='matches' if pins.get(name)==d.version else 'not pinned or different',notes=notes,metadata=str((d._path/'METADATA').relative_to(root)),license_files=' | '.join(refs)))
save('python-packages.csv',rows)
print('Python:',collections.Counter(r['package_only'] for r in rows if r['level']!='tool'), 'direct',sum(r['level']=='direct' for r in rows),'pins missing',set(pins)-{norm(r['package']) for r in rows})
print('outside',[r['package'] for r in rows if r['package_only']=='OUTSIDE'])
jars={}
for file in sorted(joern.rglob('*.jar')):
    digest=hashlib.file_digest(file.open('rb'),'sha256').hexdigest()
    path=file.relative_to(joern).as_posix()
    if digest not in jars:
        hints=[]; texts=[]
        try:
            with zipfile.ZipFile(file) as z:
                for entry in z.namelist():
                    if entry=='META-INF/MANIFEST.MF':
                        data=z.read(entry).decode(errors='replace').replace('\r\n ','')
                        hints+=re.findall(r'(?im)^(?:Bundle-)?License: ([^\r\n]+)',data)
                    if re.search(r'(^|/)(license|notice|copying)(\..*)?$',entry,re.I):texts.append(entry)
                    if entry.endswith('/pom.xml') and entry.startswith('META-INF/maven/'):
                        try:
                            for lic in ET.fromstring(z.read(entry)).findall('./{*}licenses/{*}license'):
                                hints.append(' '.join((i.text or '').strip() for i in lic if i.tag.split('}')[-1] in ('name','url')))
                        except ET.ParseError:pass
        except zipfile.BadZipFile:hints.append('Invalid ZIP')
        s=' | '.join(dict.fromkeys(hints))
        if re.search(r'bsd|lgpl|cddl|wtfpl|eclipse|gpl-|mpl-|/gpl|mozilla',s,re.I):status='Outside terms found - check alternatives'
        elif re.search(r'apache.org/licenses/LICENSE-2.0|Apache[- ](?:License,? )?(?:Version )?2.0|opensource.org/licenses/MIT',s,re.I):status='Allowed terms mentioned - verify'
        else:status='Review required'
        jars[digest]=dict(jar=file.name,scope='Other bundled',signal=status,manifest_or_pom=s,notice_paths=' | '.join(texts),sha256=digest,locations=[])
    if path.startswith(('lib/','frontends/javasrc2cpg/lib/')): jars[digest]['scope']='CLI or Java frontend'
    jars[digest]['locations'].append(path)
print('JARs',len(jars),sum(len(i['locations']) for i in jars.values()),collections.Counter(r['signal'] for r in jars.values() if r['scope']=='CLI or Java frontend'))
for r in jars.values():r['locations']=' | '.join(r['locations'])
save('joern-jars.csv',sorted(jars.values(),key=lambda r:(r['scope'],r['jar'])))
