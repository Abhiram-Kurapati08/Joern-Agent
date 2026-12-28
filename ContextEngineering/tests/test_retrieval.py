import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from ContextEngineering.catalog import save, read, VERSION
from ContextEngineering.retrieval import plan_query, prepare, retrieve


class QueryTests(unittest.TestCase):
    def test_plans(self):
        cases = [
            ('Explain purchase order approval', 'CODE_UNDERSTANDING', ['AST','CFG','DFG','CALL_GRAPH'], 'CALLS','outgoing',2),
            ('Where is admin password checked?', 'BUSINESS_LOGIC', ['AST','CFG','DFG','CALL_GRAPH'], 'CONTROL_FLOW','outgoing',2),
            ('Trace the email data flow', 'DATA_LINEAGE', ['AST','DFG','CALL_GRAPH'], 'DATA_DEPENDENCY','both',2),
            ('Which dependencies does the service use?', 'DEPENDENCY_ANALYSIS', ['DEPENDENCY_GRAPH','CALL_GRAPH'], 'IMPORTS','outgoing',2),
            ('Who calls getAdmin?', 'CALLER_ANALYSIS', ['CALL_GRAPH'], 'CALLS','incoming',1),
            ('What is called by update?', 'CALLEE_ANALYSIS', ['CALL_GRAPH'], 'CALLS','outgoing',1),
            ('Show the control flow', 'CONTROL_FLOW', ['AST','CFG'], 'CONTROL_FLOW','outgoing',2),
            ('Which exceptions are thrown?', 'EXCEPTION_ANALYSIS', ['AST','CFG','CALL_GRAPH'], 'CALLS','outgoing',2),
            ('What breaks if update changes?', 'IMPACT_ANALYSIS', ['CALL_GRAPH','DEPENDENCY_GRAPH'], 'CALLS','incoming',2),
            ('Find the method getAll', 'FUNCTION_LOOKUP', ['AST'], 'AST_CHILD','outgoing',2),
        ]
        for q,intent,graphs,edge,direction,hops in cases:
            with self.subTest(q=q):
                plan=plan_query(q)
                self.assertEqual((plan['intent'],plan['required_graphs'],plan['edge_directions'][edge],plan['max_hops']),
                                 (intent,graphs,direction,hops))

    def test_invalid(self):
        for query,k in [(' ',3),('id: bad',3),('find me',0),('a',11)]:
            with self.assertRaises(ValueError):
                plan_query(query,k)

    def test_scope_and_bypass(self):
        with TemporaryDirectory() as root, patch('ContextEngineering.retrieval.OUTPUT',Path(root)):
            a,b=Path(root)/'a',Path(root)/'b'
            fid='a'*64
            for p in (a,b):
                (p/'catalog').mkdir(parents=True)
                meta=dict(repository='repo',repository_version=p.name,source_file='Example.java',
                          sha256='demo',input_graphs=['AST','DDG'])
                save(p/'manifest.json',meta)
                save(p/'normalized_graph.json',dict(nodes=[dict(node_id=fid,node_type='FUNCTION')]))
                row=dict(function_id=fid,name='run',signature='void run()',class_name='Example',start_line=1,end_line=3)
                save(p/'catalog/function_catalog.json',dict(metadata=meta,functions=[row],catalog_version=VERSION))
            with self.assertRaisesRegex(ValueError,'one repository'):
                prepare([a,b],'explain',3)
            req=dict(query=fid,k=3,action='seeds')
            out=retrieve(req,[a],None)
            self.assertEqual(out['retrieval_plan']['missing_inputs']['Example.java'],['CFG','CALL_GRAPH'])
            self.assertEqual(out['seed_nodes']['seeds'][0]['function_id'],fid)
            self.assertIsNone(out['seed_nodes']['seeds'][0]['cosine'])
            for key in ('retrieval_plan','seed_nodes'):
                self.assertEqual(out[key],read(Path(out['directory'])/(key+'.json')))
            with self.assertRaisesRegex(ValueError,'absent'):
                retrieve(dict(req,query='b'*64),[a],None)
            save(a/'normalized_graph.json',dict(nodes=[]))
            with self.assertRaisesRegex(ValueError,'missing'):
                retrieve(req,[a],None)
