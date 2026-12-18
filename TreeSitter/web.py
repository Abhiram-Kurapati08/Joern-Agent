import json
import runpy
import streamlit as st
from bridge import BASE, ROOT, VIEWS, DEFAULT_URL, saved, describe, run_parser
from theme import graph_theme

st.set_page_config(page_title='Graph Studio', layout='wide')
engine = st.sidebar.radio('Analysis engine',['Tree-sitter','Joern'])
if engine == 'Joern':
    runpy.run_path(str(ROOT/'app.py'),run_name='__main__')
    st.stop()

st.html(ROOT/'style.css')
st.title('Tree-sitter · Java syntax')
source = st.selectbox('Source',[None,*saved(ROOT/'outputs')],
    format_func=lambda p: 'Compare saved file / '+describe(p) if p else 'Public GitHub repository')
with st.form('syntax'):
    url = st.text_input('Repository',DEFAULT_URL,disabled=bool(source))
    filename = st.text_input('Java file','ClinicServiceTests.java',disabled=bool(source))
    if st.form_submit_button('Analyze syntax'):
        try:
            with st.spinner('Parsing and rendering syntax graphs…'):
                run_parser(dict(saved=source.parent.name if source else None,url=url,filename=filename))
            st.session_state.pop('syntax_job',None)
        except Exception as exc:
            st.error(str(exc))

jobs = saved(BASE/'outputs')
if not jobs:
    st.stop()
path = st.selectbox('Saved Tree-sitter analyses',jobs,format_func=describe,key='syntax_job')
job = path.parent
meta = json.loads(path.read_text())
st.write(f"{meta['methods']} declarations · {meta['imports']} imports · {meta['calls']} call sites")
for warning in meta['warnings']:
    st.warning(warning)
if 'comparison' in meta:
    with st.expander('Joern method comparison',expanded=True):
        st.json(meta['comparison'])
view = st.selectbox('Graph',list(VIEWS),format_func=lambda k:VIEWS[k][0])
st.caption(VIEWS[view][1])
files = sorted((job/'graphs'/view).glob('*.dot'))
def label(p):
    with p.open(encoding='utf8') as stream:
        return json.loads(stream.readline().removeprefix('digraph ').split(' {')[0])
dot = st.selectbox('Scope',files,index=int(len(files)>1),format_func=label)
svg = dot.with_suffix('.svg')
if svg.exists():
    data = svg.read_bytes()
    if b'class="node"' in data:
        st.image(graph_theme(data).decode('utf8'))
        st.download_button('Save SVG',data,svg.name)
    else:
        st.info('No matching syntax in this file.')
else:
    st.warning('Rendering skipped or failed. See the report.')
st.download_button('Save DOT',dot.read_bytes(),dot.name)
st.download_button('Save syntax JSON',(job/'syntax.json').read_bytes(),'syntax.json')
with st.expander('Source and extraction report'):
    st.code(next((job/'input').glob('*.java')).read_text(encoding='utf8'),language='java')
    st.json(meta)
