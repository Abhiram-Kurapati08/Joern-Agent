# Graph Normalization · schema 1.0

Run `python desktop.py` from the project root. Open **Graph Normalization**, choose the Java file and saved run in the sidebar, check the repository and parser IDs, then click **Normalize Graphs**. Returning to the tab rescans manifests. Missing views and rejected inputs are shown separately. Hover over the availability line for rejected paths.

The function selector initially focuses a local declaration. Select **All functions** to search the entire file. Press Enter after entering a name. The second selector centers the graph on a matching entity. Select a box for its full record, drag the background to pan, use the wheel to zoom and click **Fit** to recenter. Filters restrict the neighborhood to matching endpoints. The diagram starts with up to six nodes. Choose ten or fourteen for a wider view. Each diagram shows at most 24 edges. The JSON tabs page through the complete results, independently of filters. The summary includes the output folder. Export GraphML keeps the directed topology and stores each full record as a JSON string in the record attribute.

## Architecture and changes

`desktop.py` selects the desktop environment and launches `TreeSitter/studio.py`. The original Joern tab uses `engine.py` to clone a repository, isolate one Java file, build a CPG, export projections and render them. The Tree-sitter tab uses `bridge.py` to run `analyze.py` in its own environment. The Knowledge Graph tab uses `knowledge.py` to combine methods, imports and call references. The Streamlit application, extraction code, styles, downloaded sources and saved graphs remain unchanged.

Modified files are `TreeSitter/studio.py` (fourth tab and refresh), `requirements.txt` and `requirements.lock.txt`. Added files under ContextEngineering include the package initializers and the following modules.

| File | Responsibility |
|---|---|
| normalization/loader.py | Manifest discovery, canonical scope, SHA-256, Git origin and committed blob verification |
| normalization/schemas.py | Pydantic records and type vocabularies |
| normalization/graph.py | Identity indexes, directed multigraph, provenance, validation |
| normalization/joern.py | GraphML, Joern DOT and derived JSON/DOT readers |
| normalization/spans.py | Source span verification in the existing Tree-sitter interpreter |
| normalization/syntax.py | Tree-sitter and knowledge adapters |
| normalization/normalizer.py | Orchestration, metrics, JSON and GraphML export |
| ui/normalization_tab.py | PySide6 worker, viewer, JSON pages and export controls |
| tests/test_normalization.py | Unit, saved analysis and offscreen desktop regression tests |
| README.md | Usage, contract and example |

The desktop environment now uses Pydantic 2.14.4, pydantic-core 2.50.5, annotated-types 0.8.0 and typing-inspection 0.4.5. Existing Git and Graphviz executables must be on PATH for checkout checks and visualization. Use the existing TreeSitter/.venv for span verification. On a fresh install use the respective requirements files in the two environments. No indexing, retrieval or AI packages are required.

## Input and identity contract

* Matching requires the same canonical GitHub owner/repository, full commit, case-preserved slash-normalized relative path and SHA-256 of the isolated source bytes. HTTPS and Git SSH forms are supported. Each compatible Joern and Tree-sitter pair is independently selectable. Git verification compares the saved origin and committed blob with the input, allowing CRLF conversion. With no checkout, commit evidence is limited to the manifest and a warning is recorded.
* The primary CPG is GraphML, falling back to Joern's full DOT. Alternate serializations of one graph count once. Per-method DOT IDs are scoped to the saved Joern job and checked against CPG labels and lines when present. Repeated declarations within a DOT file count once. Implicit endpoints are included. Separate CFG entry nodes store the declaration ID in properties when available. METHOD_RETURN maps to METHOD_EXIT. A return statement is RETURN.
* The existing Tree-sitter Java parser verifies syntax.json and the saved named, concrete, call and import projections in memory. Matching the exact generated projection allows preorder node numbers to be associated with byte spans. No new extraction job, clone or SVG is required. Tree-sitter coordinates are one-based with exclusive ends and byte-based columns. Native Joern coordinates are retained in the references. An EOF coordinate can be column one after a trailing newline.
* Node IDs are SHA-256 of a JSON tuple containing the snapshot scope, node kind and identity key. Method keys include Joern's fully qualified signature, line and column. Matching a Java declaration checks the name, line, identifier column or header, and available end line. Tree-only syntax keys include start byte, end byte and grammar type. Other keys fall back to artifact plus native ID. Matching syntax occurrences across views uses span and type. Other cross-parser lookups require unique candidates with matching type, name and source line in the same snapshot. Ambiguity keeps separate records. Fallback IDs may change between different exports or when richer evidence becomes available.
* A compatible knowledge JSON is preferred. Otherwise the existing knowledge builder uses saved syntax and optional GraphML. Knowledge methods use the unique caller label and available Joern full name. Call sites use caller, name, line and receiver. A reference to an invocation does not prove a callee. Unverified symbolic targets stay unresolved. A resolved static link does not establish runtime dispatch.
* AST maps to AST_CHILD with order. CFG maps to CONTROL_FLOW. REACHING_DEF and DDG map to DATA_DEPENDENCY with variable. CDG maps to CONTROL_DEPENDENCY. PDG prefixes distinguish both kinds. ARGUMENT preserves position. Native TRUE_BODY and FALSE_BODY preserve branch facts. Unlabeled flow edges retain null branch labels. Unsupported Joern types become UNKNOWN with warnings. General Java grammar, punctuation and named syntax remain available as SYNTAX or TOKEN with the original grammar type.
* Edge IDs hash directed endpoints, normalized kind, branch, semantic properties, resolution and parallel occurrence number. Matching facts across projections accumulate references. Different kinds and parallel occurrences remain independent. Counts describe native records across artifacts and normalized records, including external entities, tokens and unresolved evidence. Function counts use only implemented SOURCE_METHOD records. Lambdas and constructors are counted separately.

