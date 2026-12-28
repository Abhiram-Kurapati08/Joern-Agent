import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from pydantic import ValidationError

from ContextEngineering.normalization.graph import Builder
from ContextEngineering.normalization.joern import cpg
from ContextEngineering.normalization.loader import (
    ROOT,
    Analysis,
    discover,
    identity,
    read,
)
from ContextEngineering.normalization.normalizer import graphml, normalize
from ContextEngineering.normalization.schemas import Graph

META = dict(url="https://github.com/example/demo", commit="a" * 40, source="src/Example.java")


def sample(root, name="first"):
    folder = root / "outputs" / name
    (folder / "input").mkdir(parents=True)
    (folder / "input/Example.java").write_text("class Example { void f(int a){} void f(String a){} }")
    (folder / "manifest.json").write_text(json.dumps(META))
    graph = folder / "graphs/cpg"
    graph.mkdir(parents=True)
    (graph / "export.dot").write_text("""digraph {
  "1" [label="METHOD" FULL_NAME="Example.f:void(int)" NAME="f" LINE_NUMBER="1" COLUMN_NUMBER="22"];
  "2" [label="METHOD" FULL_NAME="Example.f:void(String)" NAME="f" LINE_NUMBER="1" COLUMN_NUMBER="38"];
  "3" [label="LOCAL" NAME="a" LINE_NUMBER="1"];
  "4" [label="LOCAL" NAME="a" LINE_NUMBER="1"];
  "1" -> "3" [label="AST"];
  "1" -> "3" [label="CFG"];
  "1" -> "3" [label="REACHING_DEF" property="a"];
  "1" -> "3" [label="REACHING_DEF" property="a"];
  "2" -> "4" [label="UNRECOGNIZED"];
}""")
    return folder


