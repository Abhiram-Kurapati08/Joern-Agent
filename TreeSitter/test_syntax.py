import unittest
from parsers.treesitter_engine import parse, syntax_dot


class SyntaxTests(unittest.TestCase):
    def test_methods(self):
        info, scopes = parse(b'import java.util.List; class X { X(){} int f(int x){return g(x);} void f(){ a.b(); } }')
        self.assertFalse(info['has_errors'])
        self.assertEqual(len(scopes),4)
        self.assertEqual(len(info['imports']),1)
        self.assertEqual([c['name'] for c in info['calls']],['g','b'])
        self.assertEqual(info['calls'][1]['receiver'],'a')
        self.assertIn('label=";"',syntax_dot(scopes[0][1],'test',False))
        self.assertNotIn('label=";"',syntax_dot(scopes[0][1],'test',True))

    def test_invalid(self):
        info, _ = parse(b'class Broken { void f( }')
        self.assertTrue(info['has_errors'])
        self.assertTrue(info['diagnostics'])

    def test_empty(self):
        info, _ = parse(b'')
        self.assertFalse(info['methods'] or info['calls'] or info['imports'])


if __name__=='__main__':
    unittest.main()