## Files and downstream use

Results live in `ContextEngineering/outputs/<repository>/<commit>/<analysis hash>/`. Repeat runs save complete snapshots in sibling folders ending in -run2, -run3 and so on. Previous snapshots remain intact and use additional disk space. The Summary tab shows the exact path for the current run. The existing outputs ignore rule applies.

| File | Contents |
|---|---|
| normalized_graph.json | schema_version, metadata, nodes, edges and statistics |
| node_id_mapping.json | parser, graph_type, artifact, original_node_id and node_id |
| normalization_report.json | counts by type and overall statistics |
| validation_report.json | errors, warnings and statistics |
| manifest.json | source, commit, hash, input jobs, verified checkouts, generation time and schema version |

Node records carry node_id, node_type, name, qualified_name, signature, language, repository, repository_url, repository_version, source_file, start/end lines and columns, source_graphs, original_references and properties. External locations may be null. Each reference retains parser, graph, artifact, native ID, type and properties. JSON list positions such as methods/5 identify rows without native IDs.

Edge records carry edge_id, source, target, edge_type, source_graph, original_edge_type, branch_label, resolution_status, properties and original_references. The top-level source graph identifies the first contributor. Inspect all references for each contributing graph, artifact, row number, native endpoints, label and attributes.

For the future catalog, validate with `Graph.model_validate_json(path.read_bytes())` from `ContextEngineering.normalization.schemas` and check the accompanying validation report. Use `Graph.model_json_schema()` for the machine-readable schema. Select source-backed FUNCTION and CONSTRUCTOR declarations. Follow outgoing AST_CHILD edges for parameters, local declarations, calls and exceptions. Inspect CONDITION, CONTROL_FLOW, CONTROL_DEPENDENCY and DATA_DEPENDENCY separately. Use the CPG parameter INDEX to distinguish the implicit receiver. Use the exact source snapshot for slicing and carry original references forward. Filter by resolution status before treating calls as links to methods. This phase emits no function catalog.

## Verified saved examples

| Source | Joern / syntax jobs | Native nodes → normalized | Native edges → normalized | Errors / warnings |
|---|---|---:|---:|---:|
| FoodFrenzy / AdminServices.java | b819bda87297 / b206dfff2126 | 2,986 → 958 | 4,756 → 2,916 | 0 / 3 |
| E-commerce-project-springBoot / CartProductTest.java | 1a233dafddd0 / 4eac8bb36aea | 2,252 → 694 | 3,871 → 2,419 | 0 / 2 |
| spring-petclinic / ClinicServiceTests.java | 0fb9c2004751 / 2bc03fb19c8b | 13,618 → 4,106 | 22,354 → 13,643 | 0 / 6 |

FoodFrenzy's warnings concern repeated getAdminPassword calls on line 34 in update. CartProductTest has repeated getId calls on line 39. Petclinic preserves ANNOTATION_PARAMETER, ANNOTATION_PARAMETER_ASSIGN, CLOSURE_BINDING, METHOD_REF, an unlabeled node type and CAPTURE under UNKNOWN. Counts can therefore include separate records for ambiguous sites.

### AdminServices trace

[Open the full example](outputs/foodfrenzy/0005c9c085b45aa043efcd1c75b005c3ce1c9e52/2402c04d31da5861-run2/normalized_graph.json). The committed file is `src/main/java/com/example/demo/services/AdminServices.java` at `0005c9c085b45aa043efcd1c75b005c3ce1c9e52`.

Lines 49–59 contain `public boolean validateAdminCredentials(String email, String password)`. The normalized FUNCTION ID is `c6258c9409d8dbc5369bea541add63fcb10544d433eda93477ec197883c33eab`.

