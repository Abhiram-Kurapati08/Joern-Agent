import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ContextEngineering.normalization.loader import read
from ContextEngineering.normalization.normalizer import normalize
from engine import render, render_preview
from graph_quality import inspect_dot, inventory, method_info, skip_reason, visible


class QualityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ast = self.root / "graphs/ast"
        self.ast.mkdir(parents=True)
        self.path = self.ast / "0-ast.dot"
        (self.root / "input").mkdir()
        (self.root / "input/Example.java").write_text("class Example { void f() {} }")
        self.meta = dict(
            url="https://github.com/example/demo",
            source="Example.java",
            commit="a" * 40,
            graphs={},
            warnings=[],
        )

    def test_content_independent_of_origin(self):
        self.assertEqual(inspect_dot(self.path, {})["content"], "MISSING")
        self.path.write_text("not a graph")
        self.assertEqual(inspect_dot(self.path, {})["content"], "PARSE_ERROR")
        self.path.write_text('digraph "f" {}')
        self.assertEqual(inspect_dot(self.path, {})["content"], "EMPTY")
        self.path.write_text('digraph "f" {\n"1" [label = <METHOD, 1<BR/>f> ]\n}')
        row = inventory(self.root)[0][self.path]
        self.assertEqual(row["edges"], 0)
        self.assertTrue(visible(row))
        self.assertIsNone(skip_reason(row))
        self.path.write_text('digraph "f" {\n"1" [label = <> ]\n"2" [label = <> ]\n"1" -> "2"\n}')
        nodes = {"1": dict(labelV="METHOD", NAME="f", IS_EXTERNAL="true"), "2": dict(labelV="BLOCK")}
        self.assertEqual(inspect_dot(self.path, {})["content"], "UNLABELED")
        row = inventory(self.root, nodes)[0][self.path]
        self.assertEqual(row["content"], "PLACEHOLDER_ONLY")
        self.assertFalse(visible(row))
        self.assertTrue(visible(row, {"EXTERNAL_METHOD"}))
        nodes["2"]["labelV"] = "CALL"
        self.assertEqual(inspect_dot(self.path, nodes)["content"], "UNLABELED")

    def test_origins(self):
        def info(name, **attrs):
            return method_info(
                dict(NAME=name, LINE_NUMBER=1, **attrs), ["void f() {}"], "Example.java"
            )

        self.assertTrue(info("f")["has_implementation"])
        self.assertFalse(info("f", IS_EXTERNAL="true")["has_implementation"])
        self.assertEqual(info("g")["method_category"], "UNKNOWN")
        self.assertEqual(info("<clinit>")["method_category"], "SYNTHETIC_METHOD")
        self.assertEqual(
            info("<operator>.add", IS_EXTERNAL="true")["method_category"], "INTERNAL_OPERATOR"
        )
        self.assertEqual(info("<init>")["method_category"], "CONSTRUCTOR")
        self.assertEqual(info("<lambda>0")["method_category"], "LAMBDA")

    def test_render_manifest_and_deferred_preview(self):
        self.path.write_text('digraph "f" {}')
        ctor = self.ast / "1-ast.dot"
        ctor.write_text('digraph "&lt;init&gt;" {\n"2" [label = <METHOD, 1<BR/>&lt;init&gt;> ]\n}')
        with patch("engine.run") as run:
            render(self.root, "dot", lambda _: None, self.meta, [self.ast])
            run.assert_not_called()
        report = read(self.root / "manifest.json")
        self.assertEqual(report["graph_quality"]["svg_skipped"], 2)
        self.assertEqual(report["previews"]["ast/0-ast.dot"]["reason"], "EMPTY")
        self.assertEqual(report["previews"]["ast/1-ast.dot"]["reason"], "DEFERRED")
        self.assertTrue(self.path.is_file())
        self.assertTrue(render_preview(ctor).is_file())

    def test_normalization_ignores_visibility(self):
        self.path.write_text('digraph "f" {\n"1" [label = <METHOD, 1<BR/>f> ]\n}')
        cdg = self.root / "graphs/cdg"
        cdg.mkdir()
        (cdg / "0-cdg.dot").write_text('digraph "f" {}')
        (self.root / "manifest.json").write_text(json.dumps(self.meta))
        from ContextEngineering.normalization.loader import Analysis, inspect

        job = Analysis(inspect(self.root), self.root, None, None)
        with patch("graph_quality.visible", return_value=False):
            _, first = normalize(job, output=self.root / "out")
        with patch("graph_quality.visible", return_value=True):
            _, second = normalize(job, output=self.root / "out")
        for field in ("nodes", "edges"):
            self.assertEqual(first["normalized_graph"][field], second["normalized_graph"][field])
        self.assertEqual(first["normalized_graph"]["statistics"]["functions"], 1)
        groups = first["normalization_report"]["graph_quality"]["by_graph"]
        self.assertEqual(groups["CDG"]["content"]["EMPTY"], 1)
        self.assertEqual(groups["CFG"]["status"], "MISSING")
