import hashlib
import json
from collections import Counter, defaultdict

from .schemas import EDGE_TYPES, NODE_TYPES, Edge, Evidence, Node, Reference


def uid(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Builder:
    def __init__(self, job, data, repository):
        self.job, self.data = job, data
        url, commit, self.path, digest = job.key
        self.scope = dict(repository=repository, repository_url=url, repository_version=commit)
        self.nodes, self.edges, self.ids = {}, {}, {}
        self.parallel = Counter()
        self.index = defaultdict(set)
        self.warnings = set()
        self.lines = data.count(b"\n") + 1

    def begin(self, graph, artifact, parser="Joern"):
        self.graph, self.artifact, self.parser = graph, artifact, parser
        self.row = 0

    def unique(self, key):
        matches = self.index.get(key, ())
        if len(matches) == 1:
            return next(iter(matches))
        if matches:
            self.warnings.add(f"Ambiguous match {key}")
        return None

    def node(
        self,
        native,
        raw,
        kind,
        name,
        props,
        *,
        match=None,
        key=None,
        line=None,
        end=None,
        column=None,
        last=None,
        full=None,
        signature=None,
        local=True,
    ):
        native = str(native)
        locator = self.artifact, native
        if locator in self.ids:
            raise ValueError(f"Duplicate native identifier {locator}")
        nid = match or uid(self.job.key, kind, key or locator)
        self.ids[locator] = nid
        ref = Reference(
            parser=self.parser,
            graph_type=self.graph,
            artifact=self.artifact,
            original_node_id=native,
            original_type=raw,
            properties=props,
        )
        if kind not in NODE_TYPES or kind == "UNKNOWN":
            self.warnings.add(f"Unknown node type {raw}")
            kind = "UNKNOWN"
        if nid not in self.nodes:
            self.nodes[nid] = Node(
                node_id=nid,
                node_type=kind,
                name=name,
                properties=props,
                qualified_name=full,
                signature=signature,
                **self.scope,
                source_file=self.path if local else None,
                start_line=line,
                end_line=end,
                start_column=column,
                end_column=last,
                source_graphs=[self.graph],
                original_references=[ref],
            )
        else:
            node = self.nodes[nid]
            node.original_references.append(ref)
            if self.graph not in node.source_graphs:
                node.source_graphs.append(self.graph)
            if end and (not node.end_line or self.parser == "Tree-sitter"):
                node.start_line, node.end_line = line, end
                node.start_column, node.end_column = column, last
            if signature:
                node.signature = signature
        return nid

    def edge(self, a, b, raw, kind, props=None, unresolved=False, **facts):
        a, b = str(a), str(b)
        src, dst = (self.ids[self.artifact, x] for x in (a, b))
        self.row += 1
        ref = Evidence(
            graph_type=self.graph,
            artifact=self.artifact,
            index=self.row,
            source=a,
            target=b,
            original_edge_type=raw,
            properties=props or {},
        )
        if kind not in EDGE_TYPES or kind == "UNKNOWN":
            self.warnings.add(f"Unknown relationship {raw}")
            kind = "UNKNOWN"
        status = "unresolved" if unresolved else "resolved"
        branch = facts.pop("branch", None)
        base = uid(src, dst, kind, branch, facts, status, raw if kind == "UNKNOWN" else None)
        pair = self.artifact, base
        self.parallel[pair] += 1
        eid = uid(base, self.parallel[pair])
        if eid in self.edges:
            self.edges[eid].original_references.append(ref)
        else:
            self.edges[eid] = Edge(
                edge_id=eid,
                source=src,
                target=dst,
                edge_type=kind,
                source_graph=self.graph,
                original_edge_type=raw,
                properties=facts,
                branch_label=branch,
                resolution_status=status,
                original_references=[ref],
            )

    def validate(self):
        errors = []
        if hashlib.sha256(self.data).hexdigest() != self.job.key[3]:
            errors.append("Source hash changed during normalization")
        for n in self.nodes.values():
            if any(getattr(n, k) != v for k, v in self.scope.items()) or n.source_file not in (
                None,
                self.path,
            ):
                errors.append(f"Invalid scope {n.node_id}")
            if (n.start_line is not None and not 1 <= n.start_line <= self.lines) or (
                n.end_line is not None
                and not (n.start_line and n.start_line <= n.end_line <= self.lines)
            ):
                errors.append(f"Invalid range {n.node_id}")
            for r in n.original_references:
                if self.ids.get((r.artifact, r.original_node_id)) != n.node_id:
                    errors.append(f"Invalid provenance {n.node_id}")
        for e in self.edges.values():
            if e.source not in self.nodes or e.target not in self.nodes:
                errors.append(f"Dangling edge {e.edge_id}")
            for r in e.original_references:
                if [self.ids.get((r.artifact, x)) for x in (r.source, r.target)] != [
                    e.source,
                    e.target,
                ]:
                    errors.append(f"Incorrect direction {e.edge_id}")
                if "unverified" in r.original_edge_type and e.resolution_status == "resolved":
                    errors.append(f"Unverified target {e.edge_id}")
        for attr, records in [("node_id", self.nodes), ("edge_id", self.edges)]:
            if len({getattr(x, attr) for x in records.values()}) != len(records):
                errors.append(f"Duplicate {attr}")
        return errors
