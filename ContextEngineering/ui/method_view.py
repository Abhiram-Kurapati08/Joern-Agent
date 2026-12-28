"""Method presentation. Source links address UTF-8 spans in the exact catalog record."""
from html import escape
import re

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import (QColor, QFontMetrics, QPainter, QSyntaxHighlighter,
                           QTextCursor, QTextFormat, QFont)
from PySide6.QtWidgets import (QWidget, QPlainTextEdit, QTextEdit, QStyledItemDelegate,
                               QStyle)


class ResultRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(100, max(62, 2*option.fontMetrics.height()+24))

    def paint(self, painter, opt, index):
        painter.save()
        rect=opt.rect.adjusted(0,1,0,-1)
        selected=bool(opt.state & QStyle.State_Selected)
        hover=bool(opt.state & QStyle.State_MouseOver)
        painter.fillRect(rect,QColor('#103f43' if selected else '#173b4a' if hover else '#0d2836'))
        if selected:
            painter.fillRect(rect.left(),rect.top(),3,rect.height(),QColor('#51e2b5'))
        name,detail=index.data().split('\n',1)
        box=rect.adjusted(14,6,-12,-6)
        box.setHeight(box.height()//2)
        font=QFont(opt.font)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor('#75f4d0' if selected else '#edf7fa'))
        painter.drawText(box,Qt.AlignVCenter,QFontMetrics(font).elidedText(name,Qt.ElideRight,box.width()))
        painter.setFont(opt.font)
        box.translate(0,box.height())
        score=index.data(Qt.UserRole)
        if score is not None:
            label=f'FAISS  {score:.6f}'
            painter.setPen(QColor('#75f4d0' if selected else '#89d7ff'))
            painter.drawText(box,Qt.AlignRight|Qt.AlignVCenter,label)
            box.setRight(box.right()-opt.fontMetrics.horizontalAdvance(label)-12)
        painter.setPen(QColor('#a8c5d1'))
        painter.drawText(box,Qt.AlignVCenter,
                         opt.fontMetrics.elidedText(detail,Qt.ElideMiddle,max(0,box.width())))
        painter.restore()


def mono(s, color='#d9eaf2'):
    return f'<span style="font-family:Consolas;color:{color};white-space:pre-wrap">{escape(s)}</span>'


def overview(r):
    size=len(r['parameters'])
    inputs='No parameters' if not size else f"{size} parameter"+('s' if size!=1 else '')
    output='No return value' if r['return_type']=='void' else 'Return type &nbsp;'+mono(r['return_type'],'#7ff1cb')
    parts=['<table width="100%" bgcolor="#123344" cellpadding="11" cellspacing="0"><tr><td>'+
           mono(r['signature'].strip(), '#a6dafe')+
           f'<p style="margin-top:8px;color:#bcd6e2">{inputs} &nbsp; · &nbsp; {output}</p></td></tr></table>']
    parts.append('<p style="margin:10px 0;color:#a5c3d2">Select a line number to highlight it in Java source.</p>')
    sections=[('parameters','Parameters'),('variables','Local variables'),('conditions','Conditions'),
              ('calls','Method calls'),('returns','Return statements'),('exceptions','Exception handling'),
              ('lambdas','Lambda expressions')]
    for key,title in sections:
        entries=r[key]
        if not entries:
            continue
        parts.append(f'<p style="margin-top:16px;margin-bottom:6px"><b>{title}</b>'
                     f' &nbsp;<span style="color:#82b1c5">{len(entries)}</span></p>')
        parts.append('<table width="100%" cellpadding="7" cellspacing="0">')
        for i,x in enumerate(entries):
            label=''
            value=x['code']
            first=x['focus_line']
            loc=f'L{first}'
            if key=='calls':
                # The name is the focus. Receivers can themselves contain calls.
                label=x['name']
                if len(value)>220 and x.get('receiver'):
                    value='….'+x['invocation']
            elif x['end_line']!=first:
                loc+=f"–{x['end_line']}"
            if key=='variables':
                value=(x['type']+' '+value).strip()
                label={'enhanced_for_statement':'Loop variable','resource':'Resource'}.get(x.get('binding'),'')
            if key in ('conditions','exceptions'):
                label=x['kind_java'].replace('_statement','').replace('_expression','').replace('_',' ')
                label={'ternary':'?:','catch formal parameter':'catch'}.get(label,label)
                if x['kind_java'] in ('try_statement','try_with_resources_statement','finally_clause'):
                    value=label
                    label=''
            if len(value)>220:
                value=value[:215].rstrip()+'…'
            color='#0e2a39' if i%2==0 else '#0a2330'
            link=f'<a style="color:#64e6bf;text-decoration:none" href="source:{key}/{i}">{loc}</a>'
            parts.append(f'<tr bgcolor="{color}"><td width="83" valign="top">{link}</td><td>'+
                         (f'<b style="color:#8ecfff">{escape(label)}</b><br>' if label else '')+
                         mono(value)+'</td></tr>')
        parts.append('</table>')
    if r['lambdas']:
        parts.append('<p>Lambda bodies are shown separately. Their calls and returns are excluded from the enclosing method.</p>')
    return ''.join(parts)


