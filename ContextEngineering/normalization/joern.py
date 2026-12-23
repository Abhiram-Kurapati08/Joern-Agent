"""Adapters for Joern GraphML, fixed-format per-method DOT and engine.py projections."""

import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .loader import read

KINDS = dict(
    METHOD="FUNCTION",
    METHOD_PARAMETER_IN="PARAMETER",
    PARAM="PARAMETER",
    METHOD_PARAMETER_OUT="PARAMETER_OUT",
    METHOD_RETURN="METHOD_EXIT",
    LOCAL="VARIABLE",
    MEMBER="FIELD",
    TYPE_REF="TYPE",
    FIELD_IDENTIFIER="IDENTIFIER",
    NAMESPACE="PACKAGE",
    NAMESPACE_BLOCK="PACKAGE",
    META_DATA="METADATA",
    CONTROL_STRUCTURE="STATEMENT",
    CALL="CALL_SITE",
)
REL = dict(
    AST="AST_CHILD",
    CFG="CONTROL_FLOW",
    DDG="DATA_DEPENDENCY",
    REACHING_DEF="DATA_DEPENDENCY",
    CDG="CONTROL_DEPENDENCY",
    CALL="CALLS",
    EVAL_TYPE="HAS_TYPE",
)


def projection_rows(path):
    """engine.write_dot quotes both IDs and labels with json.dumps."""
    decoder = json.JSONDecoder()
    for row in path.read_text("utf8").splitlines():
        if row.startswith('"'):
            source, offset = decoder.raw_decode(row)
            tail = row[offset:].strip()
            if tail == ";":
                yield source, None
            else:
                target, offset = decoder.raw_decode(tail.removeprefix("-> "))
                label = (
                    tail.removeprefix("-> ")[offset:]
                    .strip()
                    .removeprefix("[label=")
                    .removesuffix("];")
                )
                yield source, dict(source=source, target=target, relation=json.loads(label))


def cpg(job):
    if job.xml:
        root = ET.parse(job.xml)
        keys = {k.get("id"): k.get("attr.name") for k in root.findall("{*}key")}

        def attrs(x):
            return {keys.get(d.get("key"), d.get("key")): (d.text or "").strip() for d in x}

        return (
            job.xml,
            {x.get("id"): attrs(x) for x in root.findall(".//{*}node")},
            [(x.get("source"), x.get("target"), attrs(x)) for x in root.findall(".//{*}edge")],
        )
    path = job.joern / "graphs/cpg/export.dot"
    if not path.exists():
        return path, {}, []
    # The full CPG can be too large to send through a Graphviz layout engine.
    nodes, edges = {}, []
    statement = re.compile(r'\s*"(\d+)"(?:\s*->\s*"(\d+)")?\s*\[(.*)\];', re.S)
    attribute = re.compile(r'(\w+)="((?:\\.|[^"\\])*)"')
    for row in re.split(r"(?<=\];)\n", path.read_text("utf8").partition("{")[2]):
        if not row.strip().startswith('"'):
            continue
        item = statement.fullmatch(row)
        if not item:
            raise ValueError(f"Unexpected CPG statement {row[:80]}")
        a, b, attrs = item.groups()
        props = {k: v.replace(r"\"", '"') for k, v in attribute.findall(attrs)}
        if b:
            edges.append((a, b, dict(props, labelE=props["label"])))
        else:
            nodes[a] = dict(props, labelV=props["label"])
    return path, nodes, edges


def link(g, a, b, raw, props, rel, value, child):
    facts = {}
    if rel == "AST":
        facts["order"] = child.get("ORDER")
    if rel == "ARGUMENT":
        facts["position"] = child.get("ARGUMENT_INDEX")
    if rel in ("DDG", "REACHING_DEF"):
        facts["variable"] = value or ""
    elif rel in ("CFG", "CDG", "TRUE_BODY", "FALSE_BODY"):
        facts["branch"] = value or {"TRUE_BODY": "true", "FALSE_BODY": "false"}.get(rel)
    unresolved = rel == "CALL" and "<unresolved" in child.get("FULL_NAME", "")
    g.edge(a, b, raw, REL.get(rel, rel), props, unresolved, **facts)


