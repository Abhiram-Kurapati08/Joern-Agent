"""Runs inside the existing Tree-sitter environment. Verify saved projections against source."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "TreeSitter"))
from parsers.treesitter_engine import parse, references, syntax_dot


def extract(job, filename):
    info, scopes = parse((job / "input" / filename).read_bytes())
    if info != json.loads((job / "syntax.json").read_bytes()):
        raise ValueError("syntax.json does not match the saved Java source")
    projections = {}
    for view in ("named", "cst"):
        for path in sorted((job / "graphs" / view).glob("*.dot")):
            title, root = scopes[int(path.stem)]
            named = view == "named"
            if path.read_text("utf8").strip() != syntax_dot(root, title, named).strip():
                raise ValueError(f"Inconsistent syntax projection {path}")
            rows = []
            stack = [(root, None, 0)]
            while stack:
                n, parent, order = stack.pop()
                if named and (not n.is_named or n.type in ("line_comment", "block_comment")):
                    continue
                name = n.child_by_field_name("name")
                body = n.child_by_field_name("body")
                i = len(rows) + 1
                rows.append(
                    dict(
                        id=f"n{i}",
                        parent=parent,
                        order=order,
                        kind=n.type,
                        condition=bool(n.parent and n.parent.child_by_field_name("condition") == n),
                        field=bool(n.parent and n.parent.type == "field_declaration"),
                        named=n.is_named,
                        start=n.start_byte,
                        end=n.end_byte,
                        line=n.start_point.row + 1,
                        end_line=n.end_point.row + 1,
                        column=n.start_point.column + 1,
                        end_column=n.end_point.column + 1,
                        name=name.text.decode() if name else None,
                        name_column=name.start_point.column + 1 if name else None,
                        name_line=name.start_point.row + 1 if name else None,
                        header_end=body.start_byte if body else None,
                    )
                )
                stack.extend((c, f"n{i}", j) for j, c in reversed(list(enumerate(n.children))))
            projections[f"{view}/{path.name}"] = rows
    for view in ("calls", "imports"):
        path = job / "graphs" / view / "file.dot"
        if (
            path.exists()
            and path.read_text("utf8").strip() != references(info, filename, view).strip()
        ):
            raise ValueError(f"Inconsistent references {path}")
    return projections


if __name__ == "__main__":
    print(json.dumps(extract(Path(sys.argv[1]), sys.argv[2])))
