import json
import os
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
sys.path.insert(0, str(ROOT))
from engine import DEFAULT_URL

VIEWS = {
    'named': ('Named syntax', 'AST-like view of named grammar nodes. Select a method for a closer look.'),
    'cst': ('Concrete syntax', 'The full syntax tree includes punctuation, keywords and comments.'),
    'calls': ('Call references', 'Arrows show invocation sites and source lines. Target types are unresolved.'),
    'imports': ('Imports', 'Each arrow links this file to a Java import declaration.'),
}


def saved(folder):
    return sorted(folder.glob('*/manifest.json'), key=lambda p:p.stat().st_mtime, reverse=True)


def describe(path):
    meta = json.loads(path.read_text(encoding='utf8'))
    return f"{Path(meta['source']).name}  /  {meta['commit'][:7]}  /  {path.parent.name[:6]}"


def run_parser(request):
    result = subprocess.run([str(BASE/'.venv/Scripts/python.exe'), '-B', str(BASE/'analyze.py')],
        input=json.dumps(request), text=True, encoding='utf8', errors='replace', capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW, env={**os.environ,'GIT_TERMINAL_PROMPT':'0'})
    if result.returncode:
        raise RuntimeError(result.stderr[-1500:] or 'Parser stopped unexpectedly')
    return Path(result.stdout.strip())