def load(g):
    job = g.job.joern
    from graph_quality import inventory

    path, nodes, edges = cpg(g.job)
    g.quality = inventory(job, nodes)
    rows, methods, issues = g.quality
    g.begin("CPG", f"{job.name}/{path.relative_to(job).as_posix()}")
    anchors = {}
    conditions = {b for a, b, p in edges if p["labelE"] == "CONDITION"}
    for i, p in nodes.items():
        raw = p["labelV"]
        name = p.get("NAME") or p.get("CODE") or p.get("CANONICAL_NAME")
        full = p.get("FULL_NAME")
        kind = KINDS.get(raw, raw)
        local = p.get("IS_EXTERNAL") != "true" and (
            p.get("LINE_NUMBER")
            or p.get("FILENAME") == Path(g.path).name
            or raw == "FILE"
            and name == Path(g.path).name
        )
        if raw == "TYPE_DECL":
            kind = (
                ("INTERFACE" if "interface " in p.get("CODE", "") else "CLASS") if local else "TYPE"
            )
        if raw == "METHOD" and name == "<init>":
            kind = "CONSTRUCTOR"
        if raw == "CALL" and name.startswith("<operator>"):
            kind = "OPERATOR"
        if i in conditions and kind == "OPERATOR":
            kind = "CONDITION"
        line = int(p["LINE_NUMBER"]) if p.get("LINE_NUMBER") else None
        key = (
            ("declaration", full, line, p.get("COLUMN_NUMBER")) if raw == "METHOD" and full else None
        )
        if key and key in g.index:
            g.warnings.add(f"Ambiguous declaration {full}")
            key = None
        nid = anchors[i] = g.node(
            i,
            raw,
            kind,
            name,
            p,
            key=key,
            line=line,
            local=local,
            end=p.get("LINE_NUMBER_END"),
            column=p.get("COLUMN_NUMBER"),
            last=p.get("COLUMN_NUMBER_END"),
            full=full.split(":", 1)[0] if full and raw == "METHOD" else full,
            signature=p.get("SIGNATURE"),
        )
        if raw == "METHOD":
            g.nodes[nid].properties = {**p, **methods[i]}
        if key:
            g.index[key].add(nid)
        if raw == "METHOD" and full:
            g.index["full", full].add(nid)
        if local:
            if kind == "FILE":
                g.index["file"].add(nid)
            if kind == "IMPORT":
                name = p["CODE"].rstrip(";")
            g.index[kind, name, line].add(nid)
    for a, b, p in edges:
        rel = p["labelE"]
        link(g, a, b, rel, p, rel, p.get("property"), nodes[b])
    for view in ("AST", "CFG", "DDG", "CDG", "PDG"):
        for file in sorted((job / "graphs" / view.lower()).glob("*.dot")):
            entry = rows[file]
            if entry["content"] == "PARSE_ERROR":
                g.warnings.add(f"{file.name}: {entry['error']}")
                continue
            method(g, file, view, nodes, anchors)
    for view in ("CALL_GRAPH", "DEPENDENCY_GRAPH"):
        folder = job / "graphs" / view.lower()
        if (folder / "edges.json").exists() or (folder / "graph.dot").exists():
            derived(g, folder, view)


