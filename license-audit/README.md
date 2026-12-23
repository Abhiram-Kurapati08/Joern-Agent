# Graph Studio license review

**Decision — hold approval under the MIT / Apache-2.0-only rule.** PySide6 Essentials fails even a direct-library-only test. Broader checks identify additional issues in both interfaces, normalization, graph rendering and extraction. The original application has not been modified. This is a policy screen of the inspected workspace, not a determination of license infringement or legal clearance.

## How to read the result

MIT and Apache-2.0 are the two exact permitted identifiers. A choice under an OR expression can qualify when the permitted option is selected and documented. An AND expression with a disallowed term fails. BSD, PSF, MIT-CMU, LGPL, GPL, EPL, MPL, OFL and proprietary licenses do not pass this specific rule, regardless of cost or permissiveness. Tool use, linking, redistribution and ownership of output are different questions. Count outside software separately until management defines scope.

| Scope | Finding |
|---|---|
| Direct Python requirements | 5 packages. Four match at project level. The desktop toolkit fails. |
| All pinned Python distributions | 42 matched the installed versions. 23 match, one offers an Apache-2.0 choice, 18 are outside. This counts package declarations only. |
| Bundled and indirect components | Further conflicts include Joern JARs, BSD code listed in PyArrow notices and fonts in Streamlit. No complete allowlist clearance. |
| Development and runtime tools | CPython, Git, Oracle JDK and Graphviz fall outside. If covered, replacing the desktop UI cannot resolve these issues. |

## Direct dependencies and affected features

