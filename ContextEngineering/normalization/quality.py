"""Apply origin metadata after all parser identities have been reconciled."""

from collections import Counter
from pathlib import Path

from graph_quality import method_info, summary


def annotate(g):
    rows, methods, issues = getattr(g, "quality", ({}, {}, []))
    source = g.data.decode("utf8").splitlines()
    declarations = []
    for node in g.nodes.values():
        if node.node_type not in ("FUNCTION", "CONSTRUCTOR"):
            continue
        props = node.properties.copy()
        if (
            "method_category" not in props
            or props.get("has_implementation") is None
            and any(
                r.parser == "Tree-sitter" and "header_end" in r.properties
                for r in node.original_references
            )
        ):
            evidence = next(
                (
                    r.properties
                    for r in node.original_references
                    if r.parser == "Tree-sitter" and "header_end" in r.properties
                ),
                None,
            )
            info = method_info(
                dict(
                    NAME="<init>" if node.node_type == "CONSTRUCTOR" else node.name,
                    LINE_NUMBER=node.start_line,
                    LINE_NUMBER_END=node.end_line,
                ),
                source,
                Path(g.path).name,
            )
            if evidence:
                info.update(
                    entity_origin="SOURCE",
                    source_available=True,
                    is_external=False,
                    is_synthetic=False,
                    has_implementation=evidence["header_end"] is not None,
                )
            props.update(info)
        node.properties = props
        category = props["method_category"]
        if category in ("LAMBDA", "EXTERNAL_METHOD", "SYNTHETIC_METHOD"):
            node.node_type = category
        if category == "INTERNAL_OPERATOR":
            node.node_type = "OPERATOR"
        if category == "SOURCE_METHOD" and props["has_implementation"]:
            declarations.append(node)
    for node in g.nodes.values():
        if node.node_type == "LAMBDA" and node.start_line:
            owners = [
                n
                for n in declarations
                if n.start_line
                and n.end_line
                and n.start_line <= node.start_line
                and (node.end_line or node.start_line) <= n.end_line
            ]
            if len(owners) == 1:
                node.properties.update(
                    enclosing_method_id=owners[0].node_id,
                    enclosing_evidence="unique containing declaration span",
                )
    report = summary(rows, methods, issues)
    report["entries"] = {p.relative_to(g.job.joern / "graphs").as_posix(): e for p, e in rows.items()}
    return report


def metrics(nodes, edges, view=None):
    categories = Counter()
    duplicates = 0
    for n in nodes:
        count = sum(view is None or r.graph_type == view for r in n.original_references)
        if count:
            duplicates += count - 1
            cat = n.properties.get("method_category")
            if cat == "SOURCE_METHOD" and not n.properties.get("has_implementation"):
                continue
            categories[cat] += 1
    return dict(
        source_functions=categories["SOURCE_METHOD"],
        external_references=categories["EXTERNAL_METHOD"],
        internal_operators=categories["INTERNAL_OPERATOR"],
        constructors=categories["CONSTRUCTOR"],
        lambdas=categories["LAMBDA"],
        synthetic_methods=categories["SYNTHETIC_METHOD"],
        consolidated=duplicates,
        unresolved=sum(
            e.resolution_status == "unresolved"
            and (view is None or any(r.graph_type == view for r in e.original_references))
            for e in edges
        ),
    )
