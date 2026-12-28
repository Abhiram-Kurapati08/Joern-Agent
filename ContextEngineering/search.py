"""Offline FAISS cosine and BM25 search. JSON-lines desktop worker."""
import os, sys, re, math, json, hashlib
from collections import Counter
from functools import lru_cache
from catalog import build, runs, read, save, Path, VERSION

os.environ['HF_HUB_OFFLINE']='1'
os.environ['TOKENIZERS_PARALLELISM']='false'
os.environ['HF_HUB_DISABLE_PROGRESS_BARS']='1'
CUDA_DIR=Path(__file__).resolve().parents[1]/'.venv'/'cuda'
CPU_ONLY=os.getenv('GRAPH_STUDIO_CPU')=='1'
if not CPU_ONLY and (CUDA_DIR/'torch/__init__.py').exists():
    sys.path.insert(0,str(CUDA_DIR))
device_status=None

def tokens(s):
    return re.findall(r'[^\W_]+', re.sub(r'([a-z0-9])([A-Z])',r'\1 \2',s).lower())

def model_path():
    for name in ('BAAI/bge-m3','sentence-transformers/all-MiniLM-L6-v2'):
        for p in (Path.home()/'.cache/huggingface/hub'/('models--'+name.replace('/','--'))/'snapshots').glob('*'):
            if any((p/f).is_file() for f in ['pytorch_model.bin','model.safetensors']):
                return p
    raise ValueError('Download BAAI/bge-m3 to the local Hugging Face cache first')

@lru_cache(maxsize=1)
def model(path):
    import torch
    from transformers import AutoTokenizer,AutoModel
    torch.set_num_threads(min(6,os.cpu_count() or 2))
    return AutoTokenizer.from_pretrained(path,local_files_only=True),AutoModel.from_pretrained(path,local_files_only=True).eval()

def vectors(path,docs):
    global device_status, CPU_ONLY
    import torch
    tokenizer,encoder=model(path)
    if not CPU_ONLY and torch.cuda.is_available():
        try:
            result=encode(path,docs,tokenizer,encoder.to('cuda'),'cuda')
            device_status=torch.cuda.get_device_name(0)
            return result
        except (RuntimeError,OSError) as error:
            print('CUDA unavailable, retrying on CPU:',error,file=sys.stderr)
            CPU_ONLY=True
        encoder.to('cpu')
        torch.cuda.empty_cache()
    result=encode(path,docs,tokenizer,encoder,'cpu')
    device_status='CPU'
    return result

def encode(path,docs,tokenizer,encoder,device):
    import torch
    batches=[]
    with torch.inference_mode():
        for i in range(0,len(docs),6):
            inputs=tokenizer(docs[i:i+6],padding=True,truncation=True,max_length=256,return_tensors='pt')
            inputs=inputs.to(device)
            hidden=encoder(**inputs).last_hidden_state
            if 'bge-m3' in str(path):
                v=hidden[:,0]
            else:
                mask=inputs['attention_mask'].unsqueeze(-1)
                v=(hidden*mask).sum(1)/mask.sum(1)
            batches.append(torch.nn.functional.normalize(v.float(),dim=1))
    return torch.cat(batches).contiguous().cpu().numpy()

def index(folder,force=False,dense_only=False):
    import faiss
    dest=folder/'catalog'
    path=model_path()
    stamp=hashlib.sha256((folder/'normalized_graph.json').read_bytes()).hexdigest()
    meta=dest/'function_id_mapping.json'
    key=str(path.parents[1].name)+'/'+path.name
    if not force and (dense_only or (dest/'bm25.json').exists()) and all((dest/f).exists() for f in ['function_id_mapping.json','function_catalog.json','vectors.faiss']):
        info=read(meta)
        if ((dense_only or info.get('has_keyword_index',True)) and info['model']==key and info['graph_sha256']==stamp
                and info.get('catalog_version')==VERSION
                and info.get('catalog_hash')==hashlib.sha256((dest/'function_catalog.json').read_bytes()).hexdigest()):
            return info
    rows=build(folder)
    docs=[]; counts=[]
    for r in rows:
        title=' '.join(tokens(r['name']))
        calls=' '.join(dict.fromkeys(c['name'] for c in r['calls']))
        docs.append(title+' . '+r['class_name']+' . '+r['signature']+' . '+' '.join(tokens(calls))[:300]+' . '+r['source'])
        if not dense_only: counts.append(Counter(tokens((title+' ')*3+r['source'])))
    x=vectors(path,docs)
    db=faiss.IndexFlatIP(x.shape[1])
    db.add(x)
    tmp=dest/'vectors.tmp'
    tmp.write_bytes(faiss.serialize_index(db).tobytes())
    tmp.replace(dest/'vectors.faiss')
    if not dense_only: save(dest/'bm25.json',counts)
    info=dict(has_keyword_index=not dense_only,function_ids=[r['function_id'] for r in rows],model=key,graph_sha256=stamp,dimensions=x.shape[1],
              catalog_version=VERSION,catalog_hash=hashlib.sha256((dest/'function_catalog.json').read_bytes()).hexdigest())
    save(meta,info)
    return info

def bm25(counts,query):
    sizes=[sum(c.values()) for c in counts]
    avg=sum(sizes)/len(sizes)
    scores=[0.]*len(counts)
    for term in set(tokens(query)):
        df=sum(term in c for c in counts)
        weight=math.log(1+(len(counts)-df+.5)/(df+.5))
        for i,c in enumerate(counts):
            tf=c.get(term,0)
            scores[i]+=weight*tf*2.2/(tf+1.2*(.25+.75*sizes[i]/avg))
    return scores

