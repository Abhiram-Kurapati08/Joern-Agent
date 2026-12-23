"""Read-only inventory of Joern exports. Viewer choices never enter the adapters."""

import html
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from ContextEngineering.normalization.joern import cpg

METHOD_VIEWS = ("ast", "cfg", "ddg", "cdg", "pdg")
VIEWS = METHOD_VIEWS + ("cpg", "call_graph", "dependency_graph")
FILTERS = {
    "SOURCE_METHOD": "Source methods",
    "CONSTRUCTOR": "Constructors",
    "LAMBDA": "Lambda expressions",
    "EXTERNAL_METHOD": "External methods",
    "INTERNAL_OPERATOR": "Internal operators",
    "SYNTHETIC_METHOD": "Synthetic methods",
    "UNKNOWN": "Unknown methods",
    "EMPTY": "Empty graphs",
    "PLACEHOLDER_ONLY": "Placeholder graphs",
    "ALL": "Show all",
}
CONTENT = ("NON_EMPTY", "EMPTY", "PLACEHOLDER_ONLY", "UNLABELED", "MISSING", "PARSE_ERROR")
STUB = {"METHOD", "METHOD_PARAMETER_IN", "METHOD_PARAMETER_OUT", "METHOD_RETURN", "BLOCK"}


STUB_EDGES = {
    "ast": {("METHOD", "BLOCK"), ("METHOD", "METHOD_PARAMETER_IN"), ("METHOD", "METHOD_RETURN")},
    "cfg": {("METHOD", "METHOD_RETURN")},
    "ddg": {("METHOD", "METHOD_PARAMETER_IN"), ("METHOD_PARAMETER_IN", "METHOD_RETURN")},
}
STUB_EDGES["pdg"] = STUB_EDGES["ddg"]


def method_info(p, source, filename):
    name = p.get("NAME") or ""
    external = {"true": True, "false": False}.get(str(p.get("IS_EXTERNAL")).lower())
    try:
        start = int(p.get("LINE_NUMBER") or 0)
        end = int(p.get("LINE_NUMBER_END") or start)
    except (TypeError, ValueError):
        start = end = 0
    location = (
        1 <= start <= end <= len(source) and Path(p.get("FILENAME") or filename).name == filename
    )
    snippet = "\n".join(source[start - 1 : end]) if location else ""
    synthetic = None
    implemented = None
    available = None
    origin = "UNKNOWN"
    if name.startswith(("<operator>.", "<operators>.")) or p.get("FULL_NAME", "").startswith(
        "<operator>."
    ):
        category, origin, implemented, available = "INTERNAL_OPERATOR", "INTERNAL", False, False
    elif external:
        category, origin, implemented, available = "EXTERNAL_METHOD", "EXTERNAL", False, False
    elif name == "<init>":
        category = "CONSTRUCTOR"
        synthetic = True if p.get("CODE") == "<empty>" and not p.get("LINE_NUMBER_END") else None
        if synthetic:
            origin, implemented, available = "SYNTHETIC", False, False
        elif location:
            origin, available = "SOURCE", True
            implemented = "{" in snippet if p.get("LINE_NUMBER_END") else None
    elif name.startswith("<lambda>") or p.get("CODE") == "<lambda>":
        category = "LAMBDA"
        if "->" in snippet or "::" in snippet:
            origin, available, implemented = "SOURCE", True, True
    elif name.startswith("<") or str(p.get("IS_SYNTHETIC")).lower() == "true":
        category, origin, synthetic = "SYNTHETIC_METHOD", "SYNTHETIC", True
    elif name and re.search(r"(?<![\w$])" + re.escape(name) + r"\s*\(", snippet):
        category, origin, available, synthetic = "SOURCE_METHOD", "SOURCE", True, False
        if p.get("LINE_NUMBER_END") or "{" in snippet:
            implemented = "{" in snippet
    else:
        category = "UNKNOWN"
    return dict(
        method_category=category,
        entity_origin=origin,
        is_external=external,
        is_synthetic=synthetic,
        source_available=available,
        has_implementation=implemented,
    )


