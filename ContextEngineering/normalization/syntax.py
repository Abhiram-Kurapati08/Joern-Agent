import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from .loader import ROOT, identity, read

KINDS = dict(
    program="FILE",
    package_declaration="PACKAGE",
    import_declaration="IMPORT",
    class_declaration="CLASS",
    interface_declaration="INTERFACE",
    record_declaration="CLASS",
    enum_declaration="CLASS",
    method_declaration="FUNCTION",
    constructor_declaration="CONSTRUCTOR",
    compact_constructor_declaration="CONSTRUCTOR",
    formal_parameter="PARAMETER",
    spread_parameter="PARAMETER",
    variable_declarator="VARIABLE",
    field_declaration="FIELD",
    method_invocation="CALL_SITE",
    return_statement="RETURN",
    throw_statement="EXCEPTION",
    catch_clause="EXCEPTION",
    block="BLOCK",
    identifier="IDENTIFIER",
    type_identifier="TYPE",
    if_statement="STATEMENT",
)


def classify(p):
    raw = p["kind"]
    if raw == "variable_declarator" and p["field"]:
        return "FIELD"
    if not p["named"]:
        return "TOKEN"
    if raw.endswith("literal") or raw in ("true", "false"):
        return "LITERAL"
    if raw.endswith("_expression"):
        return "EXPRESSION"
    if raw.endswith("_statement"):
        return KINDS.get(raw, "STATEMENT")
    return KINDS.get(raw, "SYNTAX")


