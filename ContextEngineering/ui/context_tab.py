"""Context planning and semantic seed inspection, sharing the catalog model process."""
import json
from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QComboBox, QLineEdit, QPushButton, QLabel, QTabWidget,
    QVBoxLayout, QHBoxLayout, QListWidget, QPlainTextEdit)
from ContextEngineering.catalog import runs, read
from ContextEngineering.retrieval import retrieve
from .method_view import ResultRow, JavaViewer


class ContextTab(QWidget):
    def __init__(self, catalog):
        super().__init__()
        self.catalog = catalog
        self.busy = False
        self.snapshot = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,14,18,14)
        layout.setSpacing(10)

        def row(*widgets):
            box = QHBoxLayout()
            for i,w in enumerate(widgets):
                box.addWidget(w, int(i==0))
            layout.addLayout(box)

        def label(style='guide'):
            w = QLabel()
            w.setObjectName(style)
            w.setWordWrap(True)
            w.setTextFormat(Qt.PlainText)
            w.setTextInteractionFlags(Qt.TextSelectableByMouse)
            return w

        self.scope = QComboBox()
        self.scope.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        refresh = QPushButton('Refresh')
        refresh.clicked.connect(lambda: self.refresh(True))
        self.open = QPushButton('Open output folder')
        self.open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.result['directory'])))
        row(self.scope,refresh,self.open)
        self.query = QLineEdit()
        self.query.setPlaceholderText('Ask about the selected code or paste a full function ID…')
        self.query.setClearButtonEnabled(True)
        self.k = QComboBox()
        self.k.addItems([str(i) for i in range(1,11)])
        self.k.setCurrentText('3')
        analyze = QPushButton('Analyze query')
        self.find = QPushButton('Find seeds')
        self.find.setObjectName('primary')
        row(self.query,QLabel('Top K'),self.k,analyze,self.find)
        self.controls = [self.query,self.scope,refresh,self.k,analyze,self.find]
        self.query.returnPressed.connect(self.run)
        analyze.clicked.connect(lambda: self.run(True))
        self.find.clicked.connect(lambda: self.run())
        self.status = label()
        layout.addWidget(self.status)
        body = QHBoxLayout()
        body.setSpacing(18)
        left = QVBoxLayout()
        self.intent = label('subtitle')
        left.addWidget(self.intent)
        self.summary = label()
        self.summary.setStyleSheet('background:#103342; padding:12px; color:#c4eaf5')
        left.addWidget(self.summary)
        self.heading = label('subtitle')
        left.addWidget(self.heading)
        self.list = QListWidget()
        self.list.setItemDelegate(ResultRow(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self.select)
        left.addWidget(self.list,1)
        body.addLayout(left, 4)
        right = QVBoxLayout()
        self.title = label('subtitle')
        self.location = label()
        right.addWidget(self.title)
        right.addWidget(self.location)
        self.pages = QTabWidget()
        self.code = JavaViewer()
        self.plan = QPlainTextEdit(readOnly=True)
        self.seeds = QPlainTextEdit(readOnly=True)
        for widget,title in [(self.code,'Java source'),(self.plan,'retrieval_plan.json'),(self.seeds,'seed_nodes.json')]:
            self.pages.addTab(widget,title)
        right.addWidget(self.pages,1)
        body.addLayout(right,6)
        layout.addLayout(body,1)
        for signal in (self.scope.currentIndexChanged,self.k.currentIndexChanged,self.query.textChanged):
            signal.connect(self.clear)
        self.clear()

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh()

    def refresh(self,force=False):
        if self.busy:
            return
        folders = list(runs())
        if not force and self.snapshot == folders:
            return
        self.snapshot = folders
        old = self.scope.currentData()
        groups = {}
        for p in folders:
            m = read(p/'manifest.json')
            key = (m['repository'],m['repository_version'],m.get('repository_url'))
            groups.setdefault(key,[]).append((m['source_file'],str(p)))
        self.scope.blockSignals(True)
        self.scope.clear()
        for (repo,rev,_),files in groups.items():
            suffix = f'   /   {repo}   /   {rev[:9]}'
            if len(files)>1:
                self.scope.addItem(f'All {len(files)} files'+suffix,[p for _,p in files])
            for name,p in files:
                self.scope.addItem(Path(name).name+suffix,[p])
                self.scope.setItemData(self.scope.count()-1,name,Qt.ToolTipRole)
        self.scope.setCurrentIndex(next((i for i in range(self.scope.count()) if self.scope.itemData(i)==old),0))
        self.scope.blockSignals(False)
        self.clear()

    def clear(self,*_):
        self.result = None
        self.open.setEnabled(False)
        self.list.clear()
        self.pages.hide()
        self.intent.setText('04   Query understanding')
        self.summary.setText('Analyze query previews the intent, graphs and planned directions. Find seeds runs both steps.')
        self.heading.setText('05   Seed functions')
        self.title.setText('Inspect the matching Java method')
        self.location.setText('Select a seed to review its original source and the two JSON files.')
        self.status.setText('BGE-M3  ·  FAISS cosine similarity  ·  One repository and commit per search'
                            if self.scope.count() else 'Normalize a Java file first.')

    def run(self,preview=False):
        if self.busy:
            return
        self.clear()
        if not self.query.text().strip() or not self.scope.currentData():
            self.status.setText('Select a normalized file and enter a question or function ID.')
            return
        req = dict(action='plan' if preview else 'seeds',query=self.query.text(),
                   folders=self.scope.currentData(),k=int(self.k.currentText()))
        if preview:
            try:
                self.finish(retrieve(req,list(map(Path,req['folders'])),None),'')
            except (OSError,ValueError,KeyError) as exc:
                self.status.setText(str(exc))
            return
        self.busy = True
        for w in self.controls:
            w.setEnabled(False)
        self.status.setText('Finding seeds locally… The first search may need to load BGE-M3 and build the index.')
        self.catalog.request_seeds(req,self.finish)

    def finish(self,result,error):
        self.busy = False
        for w in self.controls:
            w.setEnabled(True)
        if error:
            self.status.setText(error)
            return
        self.result = result
        self.open.setEnabled(True)
        self.open.setToolTip(result['directory'])
        plan = result['retrieval_plan']
        self.intent.setText('04   '+plan['intent'].replace('_',' ').title())
        directions = list(dict.fromkeys(plan['edge_directions'].values()))
        missing = sorted({g for values in plan['missing_inputs'].values() for g in values})
        self.summary.setText('   ·   '.join(plan['required_graphs'])+'\n'
            +'Planned traversal   ·   '+', '.join(directions)+f"   ·   {plan['max_hops']} hop limit"
            +('\nMissing inputs   ·   '+', '.join(missing) if missing else ''))
        self.plan.setPlainText(json.dumps(plan,indent=2,ensure_ascii=False))
        data = result.get('seed_nodes')
        self.pages.setTabVisible(0,bool(data))
        self.pages.setTabVisible(2,bool(data))
        self.pages.show()
        if not data:
            self.pages.setCurrentWidget(self.plan)
            self.title.setText('Retrieval plan')
            self.location.setText('Find seeds runs the plan with the current question and scope.')
            self.status.setText('Saved retrieval_plan.json   ·   No search or graph traversal performed.')
            return
        self.seeds.setPlainText(json.dumps(data,indent=2,ensure_ascii=False))
        self.pages.setCurrentWidget(self.code)
        self.heading.setText(f"05   Seed functions   ·   {len(data['seeds'])} of {data['candidate_count']}")
        self.status.setText(data['strategy']+'   ·   '+(data['device'] or 'Search bypassed')+
                            '   ·   Both JSON files saved   ·   Graph traversal pending')
        for s in data['seeds']:
            self.list.addItem(f"{s['rank']:02}   {s['name']}\n{Path(s['source_file']).name}   ·   L{s['start_line']}")
            item = self.list.item(self.list.count()-1)
            item.setData(Qt.UserRole,s['cosine'])
            item.setToolTip(s['signature']+'\n'+s['function_id'])
        self.list.setCurrentRow(0)

    def select(self,i):
        if i<0:
            return
        seed = self.result['seed_nodes']['seeds'][i]
        self.title.setText(seed['class_name']+'.'+seed['name'])
        self.location.setText(f"{seed['source_file']}   ·   Lines {seed['start_line']}–{seed['end_line']}")
        self.code.clear()
        try:
            for folder in self.scope.currentData():
                catalog = read(Path(folder)/'catalog/function_catalog.json')
                for r in catalog['functions']:
                    if r['function_id']==seed['function_id']:
                        self.code.load(r)
                        self.pages.setCurrentWidget(self.code)
                        return
        except (OSError,ValueError,KeyError):
            pass
        self.status.setText('Catalog changed. Refresh and run the query again.')