class Integrity(unittest.TestCase):
    def test_repeat_preserves_locked_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample(root)
            job = discover(root)[0][0]
            first, files = normalize(job, output=root / "results")
            old = first / "normalized_graph.json"
            original = old.read_bytes()
            old.chmod(0o444)
            try:
                with old.open("rb"):
                    second, again = normalize(job, output=root / "results")
                self.assertNotEqual(first, second)
                self.assertEqual(old.read_bytes(), original)
                self.assertEqual(files["node_id_mapping"], again["node_id_mapping"])
                for key, value in again.items():
                    self.assertEqual(read(second / (key + ".json")), value)
                self.assertFalse(list(first.parent.glob(".pending-*")))
            finally:
                old.chmod(0o666)

    def test_scope(self):
        key = identity(META, "hash")
        for url in ("git@github.com:Example/Demo.git", "https://github.com/example/demo.git/"):
            self.assertEqual(key, identity(dict(META, url=url), "hash"))
        for change in (
            dict(commit="b" * 40),
            dict(source="other/Example.java"),
            dict(url="https://github.com/other/demo"),
        ):
            self.assertNotEqual(key, identity(dict(META, **change), "hash"))
        with self.assertRaises(ValueError):
            identity(dict(META, sha256="wrong"), "hash")

    def test_partial_overloads_and_multigraph(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = sample(root)
            job = discover(root)[0][0]
            _, files = normalize(job, output=root / "out")
            graph = files["normalized_graph"]
            self.assertEqual(len({n["node_id"] for n in graph["nodes"]}), 4)
            self.assertEqual(len({e["edge_id"] for e in graph["edges"]}), 5)
            self.assertEqual(sum(e["edge_type"] == "DATA_DEPENDENCY" for e in graph["edges"]), 2)
            self.assertIn("Missing CFG", files["validation_report"]["warnings"])
            self.assertIn("Unknown relationship UNRECOGNIZED", files["validation_report"]["warnings"])
            graphml(graph, root / "graph.xml")
            self.assertEqual(len(ET.parse(root / "graph.xml").findall(".//{*}edge")), 5)
            graph["nodes"][0]["node_type"] = "invalid"
            with self.assertRaises(ValidationError):
                Graph.model_validate(graph)
            (folder / "input/Example.java").write_text("changed")
            with self.assertRaises(ValueError):
                normalize(job, output=root / "out")

    def test_invalid_provenance_direction_range_and_scope(self):
        g = Builder(
            Analysis(identity(META, hashlib.sha256(b"one").hexdigest()), None, None, None),
            b"one",
            "demo",
        )
        g.begin("AST", "sample")
        a = g.node(1, "METHOD", "FUNCTION", "f", {}, line=1)
        b = g.node(2, "LOCAL", "VARIABLE", "v", {}, line=1)
        g.edge(1, 2, "AST", "AST_CHILD")
        self.assertFalse(g.validate())
        g.nodes[a].end_line = 5
        g.nodes[b].repository_version = "bad"
        edge = next(iter(g.edges.values()))
        edge.target = "missing"
        g.ids.clear()
        errors = " ".join(g.validate())
        for issue in ("direction", "range", "scope", "provenance", "Dangling"):
            self.assertIn(issue, errors)

    def test_saved_analyses(self):
        jobs, issues = discover()
        selected = {}
        for j in jobs:
            if j.tree and j.xml:
                selected.setdefault(Path(j.key[2]).name, j)
        if not selected:
            self.skipTest("No paired saved inputs")
        with tempfile.TemporaryDirectory() as tmp:
            for name, j in selected.items():
                with self.subTest(name=name):
                    alt = cpg(SimpleNamespace(joern=j.joern, xml=None))
                    if alt[0].exists():
                        xml = cpg(j)
                        self.assertEqual(set(xml[1]), set(alt[1]))
                        self.assertEqual(len(xml[2]), len(alt[2]))
                    folder, first = normalize(j, output=Path(tmp))
                    graph = Graph.model_validate_json((folder / "normalized_graph.json").read_bytes())
                    self.assertEqual(first["validation_report"]["errors"], [])
                    _, second = normalize(j, output=Path(tmp))
                    for k in ("nodes", "edges"):
                        self.assertEqual(first["normalized_graph"][k], second["normalized_graph"][k])
                    self.assertTrue(
                        all(
                            e.resolution_status == "unresolved"
                            for e in graph.edges
                            if "unverified" in e.original_edge_type
                        )
                    )
                    quality = first["normalization_report"]["graph_quality"]
                    self.assertEqual(
                        quality["exports"], len(list((j.joern / "graphs").glob("*/*.dot")))
                    )
                    self.assertEqual(
                        quality["normalized"]["source_functions"], graph.statistics["functions"]
                    )
                    for n in graph.nodes:
                        origin = n.properties.get("method_category")
                        if origin == "LAMBDA":
                            self.assertIn(
                                n.properties.get("enclosing_method_id"),
                                {m.node_id for m in graph.nodes if m.node_type == "FUNCTION"},
                            )
                        if origin in ("EXTERNAL_METHOD", "INTERNAL_OPERATOR"):
                            self.assertNotEqual(n.node_type, "FUNCTION")
                            self.assertFalse(n.properties["has_implementation"])
                    if name == "AdminServices.java":
                        self.trace(graph, j)
                    other = next((x for x in jobs if x.key != j.key and x.tree), None)
                    if other:
                        with self.assertRaises(ValueError):
                            normalize(replace(j, tree=other.tree), output=Path(tmp))

    def trace(self, graph, job):
        (fn,) = [
            n
            for n in graph.nodes
            if n.node_type == "FUNCTION" and n.name == "validateAdminCredentials"
        ]
        self.assertTrue({"TREE_SITTER", "KNOWLEDGE_GRAPH", "CPG"} <= set(fn.source_graphs))
        source = (job.tree / "input/AdminServices.java").read_text().splitlines()
        self.assertIn(fn.signature, source[fn.start_line - 1])
        nodes = {
            n.node_id: n for n in graph.nodes if fn.start_line <= (n.start_line or 0) <= fn.end_line
        }
        self.assertTrue(
            {"email", "password"} <= {n.name for n in nodes.values() if n.node_type == "PARAMETER"}
        )
        for n in nodes.values():
            if n.node_type == "CONDITION":
                self.assertIn(n.properties["CODE"], source[n.start_line - 1])
            if n.node_type == "CALL_SITE":
                self.assertIn(n.name + "(", source[n.start_line - 1])
        kinds = {e.edge_type for e in graph.edges if e.source in nodes and e.target in nodes}
        self.assertTrue({"DATA_DEPENDENCY", "CONTROL_FLOW", "CONTROL_DEPENDENCY"} <= kinds)


class Desktop(unittest.TestCase):
    def test_refresh_and_worker(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        sys.path.insert(0, str(ROOT / "TreeSitter"))
        from studio import start

        app, tabs = start()
        try:
            self.assertEqual(tabs.count(), 6)
            for i in range(6):
                tabs.setCurrentIndex(i)
                app.processEvents()
                self.assertTrue(tabs.currentWidget().isVisible())
            joern = tabs.widget(0)
            if joern.jobs.count():
                joern.nav.setCurrentRow(0)
                catalog = joern.catalog
                joern.filter_options["ALL"].setChecked(True)
                self.assertEqual(joern.files.count(), len(joern.entries))
                joern.filter_options["ALL"].setChecked(False)
                self.assertIs(joern.catalog, catalog)
                for item in range(joern.files.count()):
                    entry = joern.entries[joern.files.itemData(item)]
                    self.assertEqual(entry["method_category"], "SOURCE_METHOD")
                    self.assertNotIn(entry["content"], ("EMPTY", "PLACEHOLDER_ONLY"))
            tabs.setCurrentIndex(3)
            w = tabs.widget(3)
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                w.root = root
                sample(root)
                w.refresh()
                self.assertEqual(w.jobs.count(), 1)
                self.assertTrue(w.setup.isVisible())
                self.assertFalse(w.results.isVisible())
                self.assertEqual(w.sources.currentText(), "Example.java")
                self.assertEqual(w.table.item(5, 2).text().strip(), "●   Available")
                self.assertIn("Missing", w.table.item(1, 2).text())
                tabs.setCurrentIndex(1)
                sample(root, "new")
                tabs.setCurrentIndex(3)
                self.assertEqual(w.jobs.count(), 2)
                from unittest.mock import patch

                with patch(
                    "ContextEngineering.ui.normalization_tab.normalize",
                    side_effect=lambda j, p: normalize(j, p, root / "results"),
                ):
                    w.go.click()
                    while w.worker.isRunning():
                        app.processEvents()
                        time.sleep(0.01)
                    app.processEvents()
                self.assertTrue(w.files, w.status.text())
                self.assertTrue(w.results.isVisible())
                self.assertIn("Normalization summary", w.summary.toPlainText())
                self.assertEqual(len(w.actions.menu().actions()), 4)
                w.back.click()
                self.assertTrue(w.setup.isVisible())
                w.resume.click()
                self.assertTrue(w.results.isVisible())
                w.toggle_details(None)
                self.assertIn("node_id", w.details.toPlainText())
                w.toggle_details(None)
                self.assertTrue(w.details.toPlainText())
                self.assertTrue(w.canvas.scene().items())
                w.filters[0].setCurrentIndex(0)
                w.search.setText("no match")
                w.filter()
                self.assertFalse(w.focus.count())
        finally:
            tabs.close()
