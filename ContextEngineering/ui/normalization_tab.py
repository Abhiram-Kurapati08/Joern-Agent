import json
from html import escape
import subprocess
from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QHeaderView, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QProgressBar, QMenu, QTextBrowser, QSizePolicy,
    QFileDialog,
    QGraphicsItem,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ContextEngineering.normalization.loader import ROOT, VIEWS, discover
from ContextEngineering.normalization.normalizer import graphml, normalize
from desktop import Canvas, button


class Worker(QThread):
    progress = Signal(str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, job):
        super().__init__()
        self.job = job

    def run(self):
        try:
            self.completed.emit(normalize(self.job, self.progress.emit))
        except Exception as exc:
            self.failed.emit(str(exc))


def row(layout, *widgets):
    line = QHBoxLayout()
    layout.addLayout(line)
    for widget in widgets:
        line.addWidget(widget)
    return line


def combo(hint):
    box = QComboBox()
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(9)
    box.setToolTip(hint)
    box.setAccessibleName(hint)
    return box


def populate(box, values):
    box.blockSignals(True)
    box.clear()
    for label, value in values:
        box.addItem(label, value)
        box.setItemData(box.count() - 1, label, Qt.ItemDataRole.ToolTipRole)
    box.blockSignals(False)


def display_name(n):
    name = n["name"]
    props = n["properties"]
    if name in ("<empty>", "", None):
        return props.get("MODIFIER_TYPE") or n["node_type"].replace("_", " ").title()
    if name.startswith("<operator>"):
        return props.get("CODE") or name
    return name


def label(n):
    return f"{display_name(n)}   ·   {n['node_type']}   L{n['start_line'] or '—'}"


INPUTS = [
    ("AST", "Abstract syntax", "How expressions and statements fit together"),
    ("CFG", "Control flow", "Execution order, branches and loops"),
    ("DDG", "Data dependence", "Where values come from and where they are used"),
    ("CDG", "Control dependence", "Which decisions affect a statement"),
    ("PDG", "Program dependence", "How decisions and values interact"),
    ("CPG", "Code property graph", "Syntax, control flow and references in one graph"),
    ("CALL_GRAPH", "Call graph", "Methods and their possible targets"),
    ("DEPENDENCY_GRAPH", "Dependencies", "Imports, types and method references"),
    ("TREE_SITTER", "Tree-sitter", "Java declarations and source locations"),
    ("KNOWLEDGE_GRAPH", "Knowledge graph", "Connections between files, methods and call sites"),
]


def caption(text, style="guide"):
    widget = QLabel(text)
    widget.setObjectName(style)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


