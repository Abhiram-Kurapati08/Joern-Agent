import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from search import bundle

class GraphBundleTest(unittest.TestCase):
    def test_evidence(self):
        ids=set('abcde')
        nodes=[dict(node_id=k,node_type='FUNCTION',name=k) for k in ids]
        nodes.append(dict(node_id='x',node_type='EXTERNAL_METHOD',name='lookup'))
        def edge(a,b,kind='CALLS',status='resolved'):
            return dict(source=a,target=b,edge_type=kind,resolution_status=status)
        graph=dict(nodes=nodes,edges=[
            edge('a','s','CONTAINS_CALL'),edge('s','b'),edge('a','b'),
            edge('c','a'),edge('a','a'),edge('a','x',status='unresolved'),
            edge('d','x'),edge('e','a',status='unresolved')])
        result=bundle(graph,ids,'a',2)
        self.assertEqual([x['role'] for x in result],['Seed','Callee','Caller','Shared reference'])
        self.assertIn('unresolved',result[-1]['reason'])
        self.assertEqual(len(bundle(graph,ids,'a',2,limit=2)),2)
        self.assertEqual(len(bundle(graph,ids,'e',2)),1)
