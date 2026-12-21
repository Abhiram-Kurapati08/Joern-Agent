import json
import html
import re
import shutil
import sys
from pathlib import Path

if __name__ == '__main__':
    from importlib.util import find_spec
    python = Path(__file__).resolve().parent / '.venv' / 'Scripts' / 'python.exe'
    if find_spec('PySide6') is None and python.exists() and python.parent.parent != Path(sys.prefix):
        import subprocess
        sys.exit(subprocess.call([str(python), *sys.argv]))

# The combined window imports this module for the shared Studio widgets.
if __name__ == '__main__' and '--joern-only' not in sys.argv:
    sys.path.insert(0, str(Path(__file__).resolve().parent / 'TreeSitter'))
    from studio import start
    app, tabs = start()
    sys.exit(app.exec())

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPainter, QFont
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QListWidget, QPushButton, QComboBox, QGraphicsScene, QGraphicsView,
    QFileDialog, QPlainTextEdit, QDialog, QLineEdit, QMessageBox, QDialogButtonBox,
    QFormLayout, QCheckBox
)
from theme import graph_theme
from engine import ROOT, DEFAULT_URL, TYPES, extract

GUIDES = {
    'ast': ('Abstract syntax', 'Start at the method. Follow branches down to see how statements, calls and arguments fit together.'),
    'cfg': ('Control flow', 'Trace the arrows in execution order. A split shows alternative paths through the method.'),
    'ddg': ('Data dependence', 'Follow a value from where it is defined to the expressions that use it. Edge labels identify the data.'),
    'cdg': ('Control dependence', 'Look for conditions that decide whether a statement runs. Straight-line tests often have no control dependencies.'),
    'pdg': ('Program dependence', 'Follow DDG links for values and CDG links for decisions. Together they show what a statement depends on.'),
    'cpg': ('Code property graph', 'This file-wide map combines syntax, flow and references. Zoom into one cluster or use a method view for detail.'),
    'call_graph': ('Call graph', 'Read from caller to target. Symbolic targets are unverified. A CPG edge records a static link, not a runtime trace.'),
    'dependency_graph': ('Dependencies', 'Follow the file to its imports, types and method references. These are source references, not a Maven dependency tree.')
}
NAMES = list(TYPES) + ['Call Graph', 'Dependency Graph']


class Canvas(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(self.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)

    def zoom(self, factor):
        if 0.00001 < self.transform().m11() * factor < 30:
            self.scale(factor, factor)

    def wheelEvent(self, event):
        self.zoom(1.2 if event.angleDelta().y() > 0 else 1/1.2)

    def read_size(self):
        self.resetTransform()
        area = self.sceneRect()
        self.centerOn(area.center().x(), area.top() + self.viewport().height()/2)

    def fit(self):
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)


class Worker(QThread):
    progress = Signal(str)
    done = Signal(str)
    error = Signal(str)

    def run(self):
        try:
            self.done.emit(str(extract(*self.args, self.progress.emit)))
        except Exception as exc:
            self.error.emit(str(exc))