| Python package | Installed | Declared license | Finding |
|---|---|---|---|
| [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/) | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Outside. Desktop windows, tabs, dialogs and SVG rendering. [Qt commercial terms](https://doc.qt.io/qtforpython-6/commercial/index.html) also fall outside the two allowed licenses. |
| [Streamlit](https://github.com/streamlit/streamlit/blob/develop/LICENSE) | 1.68.0 | Apache-2.0 | Package match. Optional web launchers pull in 16 outside packages including the shared typing-extensions. |
| [Pydantic](https://github.com/pydantic/pydantic/blob/main/LICENSE) | 2.14.4 | MIT | Package match. Normalization schemas require typing-extensions, also required by pydantic-core and typing-inspection. |
| [tree-sitter](https://github.com/tree-sitter/py-tree-sitter/blob/master/LICENSE) | 0.27.0 | MIT | Package match. Syntax and normalization source locations. |
| [tree-sitter-java](https://github.com/tree-sitter/tree-sitter-java/blob/master/LICENSE) | 0.23.5 | MIT | Package match. Java grammar. |

The [Python inventory](python-packages.csv) lists exact versions, license evidence paths, package-only results, scopes and parent candidates for all 42 packages and two additional pip installations. The pins come from requirements.lock.txt and TreeSitter/requirements.txt. pip 26.0.1 is an installation tool in each environment. Its own MIT declaration does not clear its vendored packages.

### All 18 outside Python packages

| Feature | Packages | Terms |
|---|---|---|
| Desktop | PySide6_Essentials, shiboken6 | LGPL/GPL options |
| Normalization and web | typing_extensions | [PSF-2.0](https://github.com/python/typing_extensions/blob/main/LICENSE) |
| Web | altair, click, idna, itsdangerous, Jinja2, MarkupSafe, pandas, protobuf, python-dateutil, starlette, uvicorn, websockets | BSD-3-Clause in these versions |
| Web | certifi | MPL-2.0 |
| Web | numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| Web | pillow | MIT-CMU |

Packaging 26.4 offers Apache-2.0 OR BSD-2-Clause. Document selection of Apache-2.0. The installed license texts for itsdangerous, Jinja2 and tree-sitter were checked where the metadata used generic classifiers.

### Dependencies that are easy to miss

- desktop.py and TreeSitter/studio.py load the UI. ContextEngineering/normalization/syntax.py can import build from TreeSitter/knowledge.py, which imports desktop and PySide6. Extract the graph builder into a UI-independent module before trying to ship normalization without Qt.
- app.py and TreeSitter/web.py use Streamlit. Removing the web entry points alone leaves dependencies in the shared main environment. Build a separate minimal environment and regenerate the lock for any narrower deployment.
- PyArrow 26.0.1 declares Apache-2.0, but its installed licenses/LICENSE.txt identifies BSD portions. Streamlit static assets contain 317 JavaScript files and 26 web fonts, including Adobe [Source Sans](https://github.com/adobe-fonts/source-sans/blob/release/LICENSE.md), [Source Code](https://github.com/adobe-fonts/source-code-pro/blob/release/LICENSE.md) and [Source Serif](https://github.com/adobe-fonts/source-serif/blob/release/LICENSE.md) families whose upstream terms include OFL-1.1. Confirm exact asset versions and bundled notices before redistribution.
- The local assets/chevron.svg and assets/studio.svg have no established third-party license in the inspected project. Confirm authorship. No root Graph Studio LICENSE file was found. Obtain the owner's authorization before choosing a project license. No package license grants permission to relicense other components.

## Tools and services outside the Python lock

| Component | Local evidence and role | Result |
|---|---|---|
| [Joern](https://github.com/joernio/joern) 4.0.713 | Configured joern-cli folder, engine.py launches joern-parse.bat and joern-export.bat with Java source input | Apache-2.0 upstream. The installed collection contains outside dependencies. |
| [Graphviz](https://graphviz.org/license/) 16.1.3 | dot.exe generates previews and lays out normalized nodes. GraphML, DOT and SVG are formats. | EPL-2.0, outside. The 67 installed DLLs were not individually cleared. |
| [Git for Windows](https://github.com/git/git/blob/master/COPYING) 2.55.0.windows.2 | Cloning, revision lookup and committed-file checks. Local Program Files/Git/LICENSE.txt | Git core GPL-2.0, outside. Distribution includes additional components. |
| [CPython](https://docs.python.org/3.14/license.html) 3.14.4 | Both virtual environments reference C:/Python314 | PSF-2.0 and additional notices, outside if runtimes count. |
| [Oracle JDK](https://www.oracle.com/java/technologies/javase/jdk-faqs.html) 26.0.1 | Java on PATH. Local JDK release and LICENSE files identify Oracle No-Fee Terms and Conditions unless another agreement applies. | Outside. Confirm the actual JVM for each deployment. A different free JDK is not automatically eligible. |
| [Neo4j](https://neo4j.com/licensing/) | Separate knowledge_graph/build.py posts to a local service. No Neo4j driver in the locked Python environments. No dependency on that service was found in the four-tab desktop workflow. | Optional. Community GPLv3 is outside. Installed service edition/version unverified. |

### Joern bundle

The [JAR inventory](joern-jars.csv) covers 1,044 physical JAR files in E:/Syneren Graphs/joern-cli, grouped by SHA-256 into 210 distinct artifacts. Of these, 109 occur under lib or frontends/javasrc2cpg/lib. These directories are candidates for the Java workflow. Their contents do not prove every library executes. The other 101 are elsewhere in the installation.

Examples from local Java manifests include protobuf-java 3.20.1 and ASM 9.9.1 under BSD-3-Clause, zstd-jni 1.5.7-11 under BSD-2-Clause and Trove core 3.1.0 under LGPL-2.1 terms. In the 109-artifact group, 16 have indicators of outside terms, 24 have indicators of allowed terms and 69 need additional evidence. These are triage signals. A dual-licensed JAR can mention both. Inspect its alternatives before rejecting it. A blank field means no matching declaration was read. The CSV lists embedded notice paths where present. It does not certify shaded dependencies, native binaries or exact release provenance.

## Source inputs and scope limits

Downloaded Java repositories are analyzed inputs. Keep them out of the application dependency count. Spring Petclinic checkouts have an Apache-2.0 root license. No root LICENSE, COPYING or NOTICE was found in the inspected FoodFrenzy, Calculator-javaProject or E-commerce-project-springBoot checkouts. Check rights before redistributing sample code or graphs containing source text. [GitHub guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) explains the implications of missing licenses.

The scan covered workspace Python imports, requirements, both virtual environments, command invocations, saved sample repository root notices and the configured Joern installation. It did not individually verify every compiled wheel component, native DLL, vendored JS module, font, external service or OS component. No release installer or runtime trace was audited. Proposed future products such as BGE-M3, FAISS and LLMs are outside this snapshot. Review them separately before adoption.

## Recommended next steps

1. Have management define whether external commands, infrastructure, language runtimes, development tools, analyzed source and redistributed samples are in scope. Record any exceptions explicitly.
2. Separate parser and normalization logic from GUI imports. For an all-Python-dependencies rule, replace or redesign the Qt interface and resolve the typing-extensions requirement. Isolate or replace the Streamlit environment. Do not uninstall required dependencies from the working application.
3. If external tools count, obtain a decision on Python, Java, Git, Graphviz and Joern before a rewrite. Replacing a command with a wrapper or remote endpoint does not change the underlying tool license.
4. Rebuild only the approved deployment environment, review binary and web asset notices, keep required license texts and notices, and check each release artifact against the allowlist. Reject unknowns pending review.
5. Run python -B license-audit/inventory.py from this workspace to refresh the two CSVs. It uses only the standard library and local files. Recheck the report manually when versions or paths change.
