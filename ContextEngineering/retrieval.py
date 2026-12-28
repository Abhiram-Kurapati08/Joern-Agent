"""Plan a query and identify graph entry points within one repository revision."""
import re
import hashlib
from datetime import datetime, timezone
from uuid import uuid4

if __package__:
    from .catalog import read, save, OUTPUT, VERSION
else:
    from catalog import read, save, OUTPUT, VERSION

# DFG is the guide's name. The existing normalized data uses DDG evidence.
EDGES = {
    'AST': ['AST_CHILD'],
    'CFG': ['CONTROL_FLOW'],
    'DFG': ['DATA_DEPENDENCY'],
    'CALL_GRAPH': ['CONTAINS_CALL', 'CALLS'],
    'DEPENDENCY_GRAPH': ['IMPORTS', 'REFERENCES', 'EXTENDS', 'IMPLEMENTS'],
}
GENERAL = ['AST', 'CFG', 'DFG', 'CALL_GRAPH']
RULES = [
    ('CALLER_ANALYSIS', r'callers?|(?:who|what|which (?:methods?|functions?)) (?:calls?|invoke[s]?|uses?)|calls to', ['CALL_GRAPH'], 'incoming'),
    ('CALLEE_ANALYSIS', r'callees?|calls? (?:from|made by)|called (?:from|inside|by)|(?:does|do) .+ (?:call|invoke)|invokes?', ['CALL_GRAPH'], 'outgoing'),
    ('IMPACT_ANALYSIS', r'impact|affected|depends on this|dependents|breaks?', ['CALL_GRAPH','DEPENDENCY_GRAPH'], 'incoming'),
    ('DEPENDENCY_ANALYSIS', r'dependenc(?:y|ies)|depends? on|imports?|libraries', ['DEPENDENCY_GRAPH','CALL_GRAPH'], 'outgoing'),
    ('CONTROL_FLOW', r'control flow|branches|branch|loops?|execution paths?|if statements?', ['AST','CFG'], 'outgoing'),
    ('DATA_LINEAGE', r'data (?:lineage|flow)|trace|flows?|origins?|comes? from|assigned|written|propagat\w*|where .+ go', ['AST','DFG','CALL_GRAPH'], 'both'),
    ('EXCEPTION_ANALYSIS', r'exceptions?|throws?|catch(?:es)?|error handling', ['AST','CFG','CALL_GRAPH'], 'outgoing'),
    ('BUSINESS_LOGIC', r'business (?:logic|rules?)|rules?|conditions?|validat\w*|checks?|checked|allowed|eligib\w*|restrictions?', GENERAL, 'outgoing'),
    ('FUNCTION_LOOKUP', r'(?:find|locate|show) (?:the )?(?:method|function)|signature', ['AST'], 'outgoing'),
]

def plan_query(query, k=3):
    query = query.strip()
    if not query or not 1 <= k <= 10:
        raise ValueError('Enter a question and choose between 1 and 10 seeds.')
    match = re.fullmatch(r'(?:(?:function_id|id)\s*[:=]\s*)?([a-f0-9]{64})', query, re.I)
    exact = match.group(1).lower() if match else None
    if not exact and re.match(r'^(?:(?:function_id|id)\s*[:=]|[a-f0-9]{12,}$)', query, re.I):
        raise ValueError('Paste the complete 64-character function ID from the catalog.')
    intent, graphs, direction, reason = 'CODE_UNDERSTANDING', GENERAL, 'outgoing', 'General code question'
    if exact:
        intent, reason = 'FUNCTION_LOOKUP', 'Exact function ID'
    else:
        for name, pattern, types, way in RULES:
            hit = re.search(r'\b(?:'+pattern+r')\b', query, re.I)
            if hit:
                intent, graphs, direction, reason = name, types, way, hit.group()
                break
    edges = {edge: ('outgoing' if g == 'AST' else direction)
             for g in graphs for edge in EDGES[g]}
    return dict(query=query, intent=intent, matched_rule=reason, required_graphs=graphs,
                edge_directions=edges, max_hops=1 if intent in ('CALLER_ANALYSIS','CALLEE_ANALYSIS') else 2,
                function_id=exact, top_k=1 if exact else k,
                strategy='exact_id' if exact else 'BGE-M3 + FAISS')

