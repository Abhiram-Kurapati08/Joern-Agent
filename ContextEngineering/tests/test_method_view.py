"""Exercise saved method records and the actual Qt source navigation."""
import json
import os
import unittest
from ContextEngineering.catalog import ROOT

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from ContextEngineering.ui.catalog_tab import CatalogTab


class MethodViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.tab=CatalogTab()
        cls.tab.refresh()
        if not cls.tab.rows:
            raise unittest.SkipTest('Build saved catalogs before testing the viewer')

    def setUp(self):
        self.tab.reset()

    def test_source_spans_and_labels(self):
        k=self.tab
        for i,ident in enumerate(k.shown):
            r,m=k.rows[ident]
            k.list.setCurrentRow(i)
            self.assertEqual(json.loads(k.raw.toPlainText())['function'],r)
            self.assertEqual(k.code.first,r['start_line'])
            self.assertEqual(k.code.document().blockCount(),r['end_line']-r['start_line']+1)
            self.assertEqual(k.code.toPlainText(),r['indent']+r['source'].replace('\r\n','\n'))
            content=r['source'].encode()
            for base,parser in ((ROOT,'joern'),(ROOT/'TreeSitter','tree_sitter')):
                job=m['analysis_ids'].get(parser)
                if not job:continue
                path=base/'outputs'/job/'input'/m['source_file'].replace('\\','/').split('/')[-1]
                if path.exists():
                    lines=path.read_bytes().splitlines(keepends=True)
                    self.assertIn(content,b''.join(lines[r['start_line']-1:r['end_line']]))
                    break
            else:
                self.fail('Missing original Java source')
            for key in ('calls','conditions','returns','variables','parameters','exceptions','lambdas'):
                for j,x in enumerate(r[key]):
                    original=b''.join(lines[x['line']-1:x['end_line']])[x['column']-1:]
                    self.assertTrue(original.startswith(x['code'].encode()))
                    segment=content[x['focus_start']:x['focus_end']].decode()
                    self.assertEqual(segment,x['name'] if key=='calls' else x['code'])
                    self.assertEqual(x['focus_line'],r['start_line']+content[:x['focus_start']].count(b'\n'))
                    if key=='calls':
                        k.goto_source(QUrl(f'source:{key}/{j}'))
                        sel=k.code.extraSelections()
                        self.assertEqual(sel[-1].cursor.selectedText(),x['name'])
            if r['name']=='getAll' and m['repository']=='FoodFrenzy':
                self.assertNotIn('Parameters',k.overview.toPlainText())
                self.assertIn('List<Admin>',k.overview.toPlainText())

    def test_query_edits_hide_previous_result(self):
        k=self.tab
        k.query.setText('password')
        self.assertFalse(k.shown)
        self.assertFalse(k.code.toPlainText())
        self.assertFalse(k.raw.toPlainText())
        self.assertFalse(k.overview.toPlainText())
        k.reset()
        self.assertTrue(k.shown)
        self.assertFalse(k.query.text())
