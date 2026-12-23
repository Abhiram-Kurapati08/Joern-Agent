import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

from bridge import BASE, ROOT, saved
from desktop import Canvas, graph_theme
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QLabel, QPushButton, QFileDialog
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtSvg import QSvgRenderer


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def pairs():
    index = {}
    for folder in (BASE, ROOT):
        for path in saved(folder/'outputs'):
            try:
                meta = read(path)
                source = Path(meta['source']).name
                digest = hashlib.sha256((path.parent/'input'/source).read_bytes()).hexdigest()
                key = (meta['url'].rstrip('/').removesuffix('.git'), meta['commit'], meta['source'], digest)
                if folder == BASE:
                    if digest == meta['sha256'] and (path.parent/'syntax.json').exists():
                        index.setdefault(key, [None, path.parent])
                else:
                    entry = index.setdefault(key, [None, None])
                    if not entry[0] or not graphml(entry[0]):
                        entry[0] = path.parent
            except (OSError, ValueError, KeyError):
                continue
    def latest(key):
        return max((p/'manifest.json').stat().st_mtime for p in index[key] if p)
    for key in sorted(index, key=latest, reverse=True):
        yield key, *index[key]


def graphml(job):
    if job:
        return next((p for p in (job/'graphml').rglob('*')
                     if p.suffix.lower() in {'.xml', '.graphml'}), None)


