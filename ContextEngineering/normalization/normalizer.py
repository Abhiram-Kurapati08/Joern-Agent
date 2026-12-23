import json
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import joern, syntax
from .graph import Builder, uid
from .loader import ROOT, VIEWS, inspect, read, verify_checkout
from .quality import annotate, metrics
from .schemas import Graph

OUTPUT = ROOT / "ContextEngineering/outputs"


def graphml(graph, path):
    root = ET.Element("graphml", xmlns="http://graphml.graphdrawing.org/xmlns")
    for kind in ("node", "edge"):
        ET.SubElement(
            root, "key", {"id": kind, "for": kind, "attr.name": "record", "attr.type": "string"}
        )
    body = ET.SubElement(root, "graph", edgedefault="directed")
    for kind in ("node", "edge"):
        for record in graph[kind + "s"]:
            attrs = {"id": record[kind + "_id"]}
            if kind == "edge":
                attrs.update(source=record["source"], target=record["target"])
            element = ET.SubElement(body, kind, attrs)
            ET.SubElement(element, "data", key=kind).text = json.dumps(record)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def normalize(job, progress=lambda _: None, output=OUTPUT):
    progress("Checking source and manifests")
    source = job.joern or job.tree
    url, commit, path, digest = job.key
    for folder in (job.joern, job.tree):
        if folder and inspect(folder) != job.key:
            raise ValueError(f"Incompatible or changed input {folder.name}")
    data = (source / "input" / Path(path).name).read_bytes()
    repo = read(source / "manifest.json")["url"].rstrip("/").removesuffix(".git").split("/")[-1]
    g = Builder(job, data, repo)
    if job.tree and read(job.tree / "manifest.json").get("sha256") != digest:
        raise ValueError("Tree-sitter source hash missing or changed")
    verified = [p.name for p in (job.joern, job.tree) if p and verify_checkout(p, job.key, data)]
    if not verified:
        g.warnings.add("No Git checkout. Commit from manifest only, local SHA-256 checked.")
    views = job.views
    for view in set(VIEWS) - set(views):
        g.warnings.add(f"Missing {view}")
    if job.joern:
        progress("Loading Joern and dependency graphs")
        joern.load(g)
    if job.tree:
        progress("Verifying Tree-sitter spans and resolving declarations")
        syntax.syntax(g)
    progress("Mapping knowledge references")
    kg = syntax.knowledge(g)
    progress("Validating graph integrity")
    quality = annotate(g)
    quality["normalized"] = metrics(g.nodes.values(), g.edges.values())
    quality["other_inputs"] = {
        v: metrics(g.nodes.values(), g.edges.values(), v)
        for v in ("TREE_SITTER", "KNOWLEDGE_GRAPH")
        if v in views
    }
    for view, group in quality["by_graph"].items():
        group["normalized"] = metrics(g.nodes.values(), g.edges.values(), view)
    errors = g.validate()
    quality["normalized"].update(errors=len(errors), warnings=len(g.warnings))
    if not g.nodes:
        raise ValueError("No machine-readable nodes available")
    counts = Counter(n.node_type for n in g.nodes.values())
    unresolved = sum(e.resolution_status == "unresolved" for e in g.edges.values())
    stats = dict(
        native_nodes=len(g.ids),
        native_edges=sum(g.parallel.values()),
        normalized_nodes=len(g.nodes),
        normalized_edges=len(g.edges),
        consolidated=len(g.ids) - len(g.nodes),
        functions=quality["normalized"]["source_functions"],
        external_references=quality["normalized"]["external_references"],
        classes=counts["CLASS"],
        variables=counts["VARIABLE"],
        conditions=counts["CONDITION"],
        call_sites=counts["CALL_SITE"],
        resolved=len(g.edges) - unresolved,
        unresolved=unresolved,
        errors=len(errors),
        warnings=len(g.warnings),
    )
    meta = dict(
        **g.scope,
        source_file=path,
        sha256=digest,
        analysis_scope="isolated file",
        verified_checkouts=verified,
        input_graphs=views,
        analysis_ids=dict(
            joern=job.joern.name if job.joern else None,
            tree_sitter=job.tree.name if job.tree else None,
        ),
        knowledge=kg,
        schema_version="1.0",
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
    graph = Graph(
        metadata=meta, nodes=list(g.nodes.values()), edges=list(g.edges.values()), statistics=stats
    )
    folder = output / url.split("/")[-1] / commit / uid(job.key, meta["analysis_ids"])[:16]
    folder.parent.mkdir(parents=True, exist_ok=True)
    mapping = [
        dict(
            parser=r.parser,
            graph_type=r.graph_type,
            artifact=r.artifact,
            original_node_id=r.original_node_id,
            node_id=node.node_id,
        )
        for node in graph.nodes
        for r in node.original_references
    ]
    validation = dict(errors=errors, warnings=sorted(g.warnings), statistics=stats)
    files = {
        "normalized_graph": graph.model_dump(),
        "node_id_mapping": mapping,
        "normalization_report": dict(
            graph_quality=quality,
            statistics=stats,
            node_types=dict(counts),
            edge_types=dict(Counter(e.edge_type for e in g.edges.values())),
        ),
        "validation_report": validation,
        "manifest": meta,
    }
    progress("Saving normalized JSON")
    return save_result(folder, files), files


def save_result(folder, files):
    """Publish a complete snapshot without overwriting any existing result."""
    # On Windows TemporaryDirectory uses mode 0700. Its private ACL travels
    # with moved files. Use normal output-directory inheritance instead.
    staging = folder.with_name(".pending-" + uuid4().hex)
    staging.mkdir()
    try:
        for name, value in files.items():
            (staging / (name + ".json")).write_text(
                json.dumps(value, ensure_ascii=False), encoding="utf8"
            )
        # Preserve old runs, even if another account owns or has locked them.
        # Concurrent writers may pick the same suffix, so retry on collision.
        revision = 1
        while True:
            candidate = folder if revision == 1 else folder.with_name(f"{folder.name}-run{revision}")
            if not candidate.exists():
                try:
                    staging.rename(candidate)
                    return candidate
                except OSError:
                    if not candidate.exists():
                        raise
            revision += 1
    finally:
        if staging.exists():
            for name in files:
                (staging / (name + ".json")).unlink(missing_ok=True)
            staging.rmdir()
