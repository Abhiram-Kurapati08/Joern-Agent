import json
import unittest
from pathlib import Path

class CatalogTests(unittest.TestCase):
    def test_saved_indexes(self):
        paths=list((Path(__file__).resolve().parents[1]/'outputs').glob('*/*/*/catalog/function_id_mapping.json'))
        if not paths:
            self.skipTest('Build a saved index first')
        for path in paths:
            def load(p):
                return json.loads(p.read_bytes())
            dest=path.parent
            graph=load(dest.parent/'normalized_graph.json')
            functions={n['node_id'] for n in graph['nodes'] if n['node_type']=='FUNCTION'}
            rows=load(dest/'function_catalog.json')['functions']
            ids=[r['function_id'] for r in rows]
            self.assertEqual(len(ids),len(set(ids)))
            self.assertTrue(set(ids)<=functions)
            self.assertEqual(ids,load(path)['function_ids'])
            if load(path).get('has_keyword_index',True):
                self.assertEqual(len(ids),len(load(dest/'bm25.json')))
            self.assertTrue((dest/'vectors.faiss').stat().st_size>0)
            for r in rows:
                if r['name']=='validateAdminCredentials' and graph['metadata']['sha256'].startswith('c2bfb38740caaa43'):
                    self.assertEqual([len(r[k]) for k in ('parameters','conditions','calls','returns')],[2,2,7,3])