def bundle(graph, ids, seed, score, limit=10):
    """Traverse one local call hop in either direction and shared external references."""
    nodes={n['node_id']:n for n in graph['nodes']}
    if seed not in nodes:
        raise ValueError('Seed missing from normalized graph. Rebuild the catalog.')
    owners={}
    for e in graph['edges']:
        if e['edge_type']=='CONTAINS_CALL' and e['resolution_status']=='resolved' and e['source'] in ids:
            owners.setdefault(e['target'],set()).add(e['source'])
    outgoing={i:{} for i in ids}
    for e in graph['edges']:
        if e['edge_type']!='CALLS': continue
        a,b=e['source'],e['target']
        if a not in ids:
            candidates=owners.get(a,set())
            if len(candidates)!=1:continue
            a=next(iter(candidates))
        if a==b or b not in nodes:continue
        resolved=e['resolution_status']=='resolved'
        if b in ids and not resolved:continue
        if b not in ids and nodes[b]['node_type']!='EXTERNAL_METHOD':continue
        outgoing[a][b]=outgoing[a].get(b,False) or resolved
    result=[dict(id=seed,role='Seed',bm25=score,reason=f'BM25 score {score:.4f}')]
    candidates=[]
    for other,targets in outgoing.items():
        if other==seed:continue
        direct=[]
        if other in outgoing[seed]:direct.append('Callee')
        if seed in targets:direct.append('Caller')
        common=sorted(k for k in targets.keys() & outgoing[seed].keys() if k not in ids)
        if not direct and not common:continue
        labels=sorted({(nodes[k]['name'] or k)+'()'+('' if targets[k] and outgoing[seed][k] else ' (unresolved)') for k in common})
        role=' + '.join(direct) or 'Shared reference'
        why=['Called by seed' if d=='Callee' else 'Calls seed' for d in direct]
        if labels:why.append('Both reference '+', '.join(labels))
        candidates.append((not direct,-len(common),nodes[other].get('start_line') or 0,other,role,' · '.join(why)))
    for _,_,_,other,role,reason in sorted(candidates)[:limit-1]:
        result.append(dict(id=other,role=role,reason=reason))
    return result

def dense_hits(dest, ids, q, limit):
    import faiss, numpy as np
    db=faiss.deserialize_index(np.frombuffer((dest/'vectors.faiss').read_bytes(),dtype='uint8'))
    if db.ntotal!=len(ids) or db.d!=q.shape[1] or db.metric_type!=faiss.METRIC_INNER_PRODUCT:
        raise ValueError('FAISS index mismatch. Rebuild the index.')
    scores,order=db.search(q,min(limit,len(ids)))
    return [(ids[i],float(s)) for i,s in zip(order[0],scores[0]) if i>=0]

def search(folders,query,mode='Hybrid'):
    dense={}; counts=[]; ids=[]
    scopes=[]
    q=vectors(model_path(),[query]) if mode in ('Semantic','Hybrid') else None
    for folder in folders:
        dest=folder/'catalog'
        if q is None:
            if not (dest/'function_catalog.json').exists() or read(dest/'function_catalog.json').get('catalog_version')!=VERSION:
                build(folder)
            rows=read(dest/'function_catalog.json')['functions']
            batch=[r['function_id'] for r in rows]
            counts.extend(Counter(tokens((' '.join(tokens(r['name']))+' ')*3+r['source'])) for r in rows)
        else:
            batch=index(folder)['function_ids']
            counts.extend(read(dest/'bm25.json'))
        ids.extend(batch)
        if mode=='BM25 + Graph':scopes.append((folder,set(batch)))
        if q is not None:
            dense.update(dense_hits(dest,batch,q,len(batch)))
    if len(set(ids))!=len(ids): raise ValueError('Duplicate function IDs across runs')
    scores=Counter()
    lexical=dict(zip(ids,bm25(counts,query)))
    if mode=='BM25 + Graph':
        if not lexical or max(lexical.values())<=0:return []
        seed=max(lexical,key=lexical.get)
        folder,local=next(pair for pair in scopes if seed in pair[1])
        return bundle(read(folder/'normalized_graph.json'),local,seed,lexical[seed])
    for values in [dense,lexical if mode!='Semantic' else {}]:
        for rank,k in enumerate(sorted(values,key=values.get,reverse=True),1):
            if values is dense or values[k]>0:
                scores[k]+=1/(60+rank)
    return [dict(id=k,cosine=dense.get(k),bm25=lexical[k]) for k,_ in scores.most_common(10)]

def handle(req):
    folders=[Path(p) for p in req['folders']]
    if req['action'] in ('plan','seeds'):
        from retrieval import retrieve
        return retrieve(req, folders, sys.modules[__name__])
    if req['action']=='search':
        return search(folders,req['query'],req['mode'])
    if req['action']=='catalog':
        return [len(build(p)) for p in folders]
    return [index(p,True) for p in folders]

if __name__=='__main__':
    if '--build' in sys.argv:
        folders=list(runs())
        for f in folders:
            info=index(f)
            print(f.name,len(info['function_ids']),info['model'],flush=True)
        for q in ['verify administrator login password','find visits by pet id','test setters']:
            print(q,[x['id'][:9] for x in search(folders,q)[:3]])
    else:
        if '--warm' in sys.argv:
            try:
                vectors(model_path(),['Graph Studio'])
                print(json.dumps(dict(warm=True,device=device_status)),flush=True)
            except Exception as e:
                print(json.dumps(dict(warm=True,error=str(e))),flush=True)
        for line in sys.stdin:
            try: print(json.dumps(dict(result=handle(json.loads(line)),device=device_status)),flush=True)
            except Exception as e: print(json.dumps(dict(error=str(e))),flush=True)