def button(text, action):
    b = QPushButton(text)
    b.clicked.connect(action)
    return b


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Graph Studio  /  Java')
        self.resize(1240, 780)
        page = QWidget()
        self.setCentralWidget(page)
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        rail = QWidget()
        rail.setObjectName('rail')
        rail.setFixedWidth(260)
        row.addWidget(rail)
        side = QVBoxLayout(rail)
        side.setContentsMargins(16, 24, 16, 20)
        side.setSpacing(14)
        brand = QLabel('Graph Studio')
        brand.setObjectName('brand')
        side.addWidget(brand)
        self.new = button('+  New analysis', self.analyze)
        self.new.setObjectName('primary')
        side.addWidget(self.new)
        side.addWidget(QLabel('SAVED ANALYSES'))
        self.jobs = QComboBox()
        side.addWidget(self.jobs)
        side.addWidget(QLabel('GRAPH VIEWS'))
        self.nav = QListWidget()
        for key, (title, _) in GUIDES.items():
            self.nav.addItem(f'{self.nav.count()+1:02}    {title}')
        side.addWidget(self.nav)
        side.addWidget(button('View Java source', lambda: self.inspect(False)))
        side.addWidget(button('Extraction report', lambda: self.inspect(True)))
        main = QVBoxLayout()
        main.setContentsMargins(18, 20, 24, 16)
        main.setSpacing(12)
        row.addLayout(main, 1)
        self.title = QLabel()
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        self.title.setObjectName('heading')
        self.guide.setObjectName('guide')
        main.addWidget(self.title)
        main.addWidget(self.guide)
        bar = QHBoxLayout()
        main.addLayout(bar)
        self.files = QComboBox()
        self.files.setMinimumContentsLength(14)
        self.files.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        bar.addWidget(self.files, 1)
        self.canvas = Canvas()
        for label, action in [('−',lambda: self.canvas.zoom(.8)),('+',lambda: self.canvas.zoom(1.25)),('Read',self.canvas.read_size),('Fit',self.canvas.fit),('Save as…',self.save)]:
            bar.addWidget(button(label, action))
        main.addWidget(self.canvas, 1)
        self.info = QLabel()
        self.info.setObjectName('stats')
        self.info.setWordWrap(True)
        main.addWidget(self.info)
        self.jobs.currentIndexChanged.connect(self.load)
        self.nav.currentRowChanged.connect(self.load)
        self.files.currentIndexChanged.connect(self.draw)
        self.nav.setCurrentRow(0)
        for manifest in sorted((ROOT/'outputs').glob('*/manifest.json'),key=lambda p:p.stat().st_mtime):
            self.add_job(manifest.parent)

    def add_job(self, job):
        meta = json.loads((job/'manifest.json').read_text())
        self.jobs.addItem(Path(meta['source']).stem+' · '+meta['commit'][:7], job)
        self.jobs.setCurrentIndex(self.jobs.count()-1)
        self.jobs.setItemData(self.jobs.currentIndex(), str(job), Qt.ItemDataRole.ToolTipRole)

    def load(self):
        key = list(GUIDES)[self.nav.currentRow()]
        title, guide = GUIDES[key]
        self.title.setText(title + ('   /   '+key.upper() if len(key)<=3 else ''))
        self.guide.setText(guide)
        job = self.jobs.currentData()
        previous = self.files.currentText()
        self.files.blockSignals(True)
        self.files.clear()
        if job:
            for path in sorted((job/'graphs'/key).rglob('*.dot'), key=lambda f: (len(f.stem.split('-')[0]),f.name)):
                with path.open(encoding='utf8',errors='replace') as stream:
                    name = re.search(r'digraph "([^"]+)"', stream.readline())
                self.files.addItem(html.unescape(name[1]) if name else path.name, path)
        self.files.setCurrentText(previous)
        self.files.blockSignals(False)
        self.draw()

    def draw(self):
        scene = self.canvas.scene()
        scene.clear()
        path = self.files.currentData()
        if not path:
            self.info.setText('No graph available. Start a new analysis or check the extraction report.')
            return
        svg = path.with_suffix('.svg')
        if not svg.exists():
            self.info.setText('Preview skipped or failed. Save the DOT file or check the report.')
            return
        data = svg.read_bytes()
        nodes, edges = (data.count(tag) for tag in (b'class="node"',b'class="edge"'))
        if not nodes:
            message = scene.addText('No control dependencies exported for this method.' if path.parent.name=='cdg' else 'No nodes exported for this method.')
            self.canvas.resetTransform()
            self.canvas.setSceneRect(message.boundingRect())
            self.info.setText('Empty graph · Joern exported no nodes for this method.')
            return
        item = QGraphicsSvgItem()
        renderer = QSvgRenderer(item)
        renderer.load(graph_theme(data))
        item.setSharedRenderer(renderer)
        item.setCacheMode(item.CacheMode.NoCache)
        scene.addItem(item)
        self.canvas.setSceneRect(item.boundingRect())
        self.canvas.fit()
        self.info.setText(f'{nodes:,} nodes    /    {edges:,} edges      ·      Scroll to zoom    /    Drag to pan')

    def save(self):
        path = self.files.currentData()
        if not path:
            return
        formats = ['SVG (*.svg)', 'DOT (*.dot)'] if path.with_suffix('.svg').exists() else ['DOT (*.dot)']
        dest, fmt = QFileDialog.getSaveFileName(self,'Save graph',path.stem,';;'.join(formats))
        if dest:
            try:
                shutil.copyfile(path.with_suffix('.svg' if fmt.startswith('SVG') else '.dot'),dest)
            except OSError as exc:
                QMessageBox.warning(self,'Save failed',str(exc))

    def inspect(self, report):
        job = self.jobs.currentData()
        if not job:
            return
        path = job/'manifest.json' if report else next((job/'input').glob('*.java'))
        dialog = QDialog(self)
        dialog.setWindowTitle(str(path))
        dialog.resize(860,650)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setFont(QFont('Consolas',11))
        text.setPlainText(path.read_text(encoding='utf8',errors='replace'))
        QVBoxLayout(dialog).addWidget(text)
        dialog.exec()

    def analyze(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('Analyze one Java file')
        form = QFormLayout(dialog)
        fields = []
        for name, value in [('GitHub URL',DEFAULT_URL),('Java filename','ClinicServiceTests.java'),('Joern directory',r'E:\Syneren Graphs\joern-cli'),('Graphviz',r'C:\Program Files\Graphviz\bin\dot.exe')]:
            field = QLineEdit(value)
            field.setMinimumWidth(420)
            form.addRow(name,field)
            fields.append(field)
        checks = [QCheckBox(name) for name in NAMES]
        for check in checks:
            check.setChecked(True)
            form.addRow(check)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if not dialog.exec():
            return
        selected = [c.text() for c in checks if c.isChecked()]
        if not selected:
            return
        url, file, joern, dot = [f.text().strip() for f in fields]
        self.worker = Worker(self)
        self.worker.args = url,file,Path(joern),Path(dot),selected
        self.worker.progress.connect(self.statusBar().showMessage)
        self.worker.error.connect(self.failure)
        self.worker.done.connect(self.complete)
        self.worker.finished.connect(lambda: self.new.setEnabled(True))
        self.new.setEnabled(False)
        self.worker.start()

    def failure(self, message):
        self.statusBar().showMessage('Extraction failed')
        QMessageBox.warning(self,'Extraction failed',message)

    def complete(self, result):
        self.add_job(Path(result))
        self.nav.setCurrentRow(NAMES.index(self.worker.args[-1][0]))
        warnings = json.loads((Path(result)/'manifest.json').read_text())['warnings']
        self.statusBar().showMessage(f'Finished with {len(warnings)} warnings. See extraction report.')

    def closeEvent(self,event):
        if hasattr(self,'worker') and self.worker.isRunning():
            event.ignore()
            QMessageBox.information(self,'Analysis running','Please wait for extraction to finish before closing.')
        

def launch():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet((ROOT/'desktop.qss').read_text(encoding='utf8'))
    window = Studio()
    window.show()
    window.canvas.fit()
    return app, window


if __name__ == '__main__':
    app, window = launch()
    sys.exit(app.exec())