class JavaColors(QSyntaxHighlighter):
    pattern=re.compile(r'''//.*|/\*|"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|@[\w.]+|\b\d+(?:\.\d+)?\b|\b[A-Za-z_$][\w$]*''')
    keywords=set('public private protected static abstract final synchronized native default throws throw try catch finally return new this super if else switch case break continue do while for yield assert instanceof var class extends implements void boolean int char byte long short double float null true false'.split())

    def highlightBlock(self, s):
        state=max(0,self.previousBlockState())
        i=0
        while i<len(s):
            if state:
                end='*/' if state==1 else '"""'
                pos=s.find(end,i)
                j=len(s) if pos<0 else pos+len(end)
                color='#8caabb' if state==1 else '#f8cd92'
                start=i
                if pos>=0:state=0
            else:
                match=self.pattern.search(s,i)
                if not match:break
                start,j=match.span()
                token=match.group()
                if token in ('/*','"""'):
                    state=1 if token=='/*' else 2
                    color='#8caabb' if state==1 else '#f8cd92'
                elif token.startswith('//'):color='#8caabb'
                elif token[0] in ('"',"'") or token[0].isdigit():color='#f8cd92'
                elif token in self.keywords:color='#c5abff'
                elif token.startswith('@') or token[0].isupper():color='#85d7ff'
                elif s[j:].lstrip().startswith('('):color='#6ce8c3'
                else:
                    i=j
                    continue
            self.setFormat(len(s[:start].encode('utf-16-le'))//2,len(s[start:j].encode('utf-16-le'))//2,QColor(color))
            i=j
        self.setCurrentBlockState(state)


class Gutter(QWidget):
    def paintEvent(self,event):
        editor=self.parent()
        block=editor.firstVisibleBlock()
        painter=QPainter(self)
        painter.fillRect(self.rect(),QColor('#0c2532'))
        painter.setPen(QColor('#87abba'))
        painter.setFont(editor.font())
        while block.isValid():
            y=editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top()
            if y>self.height(): break
            painter.drawText(0,round(y),self.width()-10,editor.fontMetrics().height(),
                             Qt.AlignRight|Qt.AlignVCenter,str(editor.first+block.blockNumber()))
            block=block.next()


class JavaViewer(QPlainTextEdit):
    def __init__(self):
        super().__init__(readOnly=True)
        self.first=1
        self.setStyleSheet('QPlainTextEdit {font:11pt Consolas; padding:4px; background:#061923;}')
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.colors=JavaColors(self.document())
        self.gutter=Gutter(self)
        self.setViewportMargins(58,0,0,0)
        self.updateRequest.connect(lambda *_:self.gutter.update())

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.gutter.setGeometry(2,self.viewport().y(),52,self.viewport().height())

    def load(self,r):
        self.first=r['start_line']
        self.indent=r['indent']
        self.source=r['source'].encode()
        self.setExtraSelections([])
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(' ')*4)
        self.setPlainText(self.indent+r['source'])
        self.gutter.update()

    def focus_fact(self,fact):
        # Tree-sitter works in UTF-8 bytes. Qt uses UTF-16 and folds CRLF.
        def position(offset):
            prefix=self.indent+self.source[:offset].decode()
            return len(prefix.replace('\r\n','\n').encode('utf-16-le'))//2
        cur=QTextCursor(self.document())
        cur.setPosition(position(fact['focus_start']))
        self.setTextCursor(cur)
        self.centerCursor()
        line=QTextEdit.ExtraSelection()
        line.cursor=QTextCursor(cur)
        line.format.setProperty(QTextFormat.FullWidthSelection,True)
        line.format.setBackground(QColor('#113743'))
        cur.setPosition(position(fact['focus_end']),QTextCursor.KeepAnchor)
        mark=QTextEdit.ExtraSelection()
        mark.cursor=cur
        mark.format.setBackground(QColor('#26655f'))
        mark.format.setForeground(QColor('#ffffff'))
        self.setExtraSelections([line,mark])