| Evidence | Original identity |
|---|---|
| Joern GraphML | METHOD 107374182405, com.example.demo.services.AdminServices.validateAdminCredentials:boolean(java.lang.String,java.lang.String) |
| Joern projections | 5-ast.dot, 5-ddg.dot and 5-pdg.dot share this declaration. 5-cfg.dot has a separate METHOD_ENTRY. The call graph uses the full signature. |
| Tree-sitter | method_declaration at methods/5 in syntax.json, named/00000.dot n262, cst/00000.dot n440, n1 in each 00006.dot |
| Knowledge | Method 6, validateAdminCredentials (L49), built in memory with knowledge.py because no compatible saved export existed |

ID prefixes below are for navigating this example only.

* Parameters on line 49 are email (21e6ef7888) and password (93badf412a). Joern also records this (b8f78687e1).
* Line 50 tests `email == null || password == null` (f74150c7f6). The CPG flow leads to false on line 51 or the admin assignment on line 53. A reaching definition links email on line 50 to its use on line 53.
* Line 53 contains findByAdminEmail (015b34a588) and trim (8a0ada1012).
* Line 54 tests `admin != null && admin.getAdminPassword() != null` (91bea43299) and calls getAdminPassword (979764e58b).
* Line 55 calls getAdminPassword (e141c28290) and equals (5f05fe23ac). Line 56 calls matches (5f05b52fe5) and getAdminPassword (e13562af41). Line 58 returns false.
* Restricting both endpoints to start lines 49–59 gives 59 CONTROL_FLOW, 139 DATA_DEPENDENCY and 36 CONTROL_DEPENDENCY edges. This includes parallel projection evidence and the separate CFG entry. The source does not label every CFG branch.

## Graph quality and preview policy

Use **Joern → Filters** for per-method AST, CFG, DDG, CDG and PDG views. **Show all** overrides the individual filters. **Graph quality** shows the saved DOT inventory. File-wide graphs stay independent of these controls. In the normalization results, open **Graph quality** for the normalized totals or read `normalization_report.json → graph_quality`. Per-export metadata is under `entries`, Joern counts under `by_graph`, and Tree-sitter and knowledge contributions under `other_inputs`. Validation totals cover the combined graph.

The classifier in `graph_quality.py` uses Joern METHOD properties, native IDs and source lines. A header without a native method ID can inherit a category from an unambiguous sibling with the same export ordinal and title. Without sufficient evidence the category stays UNKNOWN. Empty means no nodes or edges were exported. A placeholder requires an external CPG method, blank labels and only recognized stub nodes and edge shapes. Other unlabeled graphs retain their own classification. A single labeled node is valid. An empty CDG says nothing definitive about source conditions. Missing DOT views, malformed projections and SVG rendering failures are reported separately.

The renderer records skipped previews and reasons in new Joern manifests. Select a deferred method, then **Render preview** to run Graphviz on its DOT file. Existing manifests and previews remain in place. The original render status records the initial batch, while SVG presence reflects files found when the job is loaded. Quality totals count Joern DOT files, even when a GraphML representation is also present. No visibility filter removes normalization inputs.

For future catalog consumers select nodes with `node_type == "FUNCTION"`, `properties.method_category == "SOURCE_METHOD"` and `properties.has_implementation is True`. External methods retain static links. Operator METHOD entries use OPERATOR. External constructors count as external methods, and implicit local constructors keep the constructor category with a synthetic flag. Lambda nodes keep their native edges and an enclosing_method_id where a unique containing span exists. Source and implementation flags refer to this isolated file. Unknown facts can be null.

### Audit and rendering comparison

The old adapter merged projections into CPG identities and kept separate CFG entries. Empty CDG files added no records. Blank external projections contributed native edges and provenance. External METHOD records and operator declarations could carry the FUNCTION type, even though the old source-backed counter excluded them. That counter included two lambdas in ClinicServiceTests. Results below compare the paired jobs above with pre-change run2 snapshots. Preview counts were measured by rendering copied DOT inputs with Graphviz in temporary folders, with one additional deferred constructor successfully requested per file after the initial count.

| File | DOT exports | Empty | Stub only | Hidden at startup | SVG before → new batch | Implemented count before → now | External / operators | Consolidated nodes | Preserved edges |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ClinicServiceTests.java | 383 | 76 | 244 | 332 | 383 → 51 | 14 → 12 | 55 / 6 | 9,512 | 13,643 |
| AdminServices.java | 173 | 32 | 108 | 144 | 173 → 29 | 6 → 6 | 19 / 8 | 2,028 | 2,916 |
| CartProductTest.java | 93 | 18 | 60 | 82 | 93 → 11 | 2 → 2 | 13 / 2 | 1,558 | 2,419 |

