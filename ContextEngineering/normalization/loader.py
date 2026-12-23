import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEWS = "AST CFG DDG CDG PDG CPG CALL_GRAPH DEPENDENCY_GRAPH TREE_SITTER KNOWLEDGE_GRAPH".split()


def read(path):
    return json.loads(path.read_bytes())


def identity(meta, digest):
    url = (
        re.sub(r"^(?:https?://|ssh://)?(?:git@)?github\.com[:/]", "", meta["url"].strip().lower())
        .rstrip("/")
        .removesuffix(".git")
    )
    commit = meta["commit"].lower()
    source = meta["source"].replace("\\", "/")
    if (
        not re.fullmatch(r"[\w.-]+/[\w.-]+", url)
        or set(url.split("/")) & {".", ".."}
        or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit)
        or not source.endswith(".java")
        or Path(source).anchor
        or ".." in source.split("/")
    ):
        raise ValueError("Invalid repository, commit or source path")
    if meta.get("sha256", digest) != digest:
        raise ValueError("Source SHA-256 mismatch")
    return "https://github.com/" + url, commit, source, digest


def inspect(job):
    meta = read(job / "manifest.json")
    data = (job / "input" / Path(meta["source"]).name).read_bytes()
    key = identity(meta, hashlib.sha256(data).hexdigest())
    checkout = job / "repo" / key[2]
    if checkout.is_file() and checkout.read_bytes() != data:
        raise ValueError("Input differs from repository checkout")
    return key


def verify_checkout(folder, key, data):
    repo = folder / "repo"
    if not (repo / ".git").exists():
        return False

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args],
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    url = git("config", "--get", "remote.origin.url").decode().strip()
    if identity(dict(url=url, commit=key[1], source=key[2]), key[3]) != key:
        raise ValueError("Git origin differs from manifest")
    original = git("cat-file", "blob", key[1] + ":" + key[2])
    if original.replace(b"\r\n", b"\n") != data.replace(b"\r\n", b"\n"):
        raise ValueError("Java source does not match committed blob")
    return True


@dataclass(frozen=True)
class Analysis:
    key: tuple
    joern: Path | None
    tree: Path | None
    knowledge: Path | None

    @property
    def xml(self):
        if self.joern:
            return next(
                (
                    p
                    for p in sorted((self.joern / "graphml").rglob("*"))
                    if p.suffix.lower() in (".xml", ".graphml")
                ),
                None,
            )

    @property
    def views(self):
        result = []
        if self.joern:
            for kind in VIEWS[:8]:
                folder = self.joern / "graphs" / kind.lower()
                if (
                    any(folder.glob("*.dot"))
                    or (folder / "edges.json").exists()
                    or (kind == "CPG" and self.xml)
                ):
                    result.append(kind)
        if self.tree:
            result.append("TREE_SITTER")
        if self.knowledge or self.tree:
            result.append("KNOWLEDGE_GRAPH")
        return result

    @property
    def label(self):
        return " + ".join(p.name for p in (self.joern, self.tree) if p)


def discover(root=ROOT):
    groups, exports, issues = {}, {}, []
    for index, base in enumerate([root, root / "TreeSitter"]):
        for path in sorted((base / "outputs").glob("*/manifest.json")):
            try:
                key = inspect(path.parent)
                if index and (
                    not (path.parent / "syntax.json").exists() or not read(path).get("sha256")
                ):
                    raise ValueError("Missing syntax.json or SHA-256")
                groups.setdefault(key, ([], []))[index].append(path.parent)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                issues.append(f"{path}: {exc}")
    for path in [root / "knowledge.json", *sorted((root / "knowledge_exports").glob("*.json"))]:
        if path.exists():
            try:
                meta = read(path)
                exports[identity(meta, meta["sha256"])] = path
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                issues.append(f"{path}: {exc}")
    jobs = [
        Analysis(key, j, t, exports.get(key))
        for key, (js, ts) in groups.items()
        for j in js or [None]
        for t in ts or [None]
    ]
    return jobs, issues