class NormalizationTab(QWidget):
    def __init__(self, root=ROOT):
        super().__init__()
        self.root = root
        self.files = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setup = QWidget()
        layout.addWidget(self.setup, 1)
        workspace = QHBoxLayout(self.setup)
        workspace.setContentsMargins(0, 0, 0, 0)
        rail = QWidget()
        rail.setObjectName("rail")
        rail.setFixedWidth(288)
        workspace.addWidget(rail)
        side = QVBoxLayout(rail)
        side.setContentsMargins(18, 22, 18, 20)
        side.setSpacing(9)
        side.addWidget(caption("Analysis setup", "brand"))
        side.addSpacing(10)
        self.sources = combo("Java source and repository")
        self.jobs = combo("Saved parser runs for this file")
        self.repo = caption("", "value")
        self.repo.setWordWrap(True)
        self.ids = caption("", "guide")
        self.ids.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for name, control, info in [("JAVA FILE", self.sources, self.repo), ("SAVED ANALYSIS", self.jobs, self.ids)]:
            side.addWidget(caption(name, "eyebrow"))
            side.addWidget(control)
            side.addWidget(info)
            side.addSpacing(12)
        self.reload = button("Refresh analyses", self.refresh)
        side.addWidget(self.reload)
        side.addStretch()
        help_text = caption("Each run saves a new copy. Your original graphs stay unchanged.")
        help_text.setWordWrap(True)
        side.addWidget(help_text)
        self.go = button("Normalize graphs", self.start)
        self.go.setObjectName("primary")
        side.addWidget(self.go)
        main = QVBoxLayout()
        main.setContentsMargins(20, 18, 26, 18)
        main.setSpacing(10)
        workspace.addLayout(main, 1)
        main.addWidget(caption("Graph normalization", "heading"))
        intro=caption("Combine saved graphs into one searchable graph and check that every connection has a source.")
        intro.setWordWrap(True)
        main.addWidget(intro)
        main.addSpacing(12)
        self.inputs = caption("", "eyebrow")
        self.inputs.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row(main, caption("Input graphs", "subtitle"), self.inputs)
        self.table = QTableWidget(len(INPUTS), 3)
        self.table.setHorizontalHeaderLabels(["Graph", "What it shows", "Status"])
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 243)
        self.table.setColumnWidth(2, 146)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(49)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setWordWrap(False)
        for i,(key,title,description) in enumerate(INPUTS):
            for col, value in enumerate([title + (f"  ·  {key}" if i < 6 else ""), description]):
                item=QTableWidgetItem(value)
                item.setToolTip(value)
                item.setForeground(QColor("#e6f4f9" if not col else "#b2cbd6"))
                self.table.setItem(i,col,item)
        main.addWidget(self.table, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0,0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        main.addWidget(self.progress)
        self.status = caption("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        main.addWidget(self.status)
        self.results = QWidget()
        layout.addWidget(self.results, 1)
        output = QVBoxLayout(self.results)
        output.setContentsMargins(18, 12, 18, 12)
        self.result_name = caption("", "subtitle")
        self.result_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.back = button("Analysis setup", self.review)
        self.actions = button("Export", lambda: None)
        actions = QMenu(self.actions)
        self.actions.setMenu(actions)
        row(output, self.back, self.result_name, self.actions).setStretch(1, 1)
        self.actions.setMinimumWidth(110)
        self.outcome = caption("")
        output.addWidget(self.outcome)
        self.pages = QTabWidget()
        output.addWidget(self.pages, 1)
        self.sources.currentIndexChanged.connect(self.choose_source)
        view = QWidget()
        self.pages.addTab(view, "Graph")
        body = QVBoxLayout(view)
        self.filters = [combo(x) for x in ("Function", "Node type", "Relationship", "Graph source")]
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find name…")
        self.search.setToolTip("Enter a name and press Enter. Choose All functions to search the whole file.")
        filter_bar = row(body, *self.filters, self.search)
        for index, weight in enumerate((4, 3, 3, 3, 3)):
            filter_bar.setStretch(index, weight)
        self.focus = combo("Center graph on entity")
        self.canvas = Canvas()
        self.count = caption("")
        self.limit = combo("Maximum number of visible nodes")
        populate(self.limit, [(f"Up to {n} nodes", n) for n in (6, 10, 14)])
        self.limit.currentIndexChanged.connect(self.draw)
        tools = row(
            body,
            self.focus,
            self.count,
            self.limit,
            button("−", lambda: self.canvas.zoom(0.8)),
            button("+", lambda: self.canvas.zoom(1.25)),
            button("Fit", self.canvas.fit),
        )
        tools.setStretch(0,1)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        self.details.anchorClicked.connect(self.toggle_details)
        self.raw_details = False
        split.addWidget(self.canvas)
        split.addWidget(self.details)
        split.setSizes([800, 310])
        body.addWidget(split)
        self.summary = QTextBrowser()
        self.pages.addTab(self.summary, "Summary")
        self.quality = QTextBrowser()
        self.pages.addTab(self.quality, "Graph quality")
        self.json_views = {}
        for key, title in [
            ("nodes", "Nodes"),
            ("edges", "Edges"),
            ("node_id_mapping", "ID mapping"),
            ("validation_report", "Validation"),
        ]:
            panel = QWidget()
            column = QVBoxLayout(panel)
            page = combo("JSON records")
            text = QPlainTextEdit(readOnly=True)
            column.addWidget(page)
            column.addWidget(text)
            self.pages.addTab(panel, title)
            self.json_views[key] = (page, text)
            page.currentIndexChanged.connect(lambda _, k=key: self.json_page(k))
        self.resume = button("View results", self.show_pages)
        side.addWidget(self.resume)
        for title, key in [
            ("Graph JSON", "normalized_graph"),
            ("ID Mapping", "node_id_mapping"),
            ("Validation Report", "validation_report"),
            ("GraphML", "graphml"),
        ]:
            actions.addAction(title, lambda checked=False, k=key: self.export(k))
        self.jobs.currentIndexChanged.connect(self.selection)
        self.focus.currentIndexChanged.connect(self.draw)
        for box in self.filters:
            box.currentIndexChanged.connect(self.filter)
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self.filter)
        self.search.textChanged.connect(lambda text: self.filter() if not text else None)
        self.canvas.scene().selectionChanged.connect(self.inspect)
        self.pages.currentChanged.connect(lambda _: self.canvas.fit())
        self.clear()

    def review(self):
        self.results.hide()
        self.setup.show()

    def show_pages(self):
        self.setup.hide()
        self.results.show()
        self.canvas.fit()

    def clear(self):
        self.review()
        self.resume.hide()
        self.files = None
        self.nodes = {}
        self.actions.setEnabled(False)
        self.pages.setEnabled(False)
        self.canvas.scene().clear()
        self.details.clear()
        self.summary.clear()
        self.quality.clear()
        self.search.clear()
        for box in self.filters + [self.focus]:
            populate(box, [])
        for page, text in self.json_views.values():
            populate(page, [])
            text.clear()
        self.count.clear()

    def refresh(self):
        if hasattr(self, "worker") and self.worker.isRunning():
            return
        old = self.sources.currentData()
        jobs, self.issues = discover(self.root)
        self.groups = defaultdict(list)
        for job in jobs:
            self.groups[job.key[0],job.key[2]].append(job)
        populate(self.sources, [(Path(path).name, (url,path))
                                for url,path in self.groups])
        for i, (url, path) in enumerate(self.groups):
            self.sources.setItemData(i, f"{url}\n{path}", Qt.ItemDataRole.ToolTipRole)
        if old in self.groups:
            self.sources.setCurrentIndex(list(self.groups).index(old))
        self.choose_source()

    def choose_source(self):
        old = self.jobs.currentData()
        runs = self.groups.get(self.sources.currentData(), [])
        populate(self.jobs, [(f"Run {i:02}   ·   {j.key[1][:9]}", j)
                             for i,j in enumerate(runs, 1)])
        for i, run in enumerate(runs):
            self.jobs.setItemData(i, run.label, Qt.ItemDataRole.ToolTipRole)
        if old in runs:
            self.jobs.setCurrentIndex(runs.index(old))
        self.selection()

    def selection(self):
        job = self.jobs.currentData()
        if job != getattr(self, "selected", None):
            self.clear()
        self.selected = job
        views = job.views if job else []
        self.go.setEnabled(bool(views))
        self.inputs.setText(f"{len(views)} OF {len(VIEWS)} AVAILABLE")
        self.repo.setText(job.key[0].split("github.com/")[-1] if job else "No saved files")
        self.repo.setToolTip(job.key[2] if job else "")
        self.jobs.setToolTip(job.key[1] + "   /   " + job.label if job else "")
        self.ids.setText((f"Commit       {job.key[1][:12]}\n"
                          f"Joern          {job.joern.name if job.joern else 'Unavailable'}\n"
                          f"Tree-sitter   {job.tree.name if job.tree else 'Unavailable'}") if job else "")
        self.ids.setToolTip(self.jobs.toolTip())
        for i,(key,_,_) in enumerate(INPUTS):
            exists=key in views
            derived=exists and key=="KNOWLEDGE_GRAPH" and not job.knowledge
            cell=QTableWidgetItem("  ●   " + ("From inputs" if derived else "Available" if exists else "Missing"))
            cell.setForeground(QColor("#71ebc1" if exists else "#ffc277"))
            cell.setToolTip("Built from the selected saved analysis" if derived else cell.text().strip())
            self.table.setItem(i,2,cell)
        if not job:
            message="Run a Java analysis in Joern or Tree-sitter, then refresh this list."
        elif not views:
            message="This run has no readable graph files. Choose another saved analysis."
        elif len(views)<len(VIEWS):
            message="You can continue with the available graphs. Missing inputs will appear in the report."
        else:
            message="Ready to normalize. The graph, ID mapping and validation report will be saved locally."
        if self.issues:
            message += f"   Skipped {len(self.issues)} invalid inputs. Hover for details."
        self.status.setText(message)
        self.status.setToolTip("\n".join(self.issues))

    def failure(self, message):
        self.status.setToolTip(message)
        self.status.setText("Normalization failed. " + message[:180] + ("…  Hover for details." if len(message)>180 else ""))

    def start(self):
        self.clear()
        for widget in (self.sources, self.jobs, self.go, self.reload):
            widget.setEnabled(False)
        self.progress.show()
        self.go.setText("Normalizing…")
        self.worker = Worker(self.selected)
        self.worker.progress.connect(self.status.setText)
        self.worker.failed.connect(self.failure)
        self.worker.completed.connect(self.show_result)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def finished(self):
        self.progress.hide()
        self.go.setText("Normalize graphs")
        for widget in (self.sources, self.jobs, self.go, self.reload):
            widget.setEnabled(True)

    def show_result(self, result):
        folder, self.files = result
        graph = self.files["normalized_graph"]
        from graph_quality import quality_html
        self.quality.setHtml(quality_html(self.files["normalization_report"]["graph_quality"]))
        stats = graph["statistics"]
        self.nodes = {n["node_id"]: n for n in graph["nodes"]}
        self.pages.setEnabled(True)
        self.actions.setEnabled(True)
        self.resume.show()
        self.show_pages()
        self.result_name.setText("  " + Path(self.selected.key[2]).name + "   /   " + self.jobs.currentText())
        self.outcome.setText(
            f"{len(self.nodes):,} nodes    {len(graph['edges']):,} edges    "
            f"{stats['errors']} errors    {stats['warnings']} warnings    •    Saved to {folder.name}"
        )
        self.outcome.setToolTip(str(folder))
        self.status.setText("Normalization complete. Select View results to explore the graph.")
        rows = []
        for index, (title, key) in enumerate([
            ("Functions", "functions"), ("Classes", "classes"), ("Variables", "variables"),
            ("Conditions", "conditions"), ("Call sites", "call_sites"),
            ("Resolved relationships", "resolved"), ("Unresolved relationships", "unresolved"),
            ("Validation errors", "errors"), ("Validation warnings", "warnings")
        ]):
            fill = "#102f3f" if index % 2 == 0 else "#0c2634"
            rows.append(f'<tr bgcolor="{fill}"><td>{title}</td><td align="right">{stats[key]:,}</td></tr>')
        self.summary.setHtml(
            "<h2>Normalization summary</h2>"
            '<table width="100%" cellpadding="8" cellspacing="0">'
            '<tr bgcolor="#153645"><th align="left">Graph records</th><th>Input</th><th>Normalized</th></tr>'
            + "".join(f'<tr><td>{name.title()}</td><td align="center">{stats["native_"+name]:,}</td>'
                      f'<td align="center">{stats["normalized_"+name]:,}</td></tr>'
                      for name in ("nodes", "edges"))
            + f'</table><p style="color:#6af2c3">{stats["consolidated"]:,} duplicate node records consolidated</p>'
            + '<table width="100%" cellpadding="6" cellspacing="0">' + "".join(rows)
            + '</table><h3>Saved folder</h3>' + escape(str(folder))
        )
        funcs = [
            (f"{n['name']}   ·   L{n['start_line'] or '—'}", i)
            for i, n in self.nodes.items()
            if n["node_type"] in ("FUNCTION", "CONSTRUCTOR") and n["source_file"]
        ]
        populate(self.filters[0], [("All functions", None)] + funcs)
        for box, title, values in zip(
            self.filters[1:],
            ["Node types", "Relationships", "Graph sources"],
            [
                [n["node_type"] for n in self.nodes.values()],
                [e["edge_type"] for e in graph["edges"]],
                graph["metadata"]["input_graphs"],
            ],
        ):
            populate(box, [(title, None)] + [(v, v) for v in sorted(set(values))])
        for key, (page, text) in self.json_views.items():
            data = self.files.get(key, graph.get(key))
            total = len(data) if isinstance(data, list) else 1
            populate(
                page, [(f"{i + 1} – {min(i + 40, total)} of {total}", i) for i in range(0, total, 40)]
            )
            self.json_page(key)
        if funcs:
            self.filters[0].setCurrentIndex(1)
        else:
            self.filter()
        self.pages.setCurrentIndex(0)
        self.canvas.fit()

    def json_page(self, key):
        if self.files:
            box, text = self.json_views[key]
            i = box.currentData() or 0
            data = self.files.get(key, self.files["normalized_graph"].get(key))
            text.setPlainText(
                json.dumps(
                    data[i : i + 40] if isinstance(data, list) else data, indent=2, ensure_ascii=False
                )
            )

    def filter(self):
        if not self.files:
            return
        func, kind, rel, source = [box.currentData() for box in self.filters]
        root = self.nodes.get(func, {})
        query = self.search.text().strip().casefold()
        valid = {
            i
            for i, n in self.nodes.items()
            if (not kind or kind == n["node_type"])
            and (not source or source in n["source_graphs"])
            and (
                not func
                or i == func
                or n["properties"].get("declaration_id") == func
                or (
                    n["start_line"]
                    and (root["start_line"] or 0)
                    <= n["start_line"]
                    <= (root["end_line"] or root["start_line"] or 0)
                )
            )
        }
        self.adj = defaultdict(list)
        for e in self.files["normalized_graph"]["edges"]:
            a, b = e["source"], e["target"]
            if a not in valid or b not in valid or (rel and rel != e["edge_type"]):
                continue
            if source and not any(r["graph_type"] == source for r in e["original_references"]):
                continue
            self.adj[a].append(e)
            self.adj[b].append(e)
        choices = [
            (label(n), i)
            for i, n in self.nodes.items()
            if i in valid and (not rel or i in self.adj) and query in label(n).casefold()
        ]
        choices.sort(key=lambda x: (x[1] != func, x[1] not in self.adj, x[0]))
        populate(self.focus, choices)
        self.draw()

    def toggle_details(self, url):
        self.raw_details = not self.raw_details
        self.inspect()

    def inspect(self):
        for item in self.canvas.scene().selectedItems():
            if item.data(0) not in self.nodes:
                continue
            node = self.nodes[item.data(0)]
            title = escape(display_name(node))
            if self.raw_details:
                body = "<pre>" + escape(json.dumps(node,indent=2,ensure_ascii=False)) + "</pre>"
            else:
                location = Path(node["source_file"]).name if node["source_file"] else "External or unknown"
                if node["start_line"]:
                    location += f" · line {node['start_line']}"
                    if node["end_line"] and node["end_line"]!=node["start_line"]:
                        location += f"–{node['end_line']}"
                refs = node["original_references"]
                fields = [("Location", location), ("Signature",node["signature"]),
                          ("Graph sources", ", ".join(node["source_graphs"])),
                          ("Original references", "\n".join(dict.fromkeys(
                              f"{r['parser']} · {r['original_node_id']}" for r in refs)))]
                body = f"<b style='color:#6af2c3'>{node['node_type']}</b><h3>{title}</h3>"
                for key,value in fields:
                    if value:
                        body += f"<p><b style='color:#9cb8c5'>{key}</b><br>" + escape(value).replace("\n","<br>") + "</p>"
            link = "Show details" if self.raw_details else "View raw JSON"
            self.details.setHtml(f'<a style="color:#65dab5" href="toggle">{link}</a><br><br>'+body)

    def draw(self):
        scene = self.canvas.scene()
        scene.clear()
        self.details.clear()
        start = self.focus.currentData()
        if not start:
            self.count.setText("No matches")
            self.details.setPlainText("Try a different name or choose All functions and clear the filters.")
            return
        limit = self.limit.currentData()
        ids = [start]
        edges = {}
        for i in ids:
            # Prefer source-level facts when only a few neighbors will fit.
            def priority(edge):
                neighbor = edge["target"] if edge["source"] == i else edge["source"]
                node = self.nodes[neighbor]
                if node["node_type"] in ("PARAMETER", "CALL_SITE", "CONDITION", "RETURN", "VARIABLE") and node["name"] != "this":
                    return 0
                if node["node_type"] in ("TOKEN", "MODIFIER", "SYNTAX") or node["name"] == "this":
                    return 2
                return 1

            for e in sorted(self.adj[i], key=priority):
                a, b = e["source"], e["target"]
                other = b if a == i else a
                if other not in ids:
                    if len(ids) >= limit:
                        continue
                    ids.append(other)
                if len(edges) < 24:
                    edges[e["edge_id"]] = e
            if len(edges) >= 24:
                break
        self.count.setText(f"{len(ids)} shown   ·   {self.focus.count()} matches   ")
        source = [
            "digraph {rankdir=LR; nodesep=0.4; node [shape=box,width=2.6,height=.72,fixedsize=true];"
        ]
        source.extend(f"n{i};" for i in range(len(ids)))
        for e in edges.values():
            source.append(
                f'n{ids.index(e["source"])} -> n{ids.index(e["target"])} [label="{e["edge_type"]}",fontsize=9];'
            )
        try:
            layout = json.loads(
                subprocess.check_output(
                    ["dot", "-Tjson"],
                    input=("\n".join(source) + "}").encode(),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    timeout=5,
                )
            )
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            self.details.setPlainText(f"Graphviz layout unavailable. {exc}")
            return

        def point(pos):
            x, y = map(float, pos.split(","))
            return QPointF(x, -y)

        for e in layout.get("edges", []):
            coords = e["pos"].split()
            end = point(coords.pop(0)[2:])
            path = QPainterPath(point(coords[0]))
            for j in range(1, len(coords) - 2, 3):
                path.cubicTo(*map(point, coords[j : j + 3]))
            path.lineTo(end)
            color = QColor("#7295a6")
            scene.addPath(path, QPen(color, 1.4))
            for op in e.get("_hdraw_", []):
                if "points" in op:
                    scene.addPolygon(
                        QPolygonF([QPointF(x, -y) for x, y in op["points"]]),
                        QPen(color),
                        QBrush(color),
                    )
            text = scene.addSimpleText(e["label"].replace("_"," ").title().replace("Ast ", "AST "))
            text.setBrush(QBrush(QColor("#9fd2dd")))
            text.setScale(0.83)
            text.setPos(point(e["lp"]) - text.boundingRect().center() * 0.83)
        for obj in layout["objects"]:
            i = ids[int(obj["name"][1:])]
            n = self.nodes[i]
            pos = point(obj["pos"])
            rect = scene.addRect(
                QRectF(-94, -26, 188, 52),
                QPen(QColor("#41e2ac" if i == start else "#497688")),
                QBrush(QColor("#10564d" if i == start else "#143645")),
            )
            rect.setPos(pos)
            rect.setData(0, i)
            rect.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
            rect.setToolTip(label(n))
            name = display_name(n).replace("\n", " ")
            text = scene.addSimpleText(
                name[:23] + "\n" + n["node_type"] + f"  ·  {n['start_line'] or '—'}"
            )
            text.setBrush(QBrush(QColor("#edfffb")))
            text.setParentItem(rect)
            text.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            text.setScale(0.85)
            text.setPos(-86, -18)
            if i == start:
                rect.setSelected(True)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-15, -15, 15, 15))
        self.canvas.fit()

    def export(self, key):
        name = key + ".json" if key != "graphml" else "normalized.graphml"
        path, _ = QFileDialog.getSaveFileName(self, "Export", name)
        if path:
            try:
                if key == "graphml":
                    graphml(self.files["normalized_graph"], path)
                else:
                    Path(path).write_text(
                        json.dumps(self.files[key], ensure_ascii=False), encoding="utf8"
                    )
            except OSError as exc:
                QMessageBox.warning(self, "Export failed", str(exc))
