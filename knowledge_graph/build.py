from pathlib import Path
import json, hashlib, re, base64, urllib.request, sys
import xml.etree.ElementTree as ET
from collections import defaultdict

here = Path(__file__).resolve().parent
root = here.parent
nodes, edges = {}, defaultdict(list)
def link(a, kind, b, **props):
    edges[kind].append(dict(a=a,b=b,p=props))

def build(job, tree):
    folder = root/'outputs'/job
    ts = root/'TreeSitter/outputs'/tree
    meta = json.loads((folder/'manifest.json').read_bytes())
    src = folder/'input'/Path(meta['source']).name
    data = src.read_bytes()
    if data != (ts/'input'/src.name).read_bytes():
        raise ValueError('Source mismatch')
    syntax = json.loads((ts/'syntax.json').read_bytes())
    if syntax['has_errors']:
        raise ValueError('Syntax errors')
    prefix = job + ':'
    repo, file = prefix+'repo', prefix+'source'
    nodes[repo] = ('Repository',dict(url=meta['url'],commit=meta['commit']))
    nodes[file] = ('JavaFile',dict(path=meta['source'],name=src.name,sha256=hashlib.sha256(data).hexdigest(),joern=job,tree=tree))
    link(repo,'CONTAINS_FILE',file)
    index = defaultdict(list)
    for x in ET.parse(folder/'graphml/export.xml').getroot()[-1]:
        p = {v.get('key').split('__')[-1]:(v.text or '').strip() for v in x}
        if 'labelE' in p:
            link(prefix+x.get('source'),p.pop('labelE'),prefix+x.get('target'),**p)
            continue
        k = p.pop('labelV')
        uid = prefix+x.get('id')
        line = int(p.get('LINE_NUMBER') or 0)
        p.update(job=job,line=line)
        nodes[uid]=(k,p)
        if k=='TYPE_DECL' and p.get('IS_EXTERNAL')=='false' and line:
            link(file,'DECLARES',uid)
        if k in ('METHOD','CALL') and line:
            index[k,p.get('NAME'),line].append(uid)
    for i,item in enumerate(syntax['imports']):
        uid = prefix+'import'+str(i)
        nodes[uid]=('ImportStatement',item)
        link(file,'IMPORTS',uid)
    for kind,items in [('METHOD',syntax['methods']),('CALL',syntax['calls'])]:
        for i,item in enumerate(items):
            hits=index[kind,item['name'],item['line']]
            if len(hits)>1 and item.get('receiver'):
                hits=[e['a'] for e in edges['RECEIVER'] if e['a'] in hits and nodes[e['b']][1].get('CODE')==item['receiver']]
            if len(hits)==1 and not nodes[hits[0]][1].get('tree'):
                uid=hits[0]
                nodes[uid][1].update(tree=tree,**item)
            else:
                uid=prefix+'syntax'+kind+str(i)
                nodes[uid]=('SyntaxReference',dict(tree=tree,**item))
            link(file,'DECLARES_METHOD' if kind=='METHOD' else 'HAS_INVOCATION',uid)
    print(src.name,len(syntax['methods']),len(syntax['calls']))

build('1a233dafddd0','95d79fd69245')
build('9f598fc59cb6','2bc03fb19c8b')
for e in edges['AST']:
    a,b=e['a'],e['b']
    if nodes[a][0]=='TYPE_DECL' and nodes[b][0]=='METHOD':
        link(a,'DECLARES',b)
    if nodes[a][0]=='METHOD' and nodes[b][1].get('FULL_NAME')=='org.junit.jupiter.api.Test':
        nodes[a][1]['test']=True
for e in edges['CONTAINS']:
    if nodes[e['a']][0]=='METHOD' and nodes[e['b']][0]=='CALL' and not nodes[e['b']][1]['NAME'].startswith('<'):
        link(e['a'],'INVOKES',e['b'])
groups=defaultdict(list)
for uid,(kind,p) in nodes.items():
    groups[kind].append(dict(id=uid,p=p))
print(len(nodes),sum(map(len,edges.values())),len(groups['SyntaxReference']),len(edges['DECLARES']),len(edges['INVOKES']))
(here/'graph.json').write_text(json.dumps(dict(nodes=nodes,edges=edges),ensure_ascii=False),encoding='utf8')
if '--load' not in sys.argv:
    sys.exit()
def run(statements):
    auth=base64.b64encode(b'neo4j:'+(here/'neo4j.password').read_bytes()).decode()
    req=urllib.request.Request('http://127.0.0.1:7474/db/neo4j/tx/commit',json.dumps(dict(statements=statements)).encode(),{'Authorization':'Basic '+auth,'Content-Type':'application/json'})
    result=json.load(urllib.request.urlopen(req,timeout=120))
    if result['errors']:
        raise RuntimeError(result['errors'])
    return result['results'][-1]['data']
run([dict(statement='CREATE CONSTRAINT studio_id IF NOT EXISTS FOR (n:Studio) REQUIRE n.id IS UNIQUE')])
batch=[]
for mapping,query in [(groups,'MERGE (n:Studio {id:r.id}) SET n:LABEL SET n += r.p'),(edges,'MATCH (a:Studio {id:r.a}), (b:Studio {id:r.b}) MERGE (a)-[e:LABEL {ordinal:r.i}]->(b) SET e += r.p')]:
    for label,rows in mapping.items():
        if not rows: continue
        if not re.fullmatch('[A-Za-z_][A-Za-z_0-9]*',label): raise ValueError(label)
        batch.append(dict(statement='UNWIND $rows AS r '+query.replace('LABEL',label),parameters=dict(rows=[dict(i=i,**row) for i,row in enumerate(rows)])))
batch.append(dict(statement='MATCH (n:Studio) OPTIONAL MATCH (n)-[e]->(:Studio) RETURN count(DISTINCT n),count(e)'))
print(run(batch))
print(run([dict(statement='MATCH (f:JavaFile)-[:DECLARES_METHOD]->(m:METHOD) OPTIONAL MATCH (m)-[:INVOKES]->(c) RETURN f.name,count(distinct m),count(distinct CASE WHEN m.test THEN m END),count(c)')]))