def local_syntax(path):
    # Only extract facts. No cloning or rendering the full syntax graph set.
    result = subprocess.run(
        [str(BASE/'.venv/Scripts/python.exe'), '-B', '-c',
         'import sys,json; from parsers.treesitter_engine import parse; '
         'print(json.dumps(parse(sys.stdin.buffer.read())[0]))'],
        cwd=BASE, input=path.read_bytes(), capture_output=True, timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace')[-500:])
    return json.loads(result.stdout)


def build(key, joern, syntax):
    url, commit, source, digest = key
    tree = read(syntax/'syntax.json') if syntax else local_syntax(joern/'input'/Path(source).name)
    xml_path = graphml(joern)
    xml = ET.parse(xml_path) if xml_path else ET.Element('graphml')
    keys = {k.get('id'): k.get('attr.name') for k in xml.findall('{*}key')}
    signatures = defaultdict(list)
    for node in xml.iterfind('.//{*}node'):
        p = {keys.get(d.get('key')): (d.text or '').strip() for d in node}
        if p.get('labelV') == 'METHOD' and p.get('IS_EXTERNAL') == 'false':
            signatures[p.get('NAME'), p.get('LINE_NUMBER')].append(p.get('FULL_NAME'))

    nodes = [{'id': 0, 'kind': 'File', 'label': Path(source).name}]
    edges = []

    def add(parent, relation, kind, label, line, **props):
        i = len(nodes)
        nodes.append(dict(id=i, kind=kind, label=label, line=line, **props))
        edges.append(dict(source=parent, target=i, relation=relation))
        return i

    callers = defaultdict(list)
    for m in tree['methods']:
        name, line = m['name'], m['line']
        caller = f'{name} (L{line})'
        callers[caller].append(add(0, 'DECLARES', 'Method', caller, line, declaration=m['kind']))
    for ids in callers.values():
        if len(ids) == 1:
            n = nodes[ids[0]]
            matches = signatures[n['label'].split(' ')[0], str(n['line'])]
            if len(matches) == 1 and matches[0]:
                n['joern_full_name'] = matches[0]
    for imp in tree['imports']:
        add(0, 'IMPORTS', 'Import', imp['text'], imp['line'])
    for call in tree['calls']:
        ids = callers[call['caller']]
        receiver = call.get('receiver') or ''
        label = (receiver + '.' if receiver else '') + call['name'] + '()'
        add(ids[0] if len(ids)==1 else 0, 'REFERENCES', 'CallSite', label,
            call['line'], caller=call['caller'], name=call['name'], receiver=receiver)
    return dict(url=url, commit=commit, source=source, sha256=digest,
                joern_job=joern.name if joern else None, has_graphml=bool(xml_path),
                syntax_job=syntax.name if syntax else None, nodes=nodes, edges=edges)


def render(graph, focus):
    visible = {0, focus}
    for e in graph['edges']:
        if e['source'] == focus:
            visible.add(e['target'])
    lines = ['digraph KG { rankdir=LR; bgcolor="#061923"; node [shape=box,style="filled,rounded",fillcolor="#143b48",color="#41cca5",fontcolor="#efffff",fontname="Arial"]; edge [color="#7096a5",fontcolor="#9bdad7",fontname="Arial",fontsize=10];']
    for n in graph['nodes']:
        if n['id'] in visible:
            label = n['label']
            if n['kind'] in ('CallSite', 'Import'):
                label += f"  (L{n['line']})"
            if n.get('joern_full_name'):
                label += '  [J]'
            lines.append(f"{n['id']} [label={json.dumps(label, ensure_ascii=False)}];")
    for e in graph['edges']:
        if e['target'] in visible:
            lines.append(f"{e['source']} -> {e['target']} [label={e['relation']}];")
    return subprocess.run(['dot','-Tsvg'], input=('\n'.join(lines)+'}').encode(),
                          capture_output=True, check=True, timeout=15,
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout


class Knowledge(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)
        heading = QLabel('Knowledge graph')
        heading.setObjectName('heading')
        layout.addWidget(heading)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.files, self.methods = QComboBox(), QComboBox()
        bar.addWidget(self.files, 1)
        bar.addWidget(self.methods, 1)
        self.canvas = Canvas()
        for title, action in [('Refresh', self.refresh), ('Fit', self.canvas.fit),
                              ('Actual size', self.canvas.read_size), ('Export JSON', self.export)]:
            button = QPushButton(title)
            button.clicked.connect(action)
            bar.addWidget(button)
        self.status = QLabel()
        self.status.setObjectName('guide')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(self.canvas, 1)
        self.files.currentIndexChanged.connect(self.load)
        self.methods.currentIndexChanged.connect(self.draw)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        self.files.blockSignals(True)
        self.files.clear()
        for key, j, s in pairs():
            self.files.addItem(Path(key[2]).name+' / '+key[0].split('/')[-1]+' / '+key[1][:7], (key,j,s))
        self.files.blockSignals(False)
        self.load()

    def load(self):
        self.graph = None
        self.methods.clear()
        self.canvas.scene().clear()
        self.status.setText('Run a Java analysis in either parser, then reopen this tab.')
        if self.files.currentData():
            try:
                self.graph = build(*self.files.currentData())
                self.methods.addItem('File overview', 0)
                for n in self.graph['nodes']:
                    if n['kind']=='Method':
                        self.methods.addItem(n['label'], n['id'])
            except Exception as exc:
                self.status.setText(str(exc))

    def draw(self):
        self.canvas.scene().clear()
        focus = self.methods.currentData()
        if focus is None or not self.graph:
            return
        try:
            data = render(self.graph, focus)
            item = QGraphicsSvgItem()
            renderer = QSvgRenderer(item)
            if not renderer.load(graph_theme(data)):
                raise ValueError('Cannot display SVG')
            item.setSharedRenderer(renderer)
            self.canvas.scene().addItem(item)
            self.canvas.setSceneRect(item.boundingRect())
            self.canvas.fit()
            n = self.graph['nodes'][focus]
            detail = '[J] matched Joern signature' if self.graph['has_graphml'] else 'Tree-sitter only (no matching Joern GraphML)'
            self.status.setText(n.get('joern_full_name', n['label']) +
                f'   •   {detail}   •   Select a method for call sites. Targets are unresolved.')
        except Exception as exc:
            self.status.setText(str(exc))

    def export(self):
        if self.graph:
            path, _ = QFileDialog.getSaveFileName(self, 'Export full graph', 'knowledge.json', 'JSON (*.json)')
            if path:
                try:
                    Path(path).write_text(json.dumps(self.graph, indent=2), encoding='utf8')
                except OSError as exc:
                    self.status.setText(str(exc))