def inspect_dot(path, nodes):
    row = dict(
        title=path.stem,
        content="MISSING",
        method_id=None,
        method_category=None,
        svg=path.with_suffix(".svg").is_file(),
    )
    if not path.is_file():
        return row
    try:
        text = path.read_text("utf8").strip()
        head = re.match(r'(?:strict\s+)?digraph\s*(?:"((?:\\.|[^"\\])*)"|[\w.]+)?\s*\{', text)
        if not head or not text.endswith("}"):
            raise ValueError("Invalid or incomplete DOT document")
        row["title"] = html.unescape(head.group(1) or path.stem)
        body = text[head.end() : -1].strip()
        if path.parent.name not in METHOD_VIEWS:
            row["content"] = "NON_EMPTY" if body and body != "rankdir=LR;" else "EMPTY"
            return row
        ids = set()
        edges = []
        labels = []
        declaration = None
        for line in re.split(r'\n(?=\s*(?:"\d+"|node\s*\[))', body):
            line = line.strip()
            if not line or re.fullmatch(r"(?:node|graph|edge)\s*\[.*\];?", line):
                continue
            edge = re.fullmatch(r'"(\d+)"\s*->\s*"(\d+)"\s*(?:\[.*\])?;?', line, re.S)
            if edge:
                edges.append(edge.groups())
                ids.update(edge.groups())
                continue
            item = re.fullmatch(r'"(\d+)"\s*\[\s*label\s*=\s*<(.*)>\s*\];?', line)
            if not item:
                # Preserve valid but unfamiliar DOT for review instead of inferring emptiness.
                if re.fullmatch(r'(?:"[^"]+"|\w+)\s*(?:\[.*\])?;?', line, re.S):
                    ids.add(line.split("[")[0].strip())
                    labels.append(line if 'label="' in line and 'label=""' not in line else "")
                    continue
                raise ValueError("Unsupported or malformed Joern statement: " + line[:90])
            i, label = item.groups()
            ids.add(i)
            labels.append(label.strip())
            method = re.match(r"METHOD, (\d+)<BR/>(.*)", label)
            if method:
                declaration = i
                row["line"] = int(method[1])
                row["declaration_name"] = html.unescape(method[2])
        candidates = [i for i in ids if nodes.get(i, {}).get("labelV") == "METHOD"]
        mid = declaration or (candidates[0] if len(candidates) == 1 else None)
        p = nodes.get(mid, {})
        if (
            mid
            and p
            and (
                p.get("NAME") != row["title"]
                or row.get("line")
                and str(row["line"]) != p.get("LINE_NUMBER")
            )
        ):
            mid = None
            p = {}
        row.update(method_id=mid, nodes=len(ids), edges=len(edges))
        if not ids:
            row["content"] = "EMPTY"
        elif any(labels):
            row["content"] = "NON_EMPTY"
        elif (
            mid
            and len(candidates) == 1
            and p.get("IS_EXTERNAL") == "true"
            and all(
                (nodes.get(a, {}).get("labelV"), nodes.get(b, {}).get("labelV"))
                in STUB_EDGES.get(path.parent.name, set())
                for a, b in edges
            )
            and all(
                nodes.get(i, {}).get("labelV") in STUB and not nodes[i].get("LINE_NUMBER")
                for i in ids
            )
        ):
            row["content"] = "PLACEHOLDER_ONLY"
        else:
            row["content"] = "UNLABELED"
    except (ValueError, OSError) as exc:
        row.update(content="PARSE_ERROR", error=str(exc))
    return row


def inventory(job, nodes=None):
    issues = []
    if nodes is None:
        xml = next(
            (
                p
                for p in sorted((job / "graphml").rglob("*"))
                if p.suffix.lower() in (".xml", ".graphml")
            ),
            None,
        )
        try:
            nodes = cpg(SimpleNamespace(xml=xml, joern=job))[1]
        except (ET.ParseError, ValueError, OSError, KeyError) as exc:
            nodes = {}
            issues.append(str(exc))
    path = next((job / "input").glob("*.java"), None)
    source = path.read_text("utf8", errors="replace").splitlines() if path else []
    filename = path.name if path else ""
    methods = {
        i: method_info(p, source, filename) for i, p in nodes.items() if p.get("labelV") == "METHOD"
    }
    rows = {}
    siblings = defaultdict(set)
    for view in VIEWS:
        for f in sorted((job / "graphs" / view).glob("*.dot")):
            entry = rows[f] = inspect_dot(f, nodes)
            if view not in METHOD_VIEWS:
                continue
            # Empty CDGs have no IDs. Corroborate the export ordinal with the
            # decoded method title and a sibling carrying a native declaration.
            mid = entry["method_id"]
            if mid:
                siblings[f.stem.split("-")[0], entry["title"]].add(mid)
                if mid not in methods and entry.get("declaration_name") == entry["title"]:
                    methods[mid] = method_info(
                        dict(NAME=entry["title"], LINE_NUMBER=entry["line"]), source, filename
                    )
    for f, e in rows.items():
        if f.parent.name in METHOD_VIEWS:
            matches = siblings[f.stem.split("-")[0], e["title"]]
            if not e["method_id"] and len(matches) == 1:
                e["method_id"] = next(iter(matches))
            e["method_category"] = methods.get(e["method_id"], {}).get("method_category", "UNKNOWN")
    manifest = job / "manifest.json"
    if manifest.exists():
        meta = json.loads(manifest.read_bytes())
        for f, e in rows.items():
            prior = meta.get("previews", {}).get(f.relative_to(job / "graphs").as_posix(), {})
            if "render_status" in prior:
                e["render_status"] = prior["render_status"]
            elif not e["svg"] and any(w.startswith(f.name + ":") for w in meta.get("warnings", [])):
                e["render_status"] = "failed"
    return rows, methods, issues


