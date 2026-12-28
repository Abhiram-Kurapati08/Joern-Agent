import json
import sys
from bridge import BASE, ROOT, VIEWS, DEFAULT_URL, saved, describe, run_parser
from desktop import Studio, Worker, launch
from knowledge import Knowledge
from PySide6.QtWidgets import (QTabWidget, QDialog, QFormLayout, QComboBox, QLineEdit,
                               QDialogButtonBox, QMessageBox)


class SyntaxWorker(Worker):
    def run(self):
        try:
            self.done.emit(str(run_parser(self.request)))
        except Exception as exc:
            self.error.emit(str(exc))


class SyntaxStudio(Studio):
    joern_view = False
    def __init__(self):
        super().__init__()
        self.nav.blockSignals(True)
        self.nav.clear()
        for i,(title,_) in enumerate(VIEWS.values(),1):
            self.nav.addItem(f'{i:02}    {title}')
        self.nav.blockSignals(False)
        self.nav.setCurrentRow(0)
        for path in reversed(saved(BASE/'outputs')):
            self.add_job(path.parent)

    def add_job(self, job):
        # The inherited initializer also looks up old Joern jobs. Keep them separate.
        if job.parent == BASE/'outputs':
            self.jobs.addItem(describe(job/'manifest.json'), job)
            self.jobs.setCurrentIndex(self.jobs.count()-1)

    def load(self):
        key = list(VIEWS)[self.nav.currentRow()]
        title, guide = VIEWS[key]
        self.title.setText(title)
        self.guide.setText(guide)
        job = self.jobs.currentData()
        previous = self.files.currentText()
        self.files.blockSignals(True)
        self.files.clear()
        if job:
            meta = json.loads((job/'manifest.json').read_text())
            summary = f"{meta['methods']} declarations   /   {meta['imports']} imports   /   {meta['calls']} call sites"
            comparison = meta.get('comparison', {})
            if 'matched' in comparison:
                summary += f"   /   {comparison['matched']} method matches with Joern"
            if meta['warnings'] or meta['diagnostics']:
                summary += '   /   Check extraction report for warnings'
            self.statusBar().showMessage(summary)
            for path in sorted((job/'graphs'/key).glob('*.dot')):
                with path.open(encoding='utf8') as stream:
                    label = json.loads(stream.readline().removeprefix('digraph ').split(' {')[0])
                self.files.addItem(label,path)
        if self.files.count()>1:
            self.files.setCurrentIndex(max(1,self.files.findText(previous)) if previous!='Whole file' else 0)
        self.files.blockSignals(False)
        self.draw()

    def draw(self):
        super().draw()
        if self.info.text().startswith('Empty graph'):
            self.canvas.scene().clear()
            self.info.setText('No matching syntax in this file.')

    def analyze(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('Tree-sitter')
        form = QFormLayout(dialog)
        source = QComboBox()
        source.addItem('Public GitHub repository', None)
        for path in saved(ROOT/'outputs'):
            source.addItem('Compare saved file  /  '+describe(path),path.parent.name)
        url = QLineEdit(DEFAULT_URL)
        url.setMinimumWidth(440)
        filename = QLineEdit('ClinicServiceTests.java')
        form.addRow('Source',source)
        form.addRow('GitHub URL',url)
        form.addRow('Java filename',filename)
        source.currentIndexChanged.connect(lambda i: (url.setEnabled(i==0),filename.setEnabled(i==0)))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if not dialog.exec():
            return
        self.worker = SyntaxWorker(self)
        self.worker.request = dict(saved=source.currentData(),url=url.text(),filename=filename.text())
        self.worker.done.connect(self.complete)
        self.worker.error.connect(self.failure)
        self.worker.finished.connect(lambda: self.new.setEnabled(True))
        self.new.setEnabled(False)
        self.statusBar().showMessage('Analyzing Java syntax and rendering graphs…')
        self.worker.start()

    def complete(self,result):
        from pathlib import Path
        self.add_job(Path(result))
        self.nav.setCurrentRow(0)


class Engines(QTabWidget):
    def closeEvent(self,event):
        if any(hasattr(self.widget(i),'worker') and self.widget(i).worker.isRunning()
               for i in range(self.count())):
            event.ignore()
            QMessageBox.information(self,'Analysis running','Wait for analysis to finish before closing.')
        else:
            super().closeEvent(event)


def start():
    app, joern = launch()
    joern.hide()
    tabs = Engines()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel
    tabs.setWindowTitle('Graph Studio  /  Java analysis')
    tabs.setObjectName('engines')
    tabs.tabBar().setExpanding(False)
    logo = QIcon(str(ROOT/'assets/studio.svg'))
    tabs.setWindowIcon(logo)
    brand = QWidget()
    header = QHBoxLayout(brand)
    header.setContentsMargins(20, 0, 10, 13)
    mark = QLabel()
    mark.setPixmap(logo.pixmap(29, 29))
    header.addWidget(mark)
    name = QLabel('Graph Studio')
    name.setObjectName('brand')
    header.addWidget(name)
    tabs.setCornerWidget(brand, Qt.Corner.TopLeftCorner)
    tabs.addTab(joern,'Joern')
    tabs.addTab(SyntaxStudio(),'Tree-sitter')
    tabs.addTab(Knowledge(),'Knowledge Graph')
    from ContextEngineering.ui.normalization_tab import NormalizationTab
    normalization = NormalizationTab()
    tabs.addTab(normalization,'Graph Normalization')
    from ContextEngineering.ui.catalog_tab import CatalogTab
    from ContextEngineering.ui.context_tab import ContextTab
    catalog=CatalogTab()
    tabs.addTab(catalog,'Catalog && Search')
    tabs.addTab(ContextTab(catalog),'Context Retrieval')
    tabs.currentChanged.connect(lambda i: normalization.refresh() if tabs.widget(i) is normalization else None)
    tabs.resize(1260,830)
    tabs.setCurrentIndex(1)
    def fit_graph(i):
        canvas = getattr(tabs.widget(i), 'canvas', None)
        if canvas is not None:
            canvas.fit()
    tabs.currentChanged.connect(fit_graph)
    tabs.show()
    tabs.currentWidget().canvas.fit()
    return app,tabs


if __name__=='__main__':
    app,tabs = start()
    sys.exit(app.exec())
