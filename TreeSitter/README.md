# Graph Studio Plus

Double-click **Graph Studio Plus.cmd** here or **Graph Studio.cmd** in the parent folder to use both desktop tabs. From the parent folder, run `python desktop.py` for both tabs or `python desktop.py --joern-only` for Joern alone. For the optional web version, run **Graph Studio Web.cmd** and visit http://127.0.0.1:8502. Stop the web server with Ctrl+C.

## Try it

1. Select **Tree-sitter / Java syntax** and choose a saved analysis, or click **New analysis**.
2. Use a public GitHub URL and one unique UTF-8 Java filename. Alternatively, choose **Compare saved file** in Source to parse a local Joern input without downloading it again.
3. Select Named syntax or Concrete syntax and choose a method or Whole file. Use Read, Fit, and the mouse wheel. Imports and Call references cover the whole file.
4. See Extraction report for syntax errors and comparison results. The add-on writes each job under TreeSitter/outputs with its own input, syntax.json, manifest.json, DOT and SVG files.

Named syntax retains named grammar nodes except comments. The concrete tree includes punctuation and comments. Call sites count method invocation expressions, including nested calls. They do not resolve types or count object creation. A constructor is a declaration in the summary. Comparison uses ordinary method names and source lines from saved Joern GraphML, excluding constructors and synthetic Joern names. It assumes the saved Java input still matches the GraphML. Overloads on the same line can be ambiguous. Agreement cannot validate flow, dependency or runtime behavior.

For Joern's original graphs, use the Joern tab. Joern runs continue to use the original outputs folder. The separate Tree-sitter worker uses Python bindings and Graphviz, with Git for new clones. Use trusted repositories. Large files may take time because both file and method graphs render at extraction time.

## Development

The UI reads the existing Graph Studio modules, theme and Python environment. The parser uses its own .venv. No changes to the parent application are needed. From this folder in PowerShell, the test command is:

    .\.venv\Scripts\python.exe -B test_syntax.py

To recreate just the add-on environment if missing, use Python 3.14:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

The desktop and web commands are:

    ..\.venv\Scripts\python.exe -B studio.py
    ..\.venv\Scripts\python.exe -B -m streamlit run web.py --server.address 127.0.0.1 --server.port 8502