def visible(entry, enabled=("SOURCE_METHOD",)):
    if entry["method_category"] is None or "ALL" in enabled:
        return True
    status = entry["content"]
    if status in ("EMPTY", "PLACEHOLDER_ONLY"):
        return status in enabled or (
            status == "PLACEHOLDER_ONLY" and entry["method_category"] in enabled
        )
    return status in ("NON_EMPTY", "UNLABELED") and entry["method_category"] in enabled


def skip_reason(entry):
    if entry["content"] in ("EMPTY", "PLACEHOLDER_ONLY", "PARSE_ERROR", "MISSING"):
        return entry["content"]
    if not visible(entry):
        return "DEFERRED"
    return None


def summary(rows, methods, issues):
    def counts(items):
        types = Counter(e["content"] for e in items)
        categories = Counter(e["method_category"] for e in items if e["method_category"])
        return dict(
            exports=len(items),
            default_visible=sum(map(visible, items)),
            content={k: types[k] for k in CONTENT},
            method_categories=dict(categories),
            meaningful=types["NON_EMPTY"] + types["UNLABELED"],
            svg_present=sum(e["svg"] for e in items),
            svg_rendered=sum(
                e.get("render_status") == "rendered" or ("render_status" not in e and e["svg"])
                for e in items
            ),
            svg_skipped=sum(e.get("render_status") == "skipped" for e in items),
            svg_failed=sum(e.get("render_status") == "failed" for e in items),
            would_skip=sum(bool(skip_reason(e)) for e in items),
        )

    result = counts(list(rows.values()))
    result["method_categories"] = dict(Counter(m["method_category"] for m in methods.values()))
    result["by_graph"] = {}
    for view in VIEWS:
        group = counts([e for p, e in rows.items() if p.parent.name == view])
        group["status"] = "EXPORTED" if group["exports"] else "MISSING"
        if not group["exports"]:
            group["content"]["MISSING"] = 1
        result["by_graph"][view.upper()] = group
    result["issues"] = issues
    return result


def explanation(entry):
    content = entry["content"]
    if content == "EMPTY":
        return "No graph nodes or relationships were exported for this method."
    if content == "PARSE_ERROR":
        return "Graph parsing failed. " + entry.get("error", "")
    if content == "PLACEHOLDER_ONLY":
        return "Only external stub nodes were exported. No implementation is available in this file."
    if content == "MISSING":
        return "Graph export missing."
    return ""


def quality_html(q):
    def table(headings, rows):
        return (
            '<table width="100%" cellspacing="0" cellpadding="6"><tr bgcolor="#153645">'
            + "".join(f"<th>{html.escape(k)}</th>" for k in headings)
            + "</tr>"
            + "".join(
                '<tr bgcolor="'
                + ("#102f3f" if i % 2 else "#0c2634")
                + '">'
                + "".join(f'<td align="center">{html.escape(str(v))}</td>' for v in row)
                + "</tr>"
                for i, row in enumerate(rows)
            )
            + "</table>"
        )

    groups = q["by_graph"]
    text = (
        f"<h2>Graph quality summary</h2><p>{q['exports']} Joern DOT exports &nbsp; / &nbsp; "
        f"{q['default_visible']} visible by default &nbsp; / &nbsp; "
        f"{q['svg_present']} saved previews &nbsp; / &nbsp; {q['svg_skipped']} recorded skips</p>"
        f"<p>With default filters, a new run would skip or defer {q['would_skip']} previews. Existing SVGs are retained.</p>"
    )
    text += table(
        [
            "View",
            "Total",
            "Default",
            "Labeled",
            "Empty",
            "Stub",
            "Unlabeled",
            "Errors",
            "SVG",
            "Skipped",
        ],
        [
            (
                name,
                v["exports"],
                v["default_visible"],
                *[
                    v["content"][k]
                    for k in ("NON_EMPTY", "EMPTY", "PLACEHOLDER_ONLY", "UNLABELED", "PARSE_ERROR")
                ],
                v["svg_present"],
                v["svg_skipped"],
            )
            for name, v in groups.items()
        ],
    )
    text += "<p>Stub previews contain only external scaffolding. Empty graphs have no exported nodes or edges. Zero exports means no DOT file was found.</p>"
    categories = list(FILTERS)[:7]
    text += "<h3>Method categories</h3>" + table(
        ["View", "Source", "Constructor", "Lambda", "External", "Operator", "Synthetic", "Unknown"],
        [
            (name, *[group["method_categories"].get(k, 0) for k in categories])
            for name, group in [("Unique", q), *list(groups.items())[:5]]
        ],
    )
    if "normalized" in q:
        text += "<h3>Normalized records</h3>" + table(
            ["View", "Implemented", "External", "Operators", "Consolidated", "Unresolved"],
            [
                (
                    name,
                    *[
                        group["normalized"][k]
                        for k in (
                            "source_functions",
                            "external_references",
                            "internal_operators",
                            "consolidated",
                            "unresolved",
                        )
                    ],
                )
                for name, group in [("All inputs", q), *groups.items()]
            ],
        )
        n = q["normalized"]
        text += f"<p>Validation across all inputs: {n['errors']} errors, {n['warnings']} warnings. Counts by view can overlap.</p>"
    return text