The three comparisons found identical node ID sets and identical full edge lists, including direction, properties and provenance. The 76 Petclinic methods comprise 12 source methods, one constructor, two lambdas, 55 external methods and six internal operators. Four views each contribute 12 default previews, CDG contributes none, and three file-wide views contribute one each.

## Tests and limits

Run `.venv\Scripts\python -m unittest discover -s ContextEngineering/tests -v` from the project root. Tests cover scope rejection, source mutation, overloaded declarations, repeated variable names, parallel edges, partial graphs, validation failures, GraphML, saved-data repeatability, the AdminServices trace and offscreen desktop refresh with a newly created fixture.

The current source scope is one Java file. A file-wide projection and per-method projections may differ. The viewer uses source-line ranges for function filtering, so nested declarations may overlap. The readers target the current exporter formats. Malformed or contradictory evidence can stop a run and is shown in the status area. A missing view is reported without fabricating its contents. Graphs are held in memory during normalization. No new network extraction is part of the regression suite.

## Function catalog and semantic indexing

Open **Catalog & Search** after graph normalization. The scope defaults to the newest normalized run for each repository, commit, path and source hash. Select one file for isolated results. Click **Build catalog** to refresh method facts, or **Build index** to build both the catalog and indexes. Search also builds missing indexes. The first semantic query loads the model locally in a background process. Closing Graph Studio stops the worker.

Each normalized run has a catalog subfolder. function_catalog.json contains ordinary Java methods with implementations, source slices, normalized function IDs and line/column evidence. Constructors, declarations without bodies and separate lambda profiles are excluded. Nested lambda bodies are kept in the lambda field. Calls are source occurrences, not confirmed runtime targets. A missing fact-level node ID means there was no unique graph match at that position. Check catalog_validation.json for unmatched graph functions and inherited normalization warnings. Export JSON exports complete selected catalogs even when displaying ranked results.

The worker loads BAAI/bge-m3 from the local Hugging Face cache and uses normalized CLS vectors with FAISS inner product, one vector per method. An already cached all-MiniLM-L6-v2 is a fallback with mean pooling. Check the model label. Long inputs are truncated to 256 tokens after prepending method name, signature and call names. The full source is retained in the catalog and BM25 index. Keyword mode uses BM25 with camel-case tokenization. Hybrid combines both rankings using reciprocal rank fusion. Results are the ten highest ranked candidates and may include irrelevant methods.

For a fresh workstation install search-requirements.txt in the base Python environment and set up the existing TreeSitter virtual environment. Cache the BAAI/bge-m3 model locally before semantic indexing. No project code is sent to an embedding service. Run python ContextEngineering/search.py --build to populate the latest snapshots. Index files are vectors.faiss, bm25.json and function_id_mapping.json. The mapping records the local model revision, normalized graph digest and vector row IDs.

## Background loading and NVIDIA inference

Graph Studio starts its local embedding worker after the Qt event loop starts. The Catalog & Search indicator changes from Model loading to Ready after one real embedding. Requests sent during startup wait behind it. Closing the app releases the worker. FAISS still uses CPU. CUDA accelerates BGE-M3 inference for queries and indexing, with the existing precision, vector dimensions and batch size.

For the tested Windows Python 3.14 setup, keep the base CPU dependencies in search-requirements.txt. Install the optional CUDA wheel in a separate project directory from the repository root with:

    python -m pip install --no-deps --target .venv/cuda --index-url https://download.pytorch.org/whl/cu130 torch==2.14.1+cu130

If CUDA is unavailable the worker runs on CPU. To bypass the optional wheel entirely, launch from PowerShell with:

    $env:GRAPH_STUDIO_CPU = '1'
    python desktop.py

Remove the variable from the session with Remove-Item Env:GRAPH_STUDIO_CPU to restore automatic device selection.
## BM25 + Graph

Select this mode in Catalog & Search and enter a code term. Switching modes repeats the same submitted query. Compare the seed with the first Keyword result. Both use the same BM25 term scoring across the selected catalogs. No positive match means no bundle.

The graph worker runs independently of the embedding worker. It uses no vectors or model. The existing app still warms BGE-M3 in parallel for the other modes.

The top scoring method is the seed. Within its normalized snapshot the worker follows resolved CALLS edges in either direction, including calls through uniquely owned CONTAINS_CALL sites. It also finds methods that reference the same external method node via a two-edge path. Shared references are weaker evidence and unresolved targets are labeled. Direct links take priority, followed by shared target count, then source order and ID. Up to nine neighbors accompany the seed. Select a row for the reason and source. Export JSON still exports the selected catalogs.
