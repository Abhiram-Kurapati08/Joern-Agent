"""Desktop catalog explorer with a persistent, isolated embedding worker."""
import json
import sys
from pathlib import Path
from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (QWidget,QComboBox,QPushButton,QHBoxLayout,QVBoxLayout,
    QLabel,QLineEdit,QListWidget,QTabWidget,QTextBrowser,QPlainTextEdit,QFileDialog)
from ContextEngineering.catalog import runs,read,VERSION
from .method_view import JavaViewer, ResultRow, overview

class CatalogTab(QWidget):
    def __init__(self):
        super().__init__()
        layout=QVBoxLayout(self)
        layout.setContentsMargins(18,14,18,14)
        layout.setSpacing(10)
        self.controls=[]
        def row(*widgets):
            box=QHBoxLayout()
            self.controls.extend(widgets)
            for i,w in enumerate(widgets): box.addWidget(w,1 if i==0 else 0)
            layout.addLayout(box)
        def button(title,fn):
            b=QPushButton(title)
            b.clicked.connect(lambda:fn())
            return b
        self.scope=QComboBox()
        self.scope.setMinimumWidth(230)
        self.scope.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.scope.currentIndexChanged.connect(self.reset)
        row(self.scope,button('Refresh',self.refresh),button('Build catalog',lambda:self.send('catalog')),
            button('Build index',lambda:self.send('index')),button('Export JSON',self.export))
        self.query=QLineEdit()
        self.query.setPlaceholderText('Find a method by name or describe what it does…')
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(lambda:self.send('search'))
        self.mode=QComboBox()
        self.mode.addItems(['Hybrid','Semantic','Keyword','BM25 + Graph'])
        search=button('Search',lambda:self.send('search'))
        search.setObjectName('primary')
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.query.textChanged.connect(self.edited)
        row(self.query,self.mode,search,button('All methods',self.reset))
        self.status=QLabel()
        self.status.setObjectName('guide')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        info=QHBoxLayout()
        info.addWidget(self.status,1)
        self.device=QLabel('Model starting…')
        self.device.setTextFormat(Qt.PlainText)
        self.device.setStyleSheet('color:#75e6c7')
        info.addWidget(self.device)
        layout.addLayout(info)
        self.list=QListWidget()
        self.list.setItemDelegate(ResultRow(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self.show_method)
        self.pages=QTabWidget()
        self.overview=QTextBrowser()
        self.overview.setOpenLinks(False)
        self.overview.anchorClicked.connect(self.goto_source)
        self.code=JavaViewer()
        self.raw=QPlainTextEdit(readOnly=True)
        for w,title in [(self.overview,'Overview'),(self.code,'Java source'),(self.raw,'Evidence JSON')]:
            self.pages.addTab(w,title)
        split=QHBoxLayout()
        split.addWidget(self.list,2)
        right=QVBoxLayout()
        right.setSpacing(3)
        self.title=QLabel()
        self.title.setObjectName('subtitle')
        self.location=QLabel()
        self.location.setObjectName('guide')
        for label in (self.title,self.location):
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            right.addWidget(label)
        right.addWidget(self.pages,1)
        split.setSpacing(18)
        split.addLayout(right,5)
        layout.addLayout(split,1)
        self.proc=QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.receive)
        self.active=None
        self.graph_proc=QProcess(self)
        self.graph_proc.readyReadStandardOutput.connect(self.receive)
        for proc in (self.proc,self.graph_proc):
            proc.errorOccurred.connect(lambda _,p=proc:self.done('Worker unavailable. Check system Python.') if self.active is p else None)
        self.graph_proc.finished.connect(lambda *_:self.done('Graph worker stopped.') if self.active is self.graph_proc else None)
        self.proc.finished.connect(self.stopped)
        self.busy=False
        self.action=None
        self.rows={}
        self.data=[]
        self.folders=[]
        self.ranked=False
        self.snapshot=None
        self.shown=[]
        from PySide6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        QTimer.singleShot(0,self.start_worker)

    def start_worker(self):
        if self.proc.state()!=QProcess.NotRunning:return
        self.device.setText('Model loading…')
        self.proc.start(sys._base_executable,['-B',str(Path(__file__).resolve().parents[1]/'search.py'),'--warm'])

    def shutdown(self):
        for proc in (self.proc,self.graph_proc):
            if proc.state()!=QProcess.NotRunning:
                proc.kill()
                proc.waitForFinished(3000)

    def stopped(self,*args):
        self.device.setText('Model offline')
        if self.active is self.proc: self.done(self.proc.readAllStandardError().data().decode(errors='replace')[-450:] or 'Search worker stopped.')

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh(only_if_changed=True)

    def refresh(self,only_if_changed=False):
        if self.busy:return
        folders=list(runs())
        snapshot=self.catalog_state(folders)
        if only_if_changed and self.snapshot==snapshot:return
        self.snapshot=snapshot
        old=self.scope.currentData()
        self.scope.blockSignals(True)
        self.scope.clear()
        self.folders=folders
        self.scope.addItem('All normalized files • latest per version')
        for f in self.folders:
            m=read(f/'manifest.json')
            self.scope.addItem(f"{Path(m['source_file']).name}  /  {m['repository']}  /  {m['repository_version'][:7]}",str(f))
        self.scope.setCurrentIndex(max(0,self.scope.findData(old)))
        self.scope.blockSignals(False)
        self.reset()

    @staticmethod
    def catalog_state(folders):
        result=[]
        for folder in folders:
            path=folder/'catalog/function_catalog.json'
            result.append((folder,path.stat().st_mtime_ns if path.exists() else None))
        return result

    def reset(self,*_):
        self.ranked=False
        self.query.clear()
        self.browse()

    def change_mode(self,*_):
        if self.ranked:self.send('search')

    def edited(self,s):
        if self.busy:return
        if not s.strip():
            self.browse()
        else:
            self.ranked=False
            self.status.setText('Press Enter or click Search to rank methods for this query.')
            self.display([])
            self.title.setText('Ready to search')
            self.location.setText('Choose Hybrid, Semantic or Keyword, then press Enter.')

    def selected(self):
        return [Path(self.scope.currentData())] if self.scope.currentData() else self.folders

    def browse(self,*args):
        if self.busy:return
        self.ranked=False
        self.rows={}
        self.data=[]
        models=set()
        for f in self.selected():
            p=f/'catalog/function_catalog.json'
            if not p.exists():continue
            data=read(p)
            if data.get('catalog_version')!=VERSION:continue
            self.data.append(data)
            m=data['metadata']
            for r in data['functions']:
                self.rows[r['function_id']]=(r,m)
            idx=p.parent/'function_id_mapping.json'
            if idx.exists(): models.add(read(idx)['model'].split('/')[0].replace('models--','').replace('--','/'))
        self.display(list(self.rows))
        if self.folders:
            info=f"{len(self.rows)} methods   ·   {len(self.data)}/{len(self.selected())} files cataloged"
            if len(self.data)<len(self.selected()):
                info+='   ·   Build catalog to include missing or outdated files.'
            elif models:
                info+='   ·   '+', '.join(sorted(models))
            self.status.setText(info)
        else:
            self.status.setText('Run Graph Normalization on a Java file first.')

    def display(self,ids,scores=None,bundle=None):
        self.bundle=bundle
        self.list.clear()
        self.shown=ids
        self.title.setText('No matching methods' if self.ranked else 'No methods to display')
        self.location.setText('Try another query or change the scope.' if self.ranked else 'Build the catalog from a normalized Java file.')
        self.location.setToolTip('')
        self.pages.setVisible(bool(ids))
        if ids:self.list.scrollToTop()
        for w in (self.raw,self.code,self.overview):w.clear()
        self.code.setExtraSelections([])
        for rank,i in enumerate(ids,1):
            r,m=self.rows[i]
            prefix=f'{rank:02}   ' if self.ranked else ''
            if bundle:prefix=bundle[rank-1]['role']+'   ·   '
            self.list.addItem(f"{prefix}{r['name']}\n{Path(m['source_file']).name}   ·   L{r['declaration_line']}")
            item=self.list.item(rank-1)
            tip=r['signature']+'\n'+m['repository']+' / '+m['source_file']+' @ '+m['repository_version'][:9]
            if bundle:tip+='\n'+bundle[rank-1]['reason']
            if scores is not None and scores.get(i) is not None:
                score=scores[i]
                item.setData(Qt.UserRole,score)
                item.setData(Qt.AccessibleTextRole,item.text()+f' FAISS cosine similarity {score:.6f}')
                tip+=f'\nFAISS cosine similarity: {score!r}\nHigher values indicate greater similarity.'
            item.setToolTip(tip)
        if ids:self.list.setCurrentRow(0)

    def show_method(self,i):
        if i<0:return
        r,m=self.rows[self.shown[i]]
        self.title.setText(f"{r['class_name']}.{r['name']}" if r['class_name'] else r['name'])
        span=f"Lines {r['start_line']}–{r['end_line']}" if r['end_line']!=r['start_line'] else f"Line {r['start_line']}"
        self.location.setText(f"{m['repository']}   /   {Path(m['source_file']).name}    ·    {span}    ·    {m['repository_version'][:9]}")
        self.location.setToolTip(m['source_file'])
        if self.bundle:
            reason=self.bundle[i]['reason']
            self.location.setText(self.location.text()+'\n'+(reason if len(reason)<165 else reason[:160]+'…'))
            self.location.setToolTip(m['source_file']+'\n'+reason)
        self.overview.setHtml(overview(r))
        self.overview.verticalScrollBar().setValue(0)
        self.code.load(r)
        self.raw.setPlainText(json.dumps(dict(metadata=m,function=r),indent=2))

    def goto_source(self,url):
        if url.scheme()!='source' or self.list.currentRow()<0:return
        key,index=url.path().split('/')
        record=self.rows[self.shown[self.list.currentRow()]][0]
        self.pages.setCurrentWidget(self.code)
        self.code.focus_fact(record[key][int(index)])

    def send(self,action):
        if self.busy or not self.folders:return
        if action=='search' and not self.query.text().strip():return self.browse()
        self.action=action
        self.busy=True
        for control in self.controls:control.setEnabled(False)
        if action=='search':
            self.display([])
            self.title.setText('Searching methods…')
            self.location.setText(self.query.text())
        self.status.setText('Processing locally…')
        if action=='search' and self.mode.currentText()=='BM25 + Graph':
            self.active=self.graph_proc
            if self.graph_proc.state()==QProcess.NotRunning:
                self.graph_proc.start(sys._base_executable,['-B',str(Path(__file__).resolve().parents[1]/'search.py')])
        else:
            self.active=self.proc
            self.start_worker()
        self.active.write((json.dumps(dict(action=action,folders=list(map(str,self.selected())),query=self.query.text(),mode=self.mode.currentText()))+'\n').encode())

    def request_seeds(self,request,callback):
        if self.busy:
            callback(None,'The catalog worker is busy. Retry when it finishes.')
            return
        self.action='seeds'
        self.context_callback=callback
        self.busy=True
        self.active=self.proc
        for control in self.controls:control.setEnabled(False)
        self.start_worker()
        self.proc.write((json.dumps(request)+'\n').encode())

    def done(self,message,result=None):
        self.active=None
        self.busy=False
        for control in self.controls:control.setEnabled(True)
        if self.action=='seeds':
            self.action=None
            self.context_callback(result,message)
            return
        if message and self.action=='search':
            self.title.setText('Search could not finish')
        self.status.setText(message)

    def receive(self):
        proc=self.sender()
        while proc.canReadLine():
            s=bytes(proc.readLine())
            try: msg=json.loads(s)
            except ValueError:continue
            if msg.get('device'):
                self.device.setText('Ready  ·  '+msg['device'])
                self.device.setToolTip('')
            if msg.get('warm'):
                if 'error' in msg:
                    self.device.setText('Model unavailable')
                    self.device.setToolTip(msg['error'])
                continue
            if 'error' in msg:
                self.done(msg['error'])
                continue
            if self.action=='seeds':
                self.done('',msg['result'])
                continue
            self.done('')
            self.snapshot=self.catalog_state(self.folders)
            if self.action!='search':self.query.clear()
            self.browse()
            if self.action=='search':
                self.ranked=True
                ids=[v['id'] for v in msg['result']]
                if any(i not in self.rows for i in ids):
                    self.display([])
                    self.status.setText('Catalog changed. Rebuild the index and search again.')
                    continue
                scores={v['id']:v['cosine'] for v in msg['result']} if self.mode.currentText()=='Semantic' else None
                if self.mode.currentText()=='BM25 + Graph':
                    self.display(ids,bundle=msg['result'])
                    if ids:
                        seed=self.rows[ids[0]][0]['name']
                        self.status.setText(f"BM25 seed: {seed}   ·   {len(ids)-1} related methods shown   ·   Same file and commit")
                    else:
                        self.status.setText('No BM25 match. Try a method name or a term from the code.')
                    continue
                self.display(ids,scores)
                self.status.setText(f'{self.mode.currentText()}   ·   {len(self.shown)} results from '+self.status.text())

    def export(self):
        if not self.data:return
        path,_=QFileDialog.getSaveFileName(self,'Export catalogs','function_catalog.json','JSON (*.json)')
        if path:
            try:Path(path).write_text(json.dumps(self.data[0] if len(self.data)==1 else self.data,indent=2),encoding='utf8')
            except OSError as exc:self.status.setText(str(exc))