def prepare(folders, query, k):
    plan = plan_query(query, k)
    manifests = [read(p/'manifest.json') for p in folders]
    if not manifests or len({(m['repository'],m.get('repository_url'),m['repository_version']) for m in manifests}) != 1:
        raise ValueError('Select files from one repository and commit.')
    m = manifests[0]
    plan['scope'] = dict(repository=m['repository'], repository_version=m['repository_version'],
                         repository_url=m.get('repository_url'),
                         files=[dict(source_file=x['source_file'],sha256=x['sha256'],run=p.name)
                                for p,x in zip(folders, manifests)])
    plan['missing_inputs'] = {x['source_file']:[g for g in plan['required_graphs']
                               if g not in x['input_graphs'] and not (g=='DFG' and 'DDG' in x['input_graphs'])]
                              for x in manifests}
    plan['run_id'] = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+uuid4().hex[:12]
    return plan

def select_seeds(plan, folders, engine):
    rows, ranked = {}, []
    exact = plan['function_id']
    if not exact:
        path = engine.model_path()
        if path.parents[1].name != 'models--BAAI--bge-m3':
            raise ValueError('Context Retrieval requires the local BAAI/bge-m3 model.')
        q = engine.vectors(path,[plan['query']])
    for folder, expected in zip(folders, plan['scope']['files'], strict=True):
        dest = folder/'catalog'
        if exact:
            if not (dest/'function_catalog.json').exists() or read(dest/'function_catalog.json').get('catalog_version') != VERSION:
                engine.build(folder)
        else:
            info = engine.index(folder, dense_only=True)
        catalog = read(dest/'function_catalog.json')
        m = catalog['metadata']
        if (m['sha256'] != expected['sha256'] or m['source_file'] != expected['source_file']
                or any(m[key]!=plan['scope'][key] for key in ('repository','repository_version'))):
            raise ValueError('Catalog scope changed. Refresh the context tab.')
        ids = [r['function_id'] for r in catalog['functions']]
        if len(ids)!=len(set(ids)) or rows.keys() & set(ids):
            raise ValueError('Duplicate function IDs in the selected scope.')
        for r in catalog['functions']:
            rows[r['function_id']] = (r,m,folder)
        if exact:
            if exact in ids:
                ranked.append((exact,None))
        else:
            if ids != info['function_ids'] or hashlib.sha256((dest/'function_catalog.json').read_bytes()).hexdigest()!=info['catalog_hash']:
                raise ValueError('Index and catalog differ. Rebuild the index.')
            ranked.extend(engine.dense_hits(dest, ids, q, plan['top_k']))
    if exact and not ranked:
        raise ValueError('Function ID absent from this scope. Check the file and commit.')
    if not exact:
        ranked.sort(key=lambda pair: (-pair[1],pair[0]))
    seeds, verified = [], {}
    for i,(fid,score) in enumerate(ranked[:plan['top_k']],1):
        r,m,folder = rows[fid]
        if folder not in verified:
            verified[folder] = {n['node_id'] for n in read(folder/'normalized_graph.json')['nodes']
                                if n['node_type']=='FUNCTION'}
        if fid not in verified[folder]:
            raise ValueError('Seed missing from normalized functions. Rebuild the catalog.')
        seeds.append(dict(rank=i,function_id=fid,cosine=score,source_file=m['source_file'],
                          **{key:r[key] for key in ('name','class_name','signature','start_line','end_line')}))
    return dict(run_id=plan['run_id'],query=plan['query'],scope=plan['scope'],strategy=plan['strategy'],
                top_k=plan['top_k'],candidate_count=len(rows),seeds=seeds,
                model_revision=None if exact else path.name,device=None if exact else engine.device_status)

def retrieve(req, folders, engine):
    plan = prepare(folders, req['query'], req['k'])
    result = {'retrieval_plan':plan}
    if req['action']=='seeds':
        result['seed_nodes'] = select_seeds(plan,folders,engine)
    dest = OUTPUT/'retrieval'/plan['run_id']
    dest.mkdir(parents=True)
    for name,data in result.items():
        save(dest/(name+'.json'),data)
    return dict(result, directory=str(dest))
