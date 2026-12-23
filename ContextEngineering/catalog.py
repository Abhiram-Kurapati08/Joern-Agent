"""Build evidence-linked Java method records from one normalized snapshot."""
import hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/'ContextEngineering/outputs'
VERSION = 2

def read(p):
    return json.loads(p.read_bytes())

def save(p, data):
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2), encoding='utf8')
    tmp.replace(p)

def runs():
    seen = set()
    for p in sorted(OUTPUT.glob('*/*/*/normalized_graph.json'), key=lambda p:p.stat().st_mtime, reverse=True):
        try: m = read(p.parent/'manifest.json')
        except (OSError,ValueError): continue
        key = (p.parents[2],p.parents[1],m.get('source_file'),m.get('sha256'))
        if key not in seen:
            seen.add(key)
            yield p.parent

def text(n):
    return n.text.decode() if n else ''

def line(n):
    return n.start_point.row+1

def walk(n):
    yield n
    for c in n.named_children:
        if c.type not in ('class_body','class_declaration','interface_declaration','enum_declaration','record_declaration','lambda_expression'):
            yield from walk(c)

def record(n,node,source,nodes):
    body=n.child_by_field_name('body')
    owner=n.parent.parent
    anonymous=owner.type=='object_creation_expression'
    r=dict(function_id=node['node_id'],name=node['name'],class_name=text(owner.child_by_field_name('name')) if owner else '',
           signature=source[n.start_byte:body.start_byte].decode().strip(),return_type=text(n.child_by_field_name('type')),
           start_line=line(n),end_line=n.end_point.row+1,source=text(n),graph_sources=node['source_graphs'])
    if anonymous:
        r['class_name']='Anonymous '+text(owner.child_by_field_name('type'))
    r['declaration_line']=line(n.child_by_field_name('name'))
    prefix=source[source.rfind(b'\n',0,n.start_byte)+1:n.start_byte]
    r['indent']=prefix.decode() if not prefix.strip() else ''
    for key in ['parameters','variables','conditions','calls','returns','exceptions','lambdas']:
        r[key]=[]
    def add(key,c,kind,focus=None,**extra):
        focus=focus or c
        matches=[x for x in nodes.get((line(c),kind),[])
                 if x['start_column']==c.start_point.column+1
                 and (not extra.get('name') or x['name']==extra['name'])
                 and x.get('end_line') in (None,c.end_point.row+1)
                 and x.get('end_column') in (None,c.end_point.column+1)]
        exact=[x for x in matches if x.get('end_column') and x.get('end_line')]
        matches=exact or matches
        r[key].append(dict(line=line(c),column=c.start_point.column+1,code=text(c),
                           end_line=c.end_point.row+1,focus_line=line(focus),
                           focus_start=focus.start_byte-n.start_byte,focus_end=focus.end_byte-n.start_byte,
                           node_id=matches[0]['node_id'] if len(matches)==1 else None,**extra))
    for c in n.child_by_field_name('parameters').named_children:
        if c.type in ('formal_parameter','spread_parameter','receiver_parameter'):
            name=c.child_by_field_name('name')
            if c.type=='spread_parameter':
                name=next((v.child_by_field_name('name') for v in c.named_children if v.type=='variable_declarator'),None)
            add('parameters',c,'PARAMETER',name=text(name))
    for c in n.named_children:
        if c.type=='throws':
            add('exceptions',c,'EXCEPTION',kind_java='throws')
    for c in walk(body):
        t=c.type
        if t=='method_invocation':
            name=c.child_by_field_name('name')
            add('calls',c,'CALL_SITE',focus=name,name=text(name),receiver=text(c.child_by_field_name('object')),
                invocation=source[name.start_byte:c.end_byte].decode())
        elif t=='local_variable_declaration':
            for v in c.named_children:
                if v.type=='variable_declarator':
                    add('variables',v,'VARIABLE',type=text(c.child_by_field_name('type')),name=text(v.child_by_field_name('name')))
        elif t in ('enhanced_for_statement','resource') and c.child_by_field_name('name'):
            name=c.child_by_field_name('name')
            add('variables',name,'VARIABLE',name=text(name),type=text(c.child_by_field_name('type')),binding=t)
        elif t=='return_statement':
            add('returns',c,'RETURN')
        elif t in ('catch_formal_parameter','throw_statement','finally_clause','try_statement','try_with_resources_statement'):
            add('exceptions',c,'EXCEPTION',kind_java=t)
        elif c.child_by_field_name('condition'):
            add('conditions',c.child_by_field_name('condition'),'CONDITION',kind_java=t)
        for child in c.named_children:
            if child.type=='lambda_expression':
                add('lambdas',child,'LAMBDA')
    r['calls'].sort(key=lambda c:c['focus_start'])
    return r

def build(folder):
    sys.path.append(str(ROOT/'TreeSitter/.venv/Lib/site-packages'))
    from tree_sitter import Parser, Language
    import tree_sitter_java
    g=read(folder/'normalized_graph.json')
    report=read(folder/'validation_report.json')
    if report['errors']:
        raise ValueError('Fix normalization errors first')
    m=g['metadata']
    for parser,base in [('joern',ROOT),('tree_sitter',ROOT/'TreeSitter')]:
        job=m['analysis_ids'].get(parser)
        if not job or Path(job).name!=job: continue
        p=base/'outputs'/job/'input'/Path(m['source_file']).name
        if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest()==m['sha256']:
            source=p.read_bytes()
            break
    else:
        raise ValueError('No matching source SHA-256 for '+m['source_file'])
    tree=Parser(Language(tree_sitter_java.language())).parse(source)
    if tree.root_node.has_error:
        raise ValueError('Invalid Java syntax in '+m['source_file'])
    nodes={}
    methods=[]
    for x in g['nodes']:
        nodes.setdefault((x['start_line'],x['node_type']),[]).append(x)
        if x['node_type']=='FUNCTION' and x['properties'].get('method_category','SOURCE_METHOD')=='SOURCE_METHOD' and x['source_file']:
            methods.append(x)
    items=[]
    stack=[tree.root_node]
    while stack:
        n=stack.pop()
        stack.extend(reversed(n.named_children))
        if n.type!='method_declaration' or not n.child_by_field_name('body'): continue
        name=n.child_by_field_name('name')
        choices=[x for x in methods if x['name']==text(name) and x['start_line'] in (line(n),line(name))]
        if len(choices)>1:
            choices=[x for x in choices if x['start_column'] in (n.start_point.column+1,name.start_point.column+1)]
        if len(choices)!=1:
            raise ValueError(f'Cannot uniquely map {text(name)} at line {line(n)}')
        items.append(record(n,choices[0],source,nodes))
    ids=[r['function_id'] for r in items]
    if len(set(ids))!=len(items) or not items:
        raise ValueError('Missing or duplicate function IDs')
    dest=folder/'catalog'
    dest.mkdir(exist_ok=True)
    save(dest/'function_catalog.json',dict(catalog_version=VERSION,metadata=m,functions=items))
    save(dest/'catalog_validation.json',dict(functions=len(items),verified_function_ids=ids,source_verified=True,
        normalization_warnings=report['warnings'],unmatched_graph_functions=sorted({x['node_id'] for x in methods}-set(ids))))
    return items

if __name__=='__main__':
    for folder in runs():
        try:
            rows=build(folder)
            print(folder.name,[(r['name'],len(r['calls'])) for r in rows][:14])
        except Exception as exc: print(folder,repr(exc))

