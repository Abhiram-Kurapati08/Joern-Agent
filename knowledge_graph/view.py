from pathlib import Path
base = Path(__file__).resolve().parent
template = (base/'template.html').read_text(encoding='utf8')
data = (base/'graph.json').read_text(encoding='utf8').replace('<',r'\u003c')
(base/'Explore.html').write_text(template.replace('GRAPH_DATA',data),encoding='utf8')
