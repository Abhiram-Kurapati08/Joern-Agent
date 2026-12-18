# Graph Studio development report — From GitHub to a local graph viewer

We built Graph Studio so a user can enter a public GitHub repository and a Java filename, generate eight views of the code, and explore the results without running Joern commands by hand. **The web app runs on the user’s computer.** A second, native Windows interface lets clients explore the same results without opening Edge.

Two saved analyses cover different repositories. Both completed with zero rendering failures or skipped files. Each run analyzed **one Java file**. Whole-repository navigation remains a proposed extension.

# How we arrived at the design

Opening exported graphs individually made it hard to switch between methods, compare views and understand a blank diagram. The starter project already had a Python script and a Streamlit form. We kept those foundations and separated the analysis code into `engine.py` so the web and desktop interfaces could share one extraction workflow.

1. **Set up the local environment.** We created `.venv` in `E:\Joern Agent` and installed the Python packages there. The saved environment includes Streamlit 1.68.0 and PySide6 Essentials 6.12.1. We reused the installed Git, Java, Joern and Graphviz tools. `pip check` found no dependency conflicts.
2. **Make the analysis repeatable.** We recorded the source path and Git commit for each run, isolated the selected file and reused one Joern code property graph for all requested exports. This keeps the views tied to the same source revision.
3. **Make the graphs easier to explore.** We added a Windows viewer with graph explanations, method selection, zoom, pan, Read and Fit controls, source inspection and saved analyses. Clients can move between views in one window.
4. **Separate styling from analysis.** `style.css` controls the web interface, `desktop.qss` styles Windows controls and `theme.py` recolors graph previews. The ivory background, violet nodes and orange arrows appear in previews while original downloads retain their Graphviz colors.

# How the local web app works

Streamlit runs `app.py` as a Python process on Windows. The browser connects to `127.0.0.1` on port `8501`. That address points back to the same computer. The browser displays the form and results, while Python runs Git, Joern and Graphviz on the machine. The local launch below limits access to that computer.

Selecting **Generate graphs** passes the URL, filename, tool paths and graph choices to `engine.extract()`. Streamlit displays progress and remembers the active results folder during the session. On a fresh session it can load the latest saved report. The user can inspect the Java code, select a graph and download its SVG image or DOT description.

The desktop app starts through `desktop.py` or `Graph Studio.cmd`. It calls the same engine in a background thread and reads the same output folders. It works independently of the Streamlit server. A fresh GitHub clone needs network access. Reviewing saved graphs works offline. The application uses no LLM, API key or hosted database.

# What happens after clicking Generate graphs

1. **Acquire the source.** Git makes a shallow clone of the repository’s default branch. Python records the commit and searches for the exact Java filename. If the filename is missing or ambiguous, extraction stops with a message.
2. **Parse once.** Python copies the matching file into `input/`. Joern’s `JAVASRC` frontend analyzes that folder and writes `cpg.bin`. The application does not build or run the downloaded Java project.
3. **Export six views.** Joern exports syntax, control flow, data dependence, control dependence, program dependence and the complete file-level code property graph as DOT files. DOT describes nodes and connections.
4. **Derive two more views.** Python reads Joern’s GraphML, follows syntax links to identify the method containing each call, and extracts call targets, imports and type references. The call and dependency folders also contain `edges.json` for later analysis.
5. **Render and validate.** Graphviz draws SVG images. Python counts SVG nodes, records empty diagrams separately and writes `manifest.json` with the source revision, results and warnings. Each new run gets a separate folder under `outputs/`.

## Problems we resolved during integration

**Missing call and dependency graphs.** The starter code searched for `.graphml` files. The installed Joern version produced `graphml/export.xml`. We updated the importer to recognize both extensions. Trimming whitespace in XML values also merged a duplicate PetClinic dependency, bringing the count from 92 to 91.

**Blank diagrams.** A valid SVG can contain zero nodes. We classify that result as empty and show an explanation in the desktop viewer. A control-dependence graph can be empty when no condition determines whether another statement executes. An empty result still warrants a source check.

**Large graph layouts.** We use Graphviz’s hierarchical `dot` layout for most views and `sfdp` for the full code property graph. The engine skips rendering DOT files over 2,000,000 bytes and allows 30 seconds per render. It retains the DOT file if rendering fails or exceeds a limit.

# What the two saved runs show

The figures below come from `outputs/default/manifest.json` for Spring PetClinic’s `ClinicServiceTests.java` at commit `3be767b` and `outputs/1a233dafddd0/manifest.json` for the Spring Boot e-commerce project’s `CartProductTest.java` at commit `5e74a46`. We counted the full graph nodes and edges in the saved SVG files.

| Graph and what it shows | PetClinic | E-commerce |
| --- | ---: | ---: |
| AST · How code is nested | 76 rendered | 18 rendered |
| CFG · Possible execution order | 76 rendered | 18 rendered |
| DDG · Where values are used | 76 rendered | 18 rendered |
| CDG · Which decisions govern execution | 76 empty | 18 empty |
| PDG · Data and control relationships together | 76 rendered | 18 rendered |
| CPG · Combined file graph | 1,400 nodes and 9,287 edges | 288 nodes and 1,724 edges |
| Call graph · Caller-to-target links | 136 links | 21 links |
| Dependency graph · Source references | 91 links | 15 links |

The first five rows count diagram files. Joern includes entries for external methods and operators, so 76 AST diagrams do not mean the Java file declares 76 methods. In the PetClinic export, 15 AST entries had method source locations. The last three rows describe one graph per view for each file.

## A concrete example from PetClinic

In `shouldFindOwnersByLastName`, the test searches for `Davis`, checks that two owners match, then searches for `Daviss` and checks that the result is empty. The control-flow graph shows the order of those steps. The data-dependence graph connects each search result to the assertion that uses it. The method has no explicit branch, which helps explain its empty control-dependence view.

The call graph includes `findByLastNameStartingWith`, `hasSize` and `isEmpty`. Some targets have unresolved signatures. This illustrates the boundary of the evidence. The graph identifies references in the source, while the exact runtime implementation can remain unknown. The dependency view likewise describes source references rather than a complete Maven dependency tree.

# How to restart the project in VS Code

Open `E:\Joern Agent` in VS Code and start a PowerShell terminal in that folder. To launch the local web app, run the following command and open `http://127.0.0.1:8501` on the same computer. Press `Ctrl+C` in that terminal to stop the server.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

For a browser-free demonstration, run the desktop command below. Close its window to exit. Both commands use the existing virtual environment directly.

```powershell
.\.venv\Scripts\python.exe desktop.py
```

# What remains to be built

The current version requires a public GitHub URL and a unique Java filename. The two saved runs demonstrate successful extraction and rendering on those inputs. They do not establish complete semantic accuracy across Java projects. A useful next test is a method with an explicit `if/else` so we can verify that the expected control-dependence edges appear.

For whole-repository support, the next step is to parse the selected Java source directories together, index packages, classes and methods, and render details on demand. That would let users start with a package overview and open a method graph without loading every diagram at once.
