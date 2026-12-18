from engine import *
import streamlit as st
st.set_page_config(page_title='Java Graph Extractor',layout='wide')
from theme import graph_theme
st.html(ROOT/'style.css')
st.title('Java Graph Studio')
st.caption('Single-file analysis with Joern and Graphviz')
jobs = sorted((ROOT/'outputs').glob('*/manifest.json'),key=lambda p:p.stat().st_mtime,reverse=True)
if jobs: st.session_state.setdefault('job',str(jobs[0].parent))
url=st.text_input('Public GitHub repository',DEFAULT_URL)
filename=st.text_input('Java filename','ClinicServiceTests.java')
joern=Path(st.text_input('Joern directory',r'E:\Syneren Graphs\joern-cli'))
dot=Path(st.text_input('Graphviz executable',r'C:\Program Files\Graphviz\bin\dot.exe'))
selected=st.multiselect('Graphs',list(TYPES)+['Call Graph','Dependency Graph'],default=list(TYPES)+['Call Graph','Dependency Graph'])
if st.button('Generate graphs',disabled=not selected):
    status=st.empty()
    try:
        st.session_state.job=str(extract(url,filename,joern,dot,selected,status.info)); status.success('Extraction finished. Review manifest for failures and empty graphs.')
    except Exception as e: status.error(str(e))
if 'job' in st.session_state:
    job=Path(st.session_state.job); manifest=json.loads((job/'manifest.json').read_text())
    st.json(manifest)
    st.code(next((job/'input').glob('*.java')).read_text(encoding='utf-8',errors='replace'),language='java')
    files=sorted((job/'graphs').rglob('*.svg'))
    if files:
        f=st.selectbox('Graph to view',files,format_func=lambda p:str(p.relative_to(job/'graphs')))
        st.image(graph_theme(f.read_bytes()).decode('utf8')); st.download_button('Download SVG',f.read_bytes(),f.name,'image/svg+xml')
        st.download_button('Download DOT',f.with_suffix('.dot').read_bytes(),f.with_suffix('.dot').name)
    st.caption('All output files: '+str(job))