def method(g, path, view, nodes, anchors):
    g.begin(view, f"{g.job.joern.name}/{view}/{path.name}")
    # Joern emits quoted decimal IDs and HTML labels, one statement per line.
    for row in re.split(r'\n(?=\s*(?:"\d+"|node\s*\[|}\s*$))', path.read_text("utf8")):
        if not row.strip().startswith('"'):
            continue
        edge = re.match(r'\s*"(\d+)"\s*->\s*"(\d+)"(.*)', row, re.S)
        if edge:
            a, b, tail = edge.groups()
            label = re.search(r'label\s*=\s*"(.*)"', tail, re.S)
            value = html.unescape(label[1]) if label else ""
            rel = view
            if view == "PDG":
                rel, _, value = value.partition(":")
                value = value.removeprefix(" ")
            for endpoint in (a, b):
                if (g.artifact, endpoint) not in g.ids:
                    anchor = anchors.get(endpoint)
                    g.node(
                        endpoint,
                        "implicit",
                        g.nodes[anchor].node_type if anchor else "UNKNOWN",
                        None,
                        dict(implicit=True),
                        match=anchor,
                        local=False,
                    )
            link(
                g,
                a,
                b,
                label[1] if label else view,
                dict(statement=row),
                rel,
                value,
                nodes.get(b, {}),
            )
            continue
        item = re.match(r'\s*"(\d+)"\s*\[label\s*=\s*<(.*)>\s*\]', row)
        if not item:
            single = re.fullmatch(r'\s*"([^"]+)"\s*(?:\[.*\])?;?\s*', row)
            if single:
                i = single[1]
                if (g.artifact, i) not in g.ids:
                    g.node(i, "untyped DOT", "UNKNOWN", None, dict(statement=row), local=False)
                continue
            raise ValueError(f"Unexpected Joern DOT in {path}: {row[:100]}")
        i, label = item.groups()
        if (g.artifact, i) in g.ids:
            continue
        title, *parts = html.unescape(label).split("<BR/>")
        raw, _, line = title.partition(", ")
        line = int(line) if line.isdigit() else None
        p = nodes.get(i, {})
        match = anchors.get(i)
        expected = {
            p.get("labelV"),
            p.get("NAME"),
            "PARAM" if p.get("labelV") == "METHOD_PARAMETER_IN" else None,
        }
        if match and not raw and nodes[i].get("LINE_NUMBER"):
            g.warnings.add(f"Unlabeled DOT node {i} matched by job-local CPG ID")
        if match and raw and (raw not in expected or (line and str(line) != p.get("LINE_NUMBER"))):
            match = None
            g.warnings.add(f"Conflicting DOT identity {i} ({raw})")
        kind = KINDS.get(raw, raw)
        if raw.startswith("<operator>"):
            kind = "OPERATOR"
        name = parts[0] if parts else raw
        if raw == "METHOD" and i not in nodes and line:
            # Only reconcile job-local declarations verified by ID, name and line.
            candidate = g.unique(("dot declaration", i, name, line))
            if view != "CFG":
                match = candidate
        if raw == "METHOD" and view == "CFG":
            kind, match = "METHOD_ENTRY", None
        nid = g.node(
            i,
            raw or "unlabeled",
            kind if not match else g.nodes[match].node_type,
            name,
            dict(label=label, declaration_id=anchors.get(i))
            if kind == "METHOD_ENTRY"
            else dict(label=label),
            match=match,
            line=line,
            local=bool(line),
        )
        if raw == "METHOD" and view != "CFG" and i not in nodes and line:
            g.index["dot declaration", i, name, line].add(nid)
            g.index[kind, name, line].add(nid)
            g.nodes[nid].properties = {**g.nodes[nid].properties, **g.quality[1].get(i, {})}


def derived(g, folder, view):
    path = folder / "edges.json"
    labels = set()
    dot_path = folder / "graph.dot"
    projected = []
    if dot_path.exists():
        for source, edge in projection_rows(dot_path):
            labels.add(source)
            if edge:
                projected.append(edge)
    if path.exists():
        rows = read(path)
        if dot_path.exists() and rows != projected:
            raise ValueError(f"Conflicting DOT and JSON projections in {folder}")
    else:
        path, rows = dot_path, projected
    g.begin(view, f"{g.job.joern.name}/{view}/{path.name}")
    for r in rows:
        labels.update([r["source"], r["target"]])
    symbolic = {r["target"] for r in rows if "unverified" in r["relation"]}
    for name in sorted(labels):
        file = name == Path(g.path).name
        match = g.unique("file" if file else ("full", name))
        kind = (
            "FILE"
            if file
            else "FUNCTION"
            if view == "CALL_GRAPH"
            else "TYPE"
            if ":" not in name
            else "EXPRESSION"
        )
        if name in symbolic:
            kind, match = "SYMBOL", None
        g.node(name, "projection label", kind, name, dict(label=name), match=match, local=file)
    for r in rows:
        raw = r["relation"]
        kind = {
            "CPG CALL edge": "CALLS",
            "symbolic target; unverified": "REFERENCES",
            "import": "IMPORTS",
            "type reference": "REFERENCES",
            "method reference": "REFERENCES",
        }.get(raw, "UNKNOWN")
        g.edge(
            r["source"],
            r["target"],
            raw,
            kind,
            r,
            raw != "CPG CALL edge" or "<unresolved" in r["target"],
            relation=raw,
        )