def spans(g):
    python = ROOT / "TreeSitter/.venv/Scripts/python.exe"
    if not python.exists():
        g.warnings.add("Tree-sitter environment missing. Only saved JSON facts available.")
        return {}
    cmd = [
        str(python),
        "-B",
        str(Path(__file__).with_name("spans.py")),
        str(g.job.tree),
        Path(g.path).name,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace")[-500:])
    return json.loads(proc.stdout)


def lookup(p):
    kind = classify(p)
    name = p["name"]
    if kind == "CONSTRUCTOR":
        name = "<init>"
    return kind, name, p["name_line"] or p["line"]


def projections(g):
    views = spans(g)
    active = g.job.views
    all_rows = {(p["start"], p["end"], p["kind"]): p for rows in views.values() for p in rows}
    counts = Counter(map(lookup, all_rows.values()))
    seen = {}
    for path, rows in views.items():
        g.begin("TREE_SITTER", f"{g.job.tree.name}/graphs/{path}", "Tree-sitter")
        for p in rows:
            key = p["start"], p["end"], p["kind"]
            kind, name, line = lookup(p)
            if p["condition"] and "CPG" not in active and kind not in ("CALL_SITE", "IDENTIFIER"):
                kind = "CONDITION"
            snippet = g.data[p["start"] : p["end"]].decode()
            display = p["name"] or snippet[:100]
            signature = None
            match = seen.get(key)
            if key not in seen:
                if kind == "FILE":
                    match = g.unique("file")
                    display = Path(g.path).name
                elif kind == "IMPORT":
                    match = g.unique((kind, snippet.rstrip(";"), line))
                elif kind in ("FUNCTION", "CONSTRUCTOR"):
                    # Match the identifier coordinate, declaration header or both.
                    possible = set()
                    header = g.data[p["start"] : p["header_end"] or p["end"]].decode()
                    for candidate in g.index.get((kind, name, line), ()):
                        method = g.nodes[candidate]
                        code = method.properties.get("CODE", "")
                        if method.start_column == p["name_column"] or (
                            code
                            and code != "<empty>"
                            and "".join(header.split()).endswith("".join(code.split()))
                        ):
                            possible.add(candidate)
                    if len(possible) == 1:
                        match = possible.pop()
                    elif possible or g.index.get((kind, name, line)):
                        g.warnings.add(f"Ambiguous declaration {name} line {line}")
                elif kind in ("CLASS", "INTERFACE", "CALL_SITE", "PARAMETER", "VARIABLE", "FIELD"):
                    if counts[kind, name, line] == 1:
                        match = g.unique((kind, name, line))
                        if not match and kind in ("CLASS", "INTERFACE") and line != p["line"]:
                            match = g.unique((kind, name, p["line"]))
                    elif kind == "CALL_SITE":
                        g.warnings.add(f"Ambiguous syntax {kind} {name} line {line}")
                if kind in ("FUNCTION", "CONSTRUCTOR"):
                    signature = g.data[p["start"] : p["header_end"] or p["end"]].decode().strip()
                    if match:
                        method = g.nodes[match]
                        if method.end_line and method.end_line != p["end_line"]:
                            g.warnings.add(f"Conflicting declaration span {name} line {line}")
                            match = None
            nid = seen[key] = g.node(
                p["id"],
                p["kind"],
                kind,
                display,
                p,
                match=match,
                key=key,
                line=p["line"],
                end=p["end_line"],
                column=p["column"],
                last=p["end_column"],
                signature=signature,
            )
            if kind == "FILE":
                g.index["file"].add(nid)
            if kind in ("FUNCTION", "CONSTRUCTOR", "CALL_SITE", "IMPORT"):
                g.index["syntax", kind, snippet if kind == "IMPORT" else p["name"], line].add(nid)
            if p["parent"]:
                g.edge(p["parent"], p["id"], "child", "AST_CHILD", order=p["order"])


def syntax(g):
    projections(g)
    tree = g.job.tree
    info = read(tree / "syntax.json")
    if info.get("has_errors"):
        g.warnings.add("Source contains syntax diagnostics")
    artifact = f"{tree.name}/syntax.json"
    g.begin("TREE_SITTER", artifact, "Tree-sitter")
    for i, m in enumerate(info["methods"]):
        kind = KINDS.get(m["kind"], "UNKNOWN")
        key = kind, m["name"], m["line"]
        match = g.unique(("syntax", *key))
        nid = g.node(f"methods/{i}", m["kind"], kind, m["name"], m, match=match, line=m["line"])
        g.index["caller", f"{m['name']} (L{m['line']})"].add(nid)
    for view, kind in [("imports", "IMPORT"), ("calls", "CALL_SITE")]:
        rows = info[view]
        for i, r in enumerate(rows):
            name = r.get("name") or r["text"]
            match = g.unique(("syntax", kind, name, r["line"]))
            nid = g.node(f"{view}/{i}", view, kind, name, r, match=match, line=r["line"])
            g.index[view, name, r["line"], r.get("caller"), r.get("receiver")].add(nid)
    for view, kind in [("imports", "IMPORT"), ("calls", "CALL_SITE")]:
        path = tree / "graphs" / view / "file.dot"
        if not path.exists():
            continue
        g.begin("TREE_SITTER", f"{tree.name}/graphs/{view}/file.dot", "Tree-sitter")
        for i, r in enumerate(info[view]):
            owner = r.get("caller", Path(g.path).name)
            if (g.artifact, owner) not in g.ids:
                match = g.unique(("caller", owner) if view == "calls" else "file")
                g.node(
                    owner, "scope", "SYNTAX" if view == "calls" else "FILE", owner, {}, match=match
                )
            g.node(
                f"n{i}",
                view,
                kind,
                r.get("name") or r.get("text"),
                r,
                match=g.ids[artifact, f"{view}/{i}"],
            )
            g.edge(
                owner, f"n{i}", f"L{r['line']}", "CONTAINS_CALL" if view == "calls" else "IMPORTS", r
            )


def knowledge(g):
    job = g.job
    if job.knowledge:
        kg = read(job.knowledge)
        if identity(kg, kg["sha256"]) != job.key:
            raise ValueError("Incompatible knowledge export")
        artifact = job.knowledge.name
    elif job.tree:
        if str(ROOT / "TreeSitter") not in sys.path:
            sys.path.insert(0, str(ROOT / "TreeSitter"))
        from knowledge import build

        kg = build(job.key, job.joern, job.tree)
        artifact = "knowledge.py/build"
    else:
        return
    g.begin("KNOWLEDGE_GRAPH", artifact, "Knowledge")
    for p in kg["nodes"]:
        raw = p["kind"]
        name = p.get("name", p["label"])
        line = p.get("line")
        kind = {
            "File": "FILE",
            "Method": "FUNCTION",
            "CallSite": "CALL_SITE",
            "Import": "IMPORT",
        }.get(raw, "UNKNOWN")
        match = None
        if raw == "File":
            match = g.unique("file")
        elif raw == "Method":
            name = name.split(" ")[0]
            kind = KINDS.get(p.get("declaration"), kind)
            match = g.unique(("caller", p["label"]))
            full = p.get("joern_full_name")
            if full:
                other = g.unique(("full", full))
                if match and (
                    (other and match != other)
                    or g.nodes[match].properties.get("FULL_NAME") not in (None, full)
                ):
                    g.warnings.add(f"Conflicting knowledge method {full}")
                    match = None
                elif other and not match and g.nodes[other].start_line == line:
                    match = other
        elif raw in ("CallSite", "Import"):
            match = g.unique(
                (
                    "calls" if raw == "CallSite" else "imports",
                    name,
                    line,
                    p.get("caller"),
                    p.get("receiver"),
                )
            )
        g.node(p["id"], raw, kind, name, p, match=match, line=line, full=p.get("joern_full_name"))
    for r in kg["edges"]:
        g.edge(
            r["source"], r["target"], r["relation"], r["relation"], r, r["relation"] == "REFERENCES"
        )
    return {k: v for k, v in kg.items() if k not in ("nodes", "edges")}
