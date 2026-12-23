> built 2026-12-23 19:27 UTC from 76977a8 (main) · creel 0.1.7. Details: build_info.json

# index.html.md

# creel

**Extract a typed graph from a mess of sources.**

creel is a general, AI-powered **source-to-graph extraction engine**. You give it
(a) **sources** — freeform prose, tables, JSON, PDFs; (b) a **grammar** of the graph
you want — its node-types and edge-types and the typed values they carry; and (c)
**extractors** — pluggable strategies that know how to find each element. creel returns
a clean, auditable, typed **property graph** as a single source of truth, canonically a
JSON graph specification:

```python
extract(sources, graph_spec, extractors) -> graph
```

Everything downstream — persistence, query, graph-RAG, annotation, rendering to
slides/reports — is a *projection* of that one graph.

## Install

```bash
pip install creel                 # core: pydantic, jsonschema, networkx
pip install "creel[query]"        # SQL/JSON query extractors (duckdb, jmespath)
pip install "creel[ingest]"       # file loaders: PDF/DOCX/PPTX via docling, HTML via trafilatura, XLSX via openpyxl
pip install "creel[aix]"          # real LLM extraction/judging/embedding via aix (default)
pip install "creel[anthropic]"    # real LLM extraction via the Anthropic SDK directly
pip install "creel[semantic]"     # LinkML .yaml round-trip + RDF/SHACL validation (pyyaml, linkml, rdflib, pyshacl)
```

LinkML *dict* authoring and RDF-star/Turtle *export* are pure-Python and need no
extra — `[semantic]` only adds `.yaml`-file authoring and downstream validators.
Other extras reserve optional backends: `graphdb` (Neo4j/Oxigraph), `er` (Splink),
`eval` (DeepEval), `ocr` (Tesseract). The headline ones above cover most use;
`pip install "creel[llm]"` is an alias for the default provider (`aix`).

## A first taste

Declare a grammar, extract a graph from prose, validate it, emit canonical JSON:

```python
from creel import (
    GraphSpec,
    NodeType,
    EdgeType,
    AttrSchema,
    EnumDef,
    extract,
    validate_graph,
    to_canonical_json,
)

spec = GraphSpec(
    enums=(EnumDef("Currency", ("USD", "EUR")),),
    node_types=(
        NodeType("donor", attributes=(AttrSchema("name", required=True),)),
        NodeType("project", attributes=(AttrSchema("title", required=True),)),
    ),
    edge_types=(
        EdgeType(
            "funds",
            subject_type="donor",
            object_type="project",
            attributes=(
                AttrSchema("amount", range="integer", required=True, minimum=0),
                AttrSchema("currency", range="Currency", required=True),
            ),
        ),
    ),
)

# Deterministic pattern extractors (no LLM): regex over prose.
bindings = {
    "donor": (
        "regex_node",
        {"pattern": r"Donor:\s*(?P<name>.+)", "id_attribute": "name"},
    ),
    "project": (
        "regex_node",
        {"pattern": r"Project:\s*(?P<title>.+)", "id_attribute": "title"},
    ),
    "funds": (
        "regex_edge",
        {
            "pattern": r"(?P<donor>[\w ]+?) funds (?P<project>[\w ]+?) with (?P<currency>[A-Z]{3}) (?P<amount>\d+)",
            "source_id_template": "donor:{donor}",
            "target_id_template": "project:{project}",
            "casts": {"amount": "int"},
            "exclude_groups": ("donor", "project"),
        },
    ),
}
src = "Donor: Gov X\nProject: Water\nGov X funds Water with USD 1000000"

g = extract(src, spec, bindings, on_missing_binding="skip")
assert validate_graph(g, spec) == []
print(to_canonical_json(g))  # deterministic, git-diffable JSON
print(g.evidence)  # every element traced back to its source span
```

### With a real LLM (schema-as-extractor)

The attribute `description`s become the extraction instruction; the LLM client is
injected (no provider SDK in the core). This block is self-contained:

```python
from creel import GraphSpec, NodeType, AttrSchema, extract
from creel.extract.llm import aix_client

spec = GraphSpec(
    node_types=(
        NodeType(
            "donor",
            description="An entity that provides funding.",
            attributes=(
                AttrSchema(
                    "name", required=True, description="The donor's official name."
                ),
            ),
        ),
    )
)
prose = "Donor: Foundation Alpha (ref 301). Donor: Agency Beta (ref 918)."
g = extract(
    prose,
    spec,
    {"donor": ("llm", {})},
    services={"llm": aix_client()},
    on_missing_binding="skip",
)
```

## Skills (the AI-native interface)

creel is **AI-first**, and that includes how you *learn and drive it*. It ships
**agent skills** — `SKILL.md` cheat-sheets that make Claude (and any `gh skill`-aware
agent: Copilot, Cursor, Codex, Gemini) actually good at using creel, instead of
guessing from docstrings. They install with `pip` (bundled, offline) **or** `gh skill`:

```bash
# All consumer skills ride along with the package:
pip install creel            # creel/data/skills/* is bundled in the wheel

# …or install individually into your agent (cross-agent, pinnable):
gh skill install thorwhalen/creel creel-extract       # the end-to-end workflow
gh skill install thorwhalen/creel creel-grammar       # author a typed GraphSpec
gh skill install thorwhalen/creel creel-bindings      # choose extractor strategies
gh skill install thorwhalen/creel creel-evaluation    # pluggable verifiers (≠ ==)
gh skill install thorwhalen/creel creel-ai            # real LLM extraction
gh skill install thorwhalen/creel creel-projections   # resolve / view / export / trace
# add --agent <copilot|cursor|codex|gemini|claude> to target a host; @vX.Y.Z to pin
```

Once installed, just ask in plain language (“extract a graph from these documents with
creel”, “write a verifier for the amounts”) — the matching skill triggers automatically.
The skills cross-reference each other, so an agent that starts at `creel-extract` is
handed off to `creel-grammar`/`creel-bindings`/`creel-ai`/`creel-evaluation` as needed.
Prefer hand-written API calls? Scroll on — everything below still applies.

## What you get

- **Labeled Property Graph** — attributes (funding amounts, indicator values) live *on
  edges*, which have their own identity; deterministic, git-diffable canonical JSON.
- **Three extractor families** behind one `Extractor` protocol: deterministic
  **pattern/function**, **query** (DuckDB SQL / JMESPath over structured sources), and
  **LLM** (schema-as-extractor, validate-retry, faithfulness gate) — plus **cluster-pass**
  (extract several coupled types in one LLM call).
- **Ingestion** (`ingest()`): route-by-format file loaders (md/csv/json/txt built-in;
  PDF/DOCX/XLSX/HTML via extras).
- **Auditability**: every node/edge/value carries a separable **evidence** record
  (provenance + grounding selector back to the exact source span + confidence). A
  **reverse-trace index** answers “which elements did this passage produce?”, and a
  re-anchoring resolver keeps highlights valid across re-ingestion.
- **Evaluation by pluggable verifiers, not `==`**: `numeric_tolerance`, `set_match`,
  `graph_match` (partial credit), `llm_rubric` (NL-defined, G-Eval), … with a corpus runner.
- **Entity resolution** cascade (normalize → registry → LLM), the **reify** edge↔node
  toggle, **views** (DOT/Mermaid/Cytoscape/tables), and **export** adapters (JGF, GraphML,
  parameterized Cypher, RDF-star).

## Design & docs

The full reasoning lives in the research + design docs: start with the
[synthesis]() (decisions
D1–D15), then the [roadmap](), the
[decision log](), and the
[progress log](). A worked example is in
[`examples/`]().

## License

MIT.


# api.html.md

# API reference

| [`creel`](_autosummary/creel.html.md#module-creel)   | creel — a general, AI-powered source-to-graph extraction engine.   |
|-----------------------------------------------------------------------|--------------------------------------------------------------------|


# _autosummary/creel.html.md

# creel

creel — a general, AI-powered source-to-graph extraction engine.

creel extracts a typed graph from a heterogeneous set of sources (prose, tables,
JSON, schema specs) and emits it as a clean, auditable Labeled Property Graph — the
single source of truth from which downstream persistence, query, annotation, and
rendering are projected.

Conceptually the package is one parameterised facade:

```default
extract(sources, graph_spec, extractors) -> graph
```

It exposes the grammar ([`creel.spec`](_autosummary/creel.spec.html.md#module-creel.spec)), the graph model + canonical JSON
([`creel.graph`](_autosummary/creel.graph.html.md#module-creel.graph)), and the `extract` facade with all three extractor families:
deterministic pattern/function ([`creel.extract`](_autosummary/creel.html.md#creel.extract)), query
(`creel.extract.query` — `table_map`/`sql`/`json_query`), and
LLM/schema-as-extractor (`creel.extract.llm`). Around the facade sit the
pluggable verifier subsystem ([`creel.verify`](_autosummary/creel.verify.html.md#module-creel.verify)) and its corpus runner
([`creel.evaluation`](_autosummary/creel.evaluation.html.md#module-creel.evaluation)), file ingestion ([`creel.ingest`](_autosummary/creel.html.md#creel.ingest)), entity resolution
([`creel.resolve`](_autosummary/creel.resolve.html.md#module-creel.resolve)), the reify edge⇄node toggle ([`creel.reify`](_autosummary/creel.html.md#creel.reify)), and the
downstream view/export projections ([`creel.view`](_autosummary/creel.view.html.md#module-creel.view), [`creel.export`](_autosummary/creel.export.html.md#module-creel.export)). See
`misc/docs/design/ROADMAP.md` for the design history.

### Functions

| [`effective_attributes`](_autosummary/creel.html.md#creel.effective_attributes)(spec, type_id)               | Resolve the full attribute set for a type, including inherited attributes.                                                                                              |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`validate_graph`](_autosummary/creel.html.md#creel.validate_graph)(graph, spec, \*[, raise_on_error]) | Return the list of grammar-conformance issues for `graph` under `spec`.                                                                                                 |
| [`to_canonical_json`](_autosummary/creel.html.md#creel.to_canonical_json)(graph, \*[, spec, indent])      | Serialise `graph` to canonical JSON text — deterministic and git-diffable.                                                                                              |
| [`from_canonical_json`](_autosummary/creel.html.md#creel.from_canonical_json)(text, \*[, validate])         | Parse canonical JSON `text` into a [`Graph`](_autosummary/creel.html.md#creel.Graph) (see [`from_canonical_dict()`](_autosummary/creel.html.md#creel.from_canonical_dict)). |
| [`to_canonical_dict`](_autosummary/creel.html.md#creel.to_canonical_dict)(graph, \*[, spec])              | Build the canonical dict for `graph` (edges id-sorted; ready to serialise).                                                                                             |
| [`from_canonical_dict`](_autosummary/creel.html.md#creel.from_canonical_dict)(data, \*[, validate])         | Rebuild a [`Graph`](_autosummary/creel.html.md#creel.Graph) from a canonical dict.                                                                                 |
| [`validate_canonical`](_autosummary/creel.html.md#creel.validate_canonical)(data)                          | Validate a canonical document against the format schema.                                                                                                                |
| [`extract`](_autosummary/creel.html.md#creel.extract)(sources, graph_spec[, extractors, ...])   | Read `sources`, populate the graph described by `graph_spec`, return it.                                                                                                |
| [`ingest`](_autosummary/creel.html.md#creel.ingest)(path, \*[, source_id, loader])             | Load the file at `path` into a [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source).                                                            |
| [`ingest_paths`](_autosummary/creel.html.md#creel.ingest_paths)(paths)                               | Load several files into one [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle).                                                   |
| [`coerce_sources`](_autosummary/creel.html.md#creel.coerce_sources)(sources)                           | Normalise a flexible `sources` argument into a [`SourceBundle`](_autosummary/creel.html.md#creel.SourceBundle).                                                           |
| [`register_extractor`](_autosummary/creel.html.md#creel.register_extractor)(name)                          | Decorator registering an extractor *factory* under `name`.                                                                                                              |
| [`available_extractors`](_autosummary/creel.html.md#creel.available_extractors)()                            | Return the sorted names of all registered extractors (incl.                                                                                                             |
| [`resolve_graph`](_autosummary/creel.html.md#creel.resolve_graph)(graph, resolver, \*[, context])     | Return a new graph with same-entity nodes merged and edges remapped.                                                                                                    |
| [`normalize_entity`](_autosummary/creel.html.md#creel.normalize_entity)(text)                            | Normalize an entity mention for matching: casefold, strip punctuation/legal/honorific.                                                                                  |
| [`reify`](_autosummary/creel.html.md#creel.reify)(graph, edge_type, \*[, node_type, ...])     | Return a new graph with every `edge_type` edge promoted to a node.                                                                                                      |
| [`unreify`](_autosummary/creel.html.md#creel.unreify)(graph, edge_type, \*[, node_type, ...])   | Invert [`reify()`](_autosummary/creel.html.md#creel.reify): collapse well-formed relation-nodes back into edges.                                                   |
| [`to_node_edge_records`](_autosummary/creel.html.md#creel.to_node_edge_records)(graph)                       | Flatten the graph to `{"nodes": [...], "edges": [...]}` of plain records.                                                                                               |
| [`to_table`](_autosummary/creel.html.md#creel.to_table)(graph, type_id)                          | Rows for a single node-type *or* edge-type — one record per element.                                                                                                    |
| [`to_dot`](_autosummary/creel.html.md#creel.to_dot)(graph, \*[, label_attr])                   | Render the graph as Graphviz DOT (a directed multigraph).                                                                                                               |
| [`to_mermaid`](_autosummary/creel.html.md#creel.to_mermaid)(graph, \*[, label_attr])               | Render the graph as a Mermaid `flowchart` (ids aliased to be Mermaid-safe).                                                                                             |
| [`to_cytoscape`](_autosummary/creel.html.md#creel.to_cytoscape)(graph)                               | Project to Cytoscape.js `elements` (the reference interactive-view shape).                                                                                              |
| [`to_embedding_records`](_autosummary/creel.html.md#creel.to_embedding_records)(graph)                       | RAG-readiness: one `{"id","kind","type","text"}` record per element (EPIC 8.1).                                                                                         |
| [`reanchor`](_autosummary/creel.html.md#creel.reanchor)(selector, text, \*[, hint, fuzzy])       | Re-locate a `TextQuoteSelector` in (possibly changed) `text`.                                                                                                           |
| [`verify_anchor`](_autosummary/creel.html.md#creel.verify_anchor)(selector, text)                     | True if the selector's `exact` quote still occurs verbatim in `text`.                                                                                                   |
| [`set_attribute_evidence`](_autosummary/creel.html.md#creel.set_attribute_evidence)(graph, element_id, ...)    | Attach an evidence record to a specific attribute value (key `(id, attribute)`).                                                                                        |
| [`attribute_evidence`](_autosummary/creel.html.md#creel.attribute_evidence)(graph, element_id, attribute)  | Return the per-attribute evidence for `(element_id, attribute)`, or the element-level evidence as a fallback, or `None`.                                                |
| [`to_jgf`](_autosummary/creel.html.md#creel.to_jgf)(graph)                                     | Project to JSON Graph Format (v2-style: nodes as an id→object map).                                                                                                     |
| [`to_graphml`](_autosummary/creel.html.md#creel.to_graphml)(graph)                                 | Emit GraphML XML (string attributes; one `<key>` per attribute, id-sorted).                                                                                             |
| [`to_cypher`](_autosummary/creel.html.md#creel.to_cypher)(graph)                                  | Return `(statement, params)` pairs to load the graph into Neo4j safely.                                                                                                 |
| [`to_turtle`](_autosummary/creel.html.md#creel.to_turtle)(graph, \*[, base])                      | Emit RDF-star Turtle; edge attributes annotate quoted triples `<< s p o >>`.                                                                                            |
| [`schema_description_verifier`](_autosummary/creel.html.md#creel.schema_description_verifier)(element_type, \*)     | Build the default `llm_rubric` for an element, seeded from its `description`.                                                                                           |
| [`build_verifier`](_autosummary/creel.html.md#creel.build_verifier)(name, \*\*config)                  | Instantiate the named verifier with its `config`.                                                                                                                       |
| [`register_verifier`](_autosummary/creel.html.md#creel.register_verifier)(name)                           | Decorator registering a verifier *factory* under `name`.                                                                                                                |
| [`available_verifiers`](_autosummary/creel.html.md#creel.available_verifiers)()                             | Return the sorted names of all registered verifiers (incl.                                                                                                              |
| [`evaluate_case`](_autosummary/creel.html.md#creel.evaluate_case)(case)                               | Extract `case.sources` and score the result against `case.expected_graph`.                                                                                              |
| [`evaluate_corpus`](_autosummary/creel.html.md#creel.evaluate_corpus)(cases)                            | Evaluate every case and aggregate the results.                                                                                                                          |

### Classes

| [`AttrSchema`](_autosummary/creel.html.md#creel.AttrSchema)(name[, range, required, ...])          | Typed schema for a single attribute (a "leaf" value) of a node or edge.                                                                           |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------|
| [`EnumDef`](_autosummary/creel.html.md#creel.EnumDef)(name, permissible_values[, description])  | A named, reusable set of permissible values (a constrained value-set).                                                                            |
| [`ElementType`](_autosummary/creel.html.md#creel.ElementType)(id[, description, is_a, mixins, ...]) | Base for a node-type or edge-type — a position in a recursive taxonomy.                                                                           |
| [`NodeType`](_autosummary/creel.html.md#creel.NodeType)(id[, description, is_a, mixins, ...])    | A node-type (a.k.a.                                                                                                                               |
| [`EdgeType`](_autosummary/creel.html.md#creel.EdgeType)(id[, description, is_a, mixins, ...])    | An edge-type (a.k.a.                                                                                                                              |
| [`GraphSpec`](_autosummary/creel.html.md#creel.GraphSpec)([node_types, edge_types, enums, ...])   | A complete graph grammar: node-types, edge-types, and reusable enums.                                                                             |
| [`ValidationIssue`](_autosummary/creel.html.md#creel.ValidationIssue)(element, element_id, code, ...)   | A single grammar-conformance problem found in an instance graph.                                                                                  |
| [`Graph`](_autosummary/creel.html.md#creel.Graph)()                                           | A labeled property (multi-)graph with stable ids on nodes and edges.                                                                              |
| [`Node`](_autosummary/creel.html.md#creel.Node)(id, types[, attributes])                     | An immutable view of a graph node: its id, type label(s), and attributes.                                                                         |
| [`Edge`](_autosummary/creel.html.md#creel.Edge)(id, source, target, type[, attributes])      | An immutable view of a graph edge: a first-class, identity-bearing relation.                                                                      |
| [`Source`](_autosummary/creel.html.md#creel.Source)(id, content[, kind, schema, metadata])     | One input unit: prose, a table, a JSON document, etc.                                                                                             |
| [`SourceBundle`](_autosummary/creel.html.md#creel.SourceBundle)([sources])                           | An addressable, iterable collection of [`Source`](_autosummary/creel.html.md#creel.Source) objects.                                           |
| [`Extractor`](_autosummary/creel.html.md#creel.Extractor)(\*args, \*\*kwargs)                     | A strategy that extracts instances of one grammar element from sources.                                                                           |
| [`ExtractionContext`](_autosummary/creel.html.md#creel.ExtractionContext)(element_id, element_type, ...)  | Everything an extractor needs to do its job for one grammar element.                                                                              |
| [`Extraction`](_autosummary/creel.html.md#creel.Extraction)([nodes, edges, notes])                 | The result of running one extractor: the nodes and/or edges it found.                                                                             |
| [`ExtractedNode`](_autosummary/creel.html.md#creel.ExtractedNode)(id, type[, attributes, evidence])   | A node instance produced by an extractor (id + type label + attributes).                                                                          |
| [`ExtractedEdge`](_autosummary/creel.html.md#creel.ExtractedEdge)(id, type, source, target[, ...])    | An edge instance produced by an extractor (first-class, with own attributes).                                                                     |
| [`RegexNodeExtractor`](_autosummary/creel.html.md#creel.RegexNodeExtractor)(pattern[, node_type, ...])     | Produce nodes from regex matches over text sources.                                                                                               |
| [`RegexEdgeExtractor`](_autosummary/creel.html.md#creel.RegexEdgeExtractor)(pattern, ...[, ...])           | Produce first-class edges from regex matches over text sources.                                                                                   |
| [`Cache`](_autosummary/creel.html.md#creel.Cache)(\*args, \*\*kwargs)                         | A minimal get/set cache.                                                                                                                          |
| [`NullCache`](_autosummary/creel.html.md#creel.NullCache)()                                       | The default cache: stores nothing, always misses.                                                                                                 |
| [`DictCache`](_autosummary/creel.html.md#creel.DictCache)()                                       | A simple in-memory cache backed by a dict (handy for tests and single runs).                                                                      |
| [`ExtractorBinding`](_autosummary/creel.html.md#creel.ExtractorBinding)(element_id[, strategy, ...])     | Bind one grammar element (or a cluster) to a strategy or a direct callable.                                                                       |
| [`ExtractorBindings`](_autosummary/creel.html.md#creel.ExtractorBindings)([bindings])                     | A collection of [`ExtractorBinding`](_autosummary/creel.html.md#creel.ExtractorBinding), looked up by element id.                                       |
| [`ExtractionPolicy`](_autosummary/creel.html.md#creel.ExtractionPolicy)([max_retries, ...])              | How the LLM extractor should try, escalate, and flag for review.                                                                                  |
| [`Resolver`](_autosummary/creel.html.md#creel.Resolver)(\*args, \*\*kwargs)                      | Decide whether two nodes denote the same real entity.                                                                                             |
| [`NormalizeResolver`](_autosummary/creel.html.md#creel.NormalizeResolver)([key, aliases])                 | Match by a normalized key attribute (+ an optional alias table).                                                                                  |
| [`RegistryResolver`](_autosummary/creel.html.md#creel.RegistryResolver)(registry[, key])                 | Resolve mentions to canonical ids via an authoritative lookup table (an org registry).                                                            |
| [`LLMResolver`](_autosummary/creel.html.md#creel.LLMResolver)(judge[, key])                         | Adjudicate hard pairs with an injected judge `(name_a, name_b) -> bool`.                                                                          |
| [`CascadeResolver`](_autosummary/creel.html.md#creel.CascadeResolver)(resolvers)                        | Try resolvers in order (cheapest first); two nodes match if ANY resolver matches.                                                                 |
| [`Annotation`](_autosummary/creel.html.md#creel.Annotation)(id, target, body[, motivation, ...])   | A standoff annotation linking a `target` to a `body` with a `motivation`.                                                                         |
| [`Selection`](_autosummary/creel.html.md#creel.Selection)(id, source_id, selector)                | A reified, shareable selection of a source region (id + a grounding selector).                                                                    |
| [`AnnotatedGraph`](_autosummary/creel.html.md#creel.AnnotatedGraph)(graph[, annotations, ...])         | The render contract: graph + standoff annotation overlay + presentation hints.                                                                    |
| [`GraphRenderer`](_autosummary/creel.html.md#creel.GraphRenderer)(\*args, \*\*kwargs)                 | Render an [`AnnotatedGraph`](_autosummary/creel.html.md#creel.AnnotatedGraph) into a [`RenderArtifact`](_autosummary/creel.html.md#creel.RenderArtifact). |
| [`RenderArtifact`](_autosummary/creel.html.md#creel.RenderArtifact)(content, media_type[, metadata])   | The output of a renderer: content (str/bytes/dict) + its media type.                                                                              |
| [`TraceIndex`](_autosummary/creel.html.md#creel.TraceIndex)(graph)                                 | A rebuildable index from source locations to the elements grounded there.                                                                         |
| [`Evidence`](_autosummary/creel.html.md#creel.Evidence)(provenance[, grounding, confidence])     | The full audit record for one element: provenance + grounding + confidence.                                                                       |
| [`Provenance`](_autosummary/creel.html.md#creel.Provenance)(derived_from, generated_by[, ...])     | Where an element came from (PROV-lite + PAV as plain JSON keys).                                                                                  |
| [`Confidence`](_autosummary/creel.html.md#creel.Confidence)(method, score[, verified, ...])        | How sure we are, tagged with the *method* (scores are not cross-comparable).                                                                      |
| [`TextQuoteSelector`](_autosummary/creel.html.md#creel.TextQuoteSelector)(exact[, prefix, suffix])        | Anchor by quoting the exact source text plus a little surrounding context.                                                                        |
| [`TextPositionSelector`](_autosummary/creel.html.md#creel.TextPositionSelector)(start, end[, source_id])     | Anchor by character offsets `[start, end)` within a source.                                                                                       |
| [`Verifier`](_autosummary/creel.html.md#creel.Verifier)(\*args, \*\*kwargs)                      | A strategy that scores an `actual` value against an `expected` one.                                                                               |
| [`Verdict`](_autosummary/creel.html.md#creel.Verdict)(score, passed[, reason, details])         | The result of a verification: a normalised score plus an audit trail.                                                                             |
| [`VerificationContext`](_autosummary/creel.html.md#creel.VerificationContext)([element_type, spec, ...])    | Optional context a verifier may consult (element schema, services, config).                                                                       |
| [`ExactMatch`](_autosummary/creel.html.md#creel.ExactMatch)()                                      | `score=1.0` iff `actual == expected`; else `0.0`.                                                                                                 |
| [`NormalizedMatch`](_autosummary/creel.html.md#creel.NormalizedMatch)([casefold, strip, collapse_ws])   | Equality after normalising strings (casefold / strip / collapse whitespace).                                                                      |
| [`NumericTolerance`](_autosummary/creel.html.md#creel.NumericTolerance)([abs_tol, rel_tol])              | Compare numbers within an absolute and/or relative tolerance.                                                                                     |
| [`SetMatch`](_autosummary/creel.html.md#creel.SetMatch)([key, threshold])                        | Set-based precision/recall/F1 over (canonicalised) collections.                                                                                   |
| [`SchemaConstraint`](_autosummary/creel.html.md#creel.SchemaConstraint)([spec, predicate, description])  | Property-based check with **no expected value** — validates `actual` itself.                                                                      |
| [`SemanticSimilarity`](_autosummary/creel.html.md#creel.SemanticSimilarity)([threshold])                   | Similarity of free text.                                                                                                                          |
| [`Composite`](_autosummary/creel.html.md#creel.Composite)([components, threshold])                | Weighted combination of named sub-verifiers (promptfoo-style).                                                                                    |
| [`GraphMatch`](_autosummary/creel.html.md#creel.GraphMatch)([spec, attribute_verifiers, ...])      | Score an `actual` [`Graph`](_autosummary/creel.html.md#creel.Graph) against an `expected` one (partial credit).                              |
| [`LLMRubric`](_autosummary/creel.html.md#creel.LLMRubric)(criterion[, threshold, ...])            | Grade `actual` (optionally against `expected`) by a natural-language criterion.                                                                   |
| [`CorpusCase`](_autosummary/creel.html.md#creel.CorpusCase)(name, sources, spec, bindings, ...)    | One evaluation item: inputs + how to extract + the expected graph.                                                                                |
| [`CaseResult`](_autosummary/creel.html.md#creel.CaseResult)(name, verdict, actual_graph)           | The outcome of evaluating one case: the verdict + the produced graph.                                                                             |
| [`CorpusResult`](_autosummary/creel.html.md#creel.CorpusResult)(cases)                               | Aggregate outcome over a corpus.                                                                                                                  |

### Exceptions

| [`GraphValidationError`](_autosummary/creel.html.md#creel.GraphValidationError)(issues)   | Raised by [`validate_graph()`](_autosummary/creel.html.md#creel.validate_graph) when `raise_on_error` and issues exist.   |
|---------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|

### *class* creel.AnnotatedGraph(graph, annotations=(), presentation=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The render contract: graph + standoff annotation overlay + presentation hints.

#### annotations_for(element_id)

Return the annotations whose target is (or starts at) `element_id`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation)]

### *class* creel.Annotation(id, target, body, motivation='commenting', provenance=None, confidence=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A standoff annotation linking a `target` to a `body` with a `motivation`.

`target`: an element id (str), an `(element_id, attribute)` tuple, or a
[`Selection`](_autosummary/creel.html.md#creel.Selection) (a source span). `body`: a graph-element/category ref (str),
a free-text comment, or any structured insight. `provenance`/`confidence` reuse
the evidence vocabulary; `provenance.attributed_kind` distinguishes a
`software_agent` annotation (machine insight) from a `person` one (human coding).

#### target_element_id()

The graph element id this annotation targets, if any (else `None`).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### to_dict()

Serialise to a plain, JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.AttrSchema(name, range='string', required=False, multivalued=False, enum=None, minimum=None, maximum=None, pattern=None, description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Typed schema for a single attribute (a “leaf” value) of a node or edge.

These follow ordinary schema semantics: a value may be a freeform string or
number (or lists thereof via `multivalued`), or constrained to an `enum`,
bounded by `minimum`/`maximum`, or matched against a `pattern`.

The `description` is load-bearing: it doubles as the default natural-language
instruction for the *schema-as-extractor* and *schema-as-verifier* defaults, so
a usable extraction/verification can often be derived from the grammar alone.

#### NOTE
`minimum`/`maximum` are *value-level* constraints. Per decision D6
they are enforced in the verification pass, not by an LLM decoder’s grammar.

### *class* creel.Cache(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

A minimal get/set cache. Implementations must be exact-match.

#### get(key)

Return the cached value for `key`, or `None` if absent.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### set(key, value)

Store `value` under `key`.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### *class* creel.CascadeResolver(resolvers)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Try resolvers in order (cheapest first); two nodes match if ANY resolver matches.

#### canonical_id(cluster)

Use the first resolver that can name a canonical id; else the smallest id.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* creel.CaseResult(name, verdict, actual_graph)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of evaluating one case: the verdict + the produced graph.

#### *property* passed *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the case met its verifier’s threshold.

#### *property* score *: [float](https://docs.python.org/3/builtins/functions.html#float)*

The case’s normalised score in `[0, 1]`.

### *class* creel.Composite(components=tuple(), threshold=0.5)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Weighted combination of named sub-verifiers (promptfoo-style).

### *class* creel.Confidence(method, score, verified=None, review_status='auto')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

How sure we are, tagged with the *method* (scores are not cross-comparable).

#### to_dict()

Serialise to a plain dict, omitting an unset `verified` flag.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.CorpusCase(name, sources, spec, bindings, expected_graph, verifier=None, attribute_verifiers=dict(), services=dict(), on_missing_binding='skip')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One evaluation item: inputs + how to extract + the expected graph.

### *class* creel.CorpusResult(cases)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Aggregate outcome over a corpus.

#### *property* mean_score *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Mean case score (`1.0` for an empty corpus).

#### *property* pass_rate *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Fraction of cases that passed.

#### summary()

A compact, JSON-ready summary (mean score, pass rate, per-case scores).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.DictCache

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A simple in-memory cache backed by a dict (handy for tests and single runs).

#### get(key)

Return the cached value for `key`, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### set(key, value)

Store `value` under `key`.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### *class* creel.Edge(id, source, target, type, attributes=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An immutable view of a graph edge: a first-class, identity-bearing relation.

### *class* creel.EdgeType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False, subject_type=None, object_type=None)

Bases: [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)

An edge-type (a.k.a. link type): first-class, with its own typed attributes.

`subject_type` and `object_type` name the node-types this edge connects
(its endpoints). Edges have their own identity, so two `funds` edges between
the same donor and project (two distinct fundings) are distinguishable.

### *class* creel.ElementType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Base for a node-type or edge-type — a position in a recursive taxonomy.

The taxonomy is expressed by `is_a` (single-inheritance parent) plus
`mixins` (multiple inheritance). An element’s *effective* attributes are its
own plus all inherited ones (see [`effective_attributes()`](_autosummary/creel.html.md#creel.effective_attributes)). `id` is an
opaque identifier and may be a dotted path (e.g. `"result.outcome"`) by
convention, but the real hierarchy is the `is_a`/`mixins` graph.

#### attribute(name)

Return this type’s *own* attribute schema named `name` (no inheritance).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)]

#### *property* parents *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

All direct supertype ids (`is_a` then `mixins`).

### *class* creel.EnumDef(name, permissible_values, description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A named, reusable set of permissible values (a constrained value-set).

### *class* creel.Evidence(provenance, grounding=(), confidence=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The full audit record for one element: provenance + grounding + confidence.

#### to_dict()

Serialise the whole record to plain, JSON-ready dicts.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.ExactMatch

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

`score=1.0` iff `actual == expected`; else `0.0`. The auditable default.

### *class* creel.ExtractedEdge(id, type, source, target, attributes=dict(), evidence=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An edge instance produced by an extractor (first-class, with own attributes).

### *class* creel.ExtractedNode(id, type, attributes=dict(), evidence=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A node instance produced by an extractor (id + type label + attributes).

### *class* creel.Extraction(nodes=(), edges=(), notes=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of running one extractor: the nodes and/or edges it found.

#### *property* is_empty *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if the extraction produced no nodes and no edges.

### *class* creel.ExtractionContext(element_id, element_type, sources, spec, cache=NullCache(), services=dict(), config=dict(), element_types=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Everything an extractor needs to do its job for one grammar element.

`element_id` is the taxonomy id being extracted (a node-type or edge-type id);
`element_type` is its typed schema (whose attribute `description``s drive the
schema-as-extractor default). ``services` carries injected dependencies (an LLM
client, an entity resolver, …) so the core never imports a provider SDK.

#### element_types *: [Sequence](https://docs.python.org/3/library/typing.html#typing.Sequence)[[ElementType](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]* *= ()*

The cluster of element types this pass covers (D-OP8). Defaults to just
`(element_type,)`; a cluster extractor reads all of them and emits instances
of each in a single LLM pass. `element_id`/`element_type` are the primary
(first) of the cluster, so single-element extractors are unaffected.

### *class* creel.ExtractionPolicy(max_retries=2, self_consistency_samples=1, review_below=0.5, overrides=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

How the LLM extractor should try, escalate, and flag for review.

* **Parameters:**
  * **max_retries** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – validate-retry attempts for shape/constraint failures.
  * **self_consistency_samples** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – if >1, draw N samples and keep the modal result;
    confidence becomes the agreement fraction (`self_consistency` method).
  * **review_below** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – any element whose confidence score is below this is marked
    `needs_review` (human-in-the-loop gate).
  * **overrides** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`ExtractionPolicy`](_autosummary/creel.policy.html.md#creel.policy.ExtractionPolicy)]) – per element-id or per type-id policies (most specific wins).

#### for_element(element_id, type_id=None)

Resolve the effective policy for an element (element-id → type-id → self).

* **Return type:**
  [`ExtractionPolicy`](_autosummary/creel.policy.html.md#creel.policy.ExtractionPolicy)

### *class* creel.Extractor(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

A strategy that extracts instances of one grammar element from sources.

Any callable `(ExtractionContext) -> Extraction` satisfies this Protocol.

### *class* creel.ExtractorBinding(element_id, strategy=None, config=dict(), extractor=None, elements=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Bind one grammar element (or a cluster) to a strategy or a direct callable.

When `elements` is set, this is a **cluster binding** (D-OP8): the extractor is
invoked **once** for the whole set of element ids (one pass over several coupled
types), rather than once per element. `element_id` is then just a label.

#### build()

Instantiate the bound extractor (direct callable wins over a named strategy).

Raises a binding-level [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError) (naming the element and strategy)
for a malformed config or missing required params, instead of leaking a
`dict`-internals or `__init__` traceback to the caller.

* **Return type:**
  [`Extractor`](_autosummary/creel.html.md#creel.Extractor)

### *class* creel.ExtractorBindings(bindings=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A collection of [`ExtractorBinding`](_autosummary/creel.html.md#creel.ExtractorBinding), looked up by element id.

#### DEFAULT *= '\*'*

element id used for the catch-all / global default binding.

#### for_element(element_id)

Return the binding for `element_id`, else the global default, else `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`ExtractorBinding`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBinding)]

#### *classmethod* from_mapping(mapping)

Build bindings from `{element_id: spec}` where `spec` is flexible.

`spec` may be an [`ExtractorBinding`](_autosummary/creel.html.md#creel.ExtractorBinding), a `(strategy, config)` tuple,
a `{"strategy": ..., "config": ...}` dict, or a bare extractor callable.

* **Return type:**
  [`ExtractorBindings`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBindings)

### *class* creel.Graph

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A labeled property (multi-)graph with stable ids on nodes and edges.

Edge ids are unique across the whole graph (not merely per node pair); this is
what makes the canonical JSON edge-by-id map and per-element provenance possible
(decision D4/D8).

#### add_edge(edge_id, `*`, source, target, type, attributes=None)

Add a typed edge with an explicit, globally-unique id.

Raises `ValueError` if `edge_id` already exists (edge identity is
sacred) or if an endpoint is missing.

* **Return type:**
  [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)

#### add_node(node_id, `*`, types=(), attributes=None)

Add (or merge into) a node. Re-adding an id merges types/attributes.

Merging makes extraction idempotent: the same entity surfaced by two
extractors lands on one node rather than duplicating.

* **Return type:**
  [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)

#### edge(edge_id)

Return the [`Edge`](_autosummary/creel.html.md#creel.Edge) view, or raise `KeyError`.

* **Return type:**
  [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)

#### edges()

Iterate over all edges.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### edges_between(source, target)

Iterate over all (parallel) edges from `source` to `target`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### edges_of_type(type_id)

Iterate over edges of relation type `type_id`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### evidence *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

element id -> evidence record (D8). Populated by
the facade; deliberately NOT part of the canonical JSON (joined on demand).

* **Type:**
  Separable audit sidecar

#### has_edge(edge_id)

True if an edge with this id exists.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### has_node(node_id)

True if a node with this id exists.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### node(node_id)

Return the [`Node`](_autosummary/creel.html.md#creel.Node) view, or raise `KeyError`.

* **Return type:**
  [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)

#### nodes()

Iterate over all nodes.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)]

#### nodes_of_type(type_id)

Iterate over nodes carrying `type_id` as one of their labels.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)]

#### *property* number_of_edges *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Count of edges.

#### *property* number_of_nodes *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Count of nodes.

#### report *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

Free-form run report (e.g. skipped edges, unbound elements) attached by
the facade; also excluded from canonical JSON.

#### to_networkx()

Return a copy of the underlying `networkx.MultiDiGraph`.

* **Return type:**
  `MultiDiGraph`

### *class* creel.GraphMatch(spec=None, attribute_verifiers=dict(), node_weight=1.0, edge_weight=1.0, attr_weight=1.0, threshold=0.8)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Score an `actual` [`Graph`](_autosummary/creel.html.md#creel.Graph) against an `expected` one (partial credit).

### *class* creel.GraphRenderer(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Render an [`AnnotatedGraph`](_autosummary/creel.html.md#creel.AnnotatedGraph) into a [`RenderArtifact`](_autosummary/creel.html.md#creel.RenderArtifact).

#### render(graph, `*`, options=None)

Produce the rendered artifact.

* **Return type:**
  [`RenderArtifact`](_autosummary/creel.render.html.md#creel.render.RenderArtifact)

### *class* creel.GraphSpec(node_types=(), edge_types=(), enums=(), id=None, version='0.1.0', description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A complete graph grammar: node-types, edge-types, and reusable enums.

This is the graph-definition layer (SSOT). It knows nothing about extraction.

#### edge_type(type_id)

Return the edge-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`EdgeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.EdgeType)]

#### element_type(type_id)

Return the node- or edge-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]

#### enum(name)

Return the named enum, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`EnumDef`](_autosummary/creel.spec.model.html.md#creel.spec.model.EnumDef)]

#### is_subtype(type_id, ancestor_id)

True if `type_id` equals or descends from `ancestor_id` (is_a + mixins).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### iter_element_types()

Yield every node-type then every edge-type.

* **Return type:**
  [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]

#### node_type(type_id)

Return the node-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`NodeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.NodeType)]

#### with_(\*\*changes)

Return a copy of this spec with the given top-level fields replaced.

* **Return type:**
  [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)

### *exception* creel.GraphValidationError(issues)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

Raised by [`validate_graph()`](_autosummary/creel.html.md#creel.validate_graph) when `raise_on_error` and issues exist.

### *class* creel.LLMResolver(judge, key='name')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Adjudicate hard pairs with an injected judge `(name_a, name_b) -> bool`.

The judge is injected (testable with a fake; an LLM in production via `creel[llm]`).
Reserve this for pairs the cheap resolvers leave ambiguous — it is the costly tail.

### *class* creel.LLMRubric(criterion, threshold=0.5, reference_free=False, instructions=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Grade `actual` (optionally against `expected`) by a natural-language criterion.

Set `reference_free=True` to grade `actual` against the criterion alone (no
gold value). `threshold` sets the pass bar.

### *class* creel.Node(id, types, attributes=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An immutable view of a graph node: its id, type label(s), and attributes.

### *class* creel.NodeType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False)

Bases: [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)

A node-type (a.k.a. point type). Carries typed attributes and a taxonomy.

### *class* creel.NormalizeResolver(key='name', aliases=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Match by a normalized key attribute (+ an optional alias table). The cheap default.

#### canonical_id(cluster)

A stable id from the normalized key + type.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* creel.NormalizedMatch(casefold=True, strip=True, collapse_ws=True)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Equality after normalising strings (casefold / strip / collapse whitespace).

### *class* creel.NullCache

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The default cache: stores nothing, always misses.

#### get(key)

Always a miss (returns `None`).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### set(key, value)

No-op.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### *class* creel.NumericTolerance(abs_tol=0.0, rel_tol=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Compare numbers within an absolute and/or relative tolerance.

For funding amounts and indicator values on edges — a brittle `==` would
spuriously fail on `1000000` vs `1000000.0` or rounding.

### *class* creel.Provenance(derived_from, generated_by, attributed_to=None, attributed_kind=None, coded_by=None, was_revision_of=None, generated_at=None, version=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Where an element came from (PROV-lite + PAV as plain JSON keys).

`attributed_kind` (`software_agent` | `person`) + `was_revision_of` make
the machine-extracted / manually-coded / human-corrected distinction *derivable*
(decision A5): non-destructive correction records a new provenance pointing at the
superseded one, rather than overwriting.

#### *property* is_corrected *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if this is a person’s revision of an earlier (machine or human) record.

#### *property* is_machine *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if attributed to a software agent and not a human correction.

#### *property* is_manual *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if attributed to a person with no machine antecedent (manual coding).

#### to_dict()

Serialise to a plain dict, omitting unset optional keys.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.RegexEdgeExtractor(pattern, source_id_template, target_id_template, edge_type=None, flags=0, casts=dict(), exclude_groups=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Produce first-class edges from regex matches over text sources.

`source_id_template`/`target_id_template` build the endpoint node ids from
the captured groups (e.g. `"donor:{donor}"`); remaining groups not consumed by
the templates become edge attributes.

### *class* creel.RegexNodeExtractor(pattern, node_type=None, flags=0, id_attribute=None, casts=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Produce nodes from regex matches over text sources.

The named capture groups become the node’s attributes; `id_attribute` (or a
content hash) yields a stable node id; `casts` converts captured strings to
numbers where the grammar expects them.

### *class* creel.RegistryResolver(registry, key='name')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Resolve mentions to canonical ids via an authoritative lookup table (an org registry).

#### canonical_id(cluster)

The registry’s canonical id for the cluster.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* creel.RenderArtifact(content, media_type, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The output of a renderer: content (str/bytes/dict) + its media type.

### *class* creel.Resolver(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Decide whether two nodes denote the same real entity.

#### same(a, b, `*`, context=None)

Return `True` if `a` and `b` are the same entity.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### *class* creel.SchemaConstraint(spec=None, predicate=None, description='schema constraint')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Property-based check with **no expected value** — validates `actual` itself.

Pass either a [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec) (validates a graph against the
grammar) or a `predicate(actual) -> bool` with a `description`.

### *class* creel.Selection(id, source_id, selector)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A reified, shareable selection of a source region (id + a grounding selector).

#### to_dict()

Serialise to a plain dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.SemanticSimilarity(threshold=0.8)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Similarity of free text. Uses an injected `embedder` if available, else a
deterministic lexical fallback (`difflib` ratio) — which is flagged, because
similarity is not equivalence.

### *class* creel.SetMatch(key=None, threshold=1.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Set-based precision/recall/F1 over (canonicalised) collections.

`key` maps each item to a hashable canonical form before comparing (so dicts
or fuzzy items can be aligned). `score` is the F1.

### *class* creel.Source(id, content, kind='text', schema=None, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One input unit: prose, a table, a JSON document, etc.

### *class* creel.SourceBundle(sources=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An addressable, iterable collection of [`Source`](_autosummary/creel.html.md#creel.Source) objects.

#### get(source_id)

Return the source with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)]

#### of_kind(kind)

Iterate over sources whose `kind` equals `kind`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)]

#### texts()

Iterate over text (prose) sources.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)]

### *class* creel.TextPositionSelector(start, end, source_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor by character offsets `[start, end)` within a source.

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.TextQuoteSelector(exact, prefix='', suffix='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor by quoting the exact source text plus a little surrounding context.

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.TraceIndex(graph)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A rebuildable index from source locations to the elements grounded there.

Built from a graph’s evidence sidecar. Keys returned are the evidence keys, i.e.
an element id or an `(element_id, attribute)` pair (per-attribute grounding).

#### elements_at(source_id, offset)

Evidence keys whose text span contains `offset` (stabbing query).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### elements_in_cell(source_id, row, column)

Evidence keys grounded in table cell `(row, column)`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### elements_on_page(source_id, page)

Evidence keys grounded on `page`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### elements_overlapping(source_id, start, end)

Evidence keys whose text span overlaps `[start, end)` (range query).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.ValidationIssue(element, element_id, code, message)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A single grammar-conformance problem found in an instance graph.

### *class* creel.Verdict(score, passed, reason='', details=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of a verification: a normalised score plus an audit trail.

#### to_dict()

Serialise to a plain dict (reasons retained for audit).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.VerificationContext(element_type=None, spec=None, services=dict(), config=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Optional context a verifier may consult (element schema, services, config).

`services` carries injected dependencies such as an LLM `"judge"` (which
must differ from the extractor model — D9) or an `"embedder"` for semantic
similarity. `element_type`/`spec` let a verifier read the schema (e.g. to
seed an `llm_rubric` from a `description`).

### *class* creel.Verifier(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

A strategy that scores an `actual` value against an `expected` one.

### creel.attribute_evidence(graph, element_id, attribute)

Return the per-attribute evidence for `(element_id, attribute)`, or the
element-level evidence as a fallback, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence)]

### creel.available_extractors()

Return the sorted names of all registered extractors (incl. entry points).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### creel.available_verifiers()

Return the sorted names of all registered verifiers (incl. entry points).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### creel.build_verifier(name, \*\*config)

Instantiate the named verifier with its `config`.

* **Return type:**
  [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)

### creel.coerce_sources(sources)

Normalise a flexible `sources` argument into a [`SourceBundle`](_autosummary/creel.html.md#creel.SourceBundle).

Accepts a bare string (→ one `text` source with id `"source"`), a single
[`Source`](_autosummary/creel.html.md#creel.Source), an existing [`SourceBundle`](_autosummary/creel.html.md#creel.SourceBundle), an iterable of sources, or a
`{id: content_or_source}` mapping.

* **Return type:**
  [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle)

### creel.effective_attributes(spec, type_id)

Resolve the full attribute set for a type, including inherited attributes.

Walks `is_a` then `mixins` (depth-first), with a subtype’s own attributes
overriding inherited ones of the same name. Returns an insertion-ordered dict
keyed by attribute name. Unknown `type_id` yields an empty dict. On a cycle of
types, one that is met again among its own descendants adds nothing.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)]

### creel.evaluate_case(case)

Extract `case.sources` and score the result against `case.expected_graph`.

* **Return type:**
  [`CaseResult`](_autosummary/creel.evaluation.html.md#creel.evaluation.CaseResult)

### creel.evaluate_corpus(cases)

Evaluate every case and aggregate the results.

* **Return type:**
  [`CorpusResult`](_autosummary/creel.evaluation.html.md#creel.evaluation.CorpusResult)

### creel.extract(sources, graph_spec, extractors=None, `*`, cache=None, services=None, on_missing_binding='schema_as_extractor', schema_as_extractor=None, resolve=None)

Read `sources`, populate the graph described by `graph_spec`, return it.

Args (beyond the 3rd, keyword-only):
: cache: a [`Cache`](_autosummary/creel.html.md#creel.Cache) for expensive extractor calls.
  services: injected dependencies (e.g. an LLM client under key `"llm"`).
  on_missing_binding: what to do for grammar elements with no extractor —
  <br/>
  > `"schema_as_extractor"` (use the `schema_as_extractor` factory if
  > available, else skip), `"skip"`, or `"error"`.
  <br/>
  schema_as_extractor: factory `(element_type, spec) -> Extractor` used for
  : unbound elements (provided by the LLM strategy layer; `None` here).
  <br/>
  resolve: an optional [`Resolver`](_autosummary/creel.resolve.html.md#creel.resolve.Resolver). If given, run entity
  : resolution (merge same-entity nodes + remap edges) as a post-extraction
    pass — required for messy multi-source corpora (decision #14).

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)
* **Returns:**
  A [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph) (the SSOT). `graph.evidence` maps
  element id → evidence record; `graph.report` holds run diagnostics.

### creel.from_canonical_dict(data, `*`, validate=True)

Rebuild a [`Graph`](_autosummary/creel.html.md#creel.Graph) from a canonical dict.

With `validate=True` (default) the document is checked against
`CANONICAL_GRAPH_SCHEMA` before loading, so malformed input fails fast
with a clear error rather than a confusing `KeyError` mid-build.

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.from_canonical_json(text, `*`, validate=True)

Parse canonical JSON `text` into a [`Graph`](_autosummary/creel.html.md#creel.Graph) (see [`from_canonical_dict()`](_autosummary/creel.html.md#creel.from_canonical_dict)).

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.ingest(path, `*`, source_id=None, loader=None)

Load the file at `path` into a [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source).

The loader is chosen by file extension unless one is passed explicitly. The
`source_id` defaults to the file stem (so a binding can reference it by name).

* **Return type:**
  [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)

### creel.ingest_paths(paths)

Load several files into one [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle).

* **Return type:**
  [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle)

### creel.normalize_entity(text)

Normalize an entity mention for matching: casefold, strip punctuation/legal/honorific.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.reanchor(selector, text, `*`, hint=None, fuzzy=True)

Re-locate a `TextQuoteSelector` in (possibly changed) `text`.

Strategy (Hypothes.is-style): exact match → disambiguate multiple hits by
prefix/suffix context (and `hint` position) → bounded fuzzy fallback. Returns the
`(start, end)` of the relocated quote, or `None` if it can’t be found. A caller
that resolves only via the fuzzy path should downgrade the element to needs-review.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]]

### creel.register_extractor(name)

Decorator registering an extractor *factory* under `name`.

The decorated object is a factory `(**config) -> Extractor`. A plain extractor
callable can be registered by wrapping it in a factory that ignores config.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Extractor`](_autosummary/creel.html.md#creel.Extractor)]], [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Extractor`](_autosummary/creel.html.md#creel.Extractor)]]

### creel.register_verifier(name)

Decorator registering a verifier *factory* under `name`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]], [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]]

### creel.reify(graph, edge_type, `*`, node_type=None, subject_edge_type=None, object_edge_type=None)

Return a new graph with every `edge_type` edge promoted to a node.

Each promoted edge becomes a node (id = the edge’s id, type `node_type`,
carrying the edge’s attributes), with `source ──subject──▶ node ──object──▶ target`
connector edges. All other nodes/edges (and the evidence sidecar) pass through
unchanged. Other edge-types are untouched, so this is a per-edge-type toggle.

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.resolve_graph(graph, resolver, `*`, context=None)

Return a new graph with same-entity nodes merged and edges remapped.

Blocking (by node type-tuple) → matching (`resolver.same`) → merging (union-find;
one canonical node per cluster, attributes first-wins) → edge remap. The original
graph is untouched; the result’s `report["merges"]` lists each merge.

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.schema_description_verifier(element_type, `*`, threshold=0.5)

Build the default `llm_rubric` for an element, seeded from its `description`.

This is the schema-as-verifier default: the same `description` that drives the
schema-as-extractor also becomes the grading criterion.

* **Return type:**
  [`LLMRubric`](_autosummary/creel.verify.rubric.html.md#creel.verify.rubric.LLMRubric)

### creel.set_attribute_evidence(graph, element_id, attribute, evidence)

Attach an evidence record to a specific attribute value (key `(id, attribute)`).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### creel.to_canonical_dict(graph, `*`, spec=None)

Build the canonical dict for `graph` (edges id-sorted; ready to serialise).

If `spec` is given, a lightweight `{"id", "version"}` reference is recorded
so a reader knows which grammar the instance claims to conform to.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.to_canonical_json(graph, `*`, spec=None, indent=2)

Serialise `graph` to canonical JSON text — deterministic and git-diffable.

Keys are sorted and edge arrays are id-sorted, so the same graph always yields
byte-identical output regardless of insertion order.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.to_cypher(graph)

Return `(statement, params)` pairs to load the graph into Neo4j safely.

Relationship *types* cannot be parameterized in Cypher, so a generic `:REL` is
used with a `type` property. Bind `params` via the driver — never interpolate.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]

### creel.to_cytoscape(graph)

Project to Cytoscape.js `elements` (the reference interactive-view shape).

Node `data` is near-isomorphic to the canonical node object, which is why
Cytoscape is the natural default interactive view (decision D15).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.to_dot(graph, `*`, label_attr=None)

Render the graph as Graphviz DOT (a directed multigraph).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.to_embedding_records(graph)

RAG-readiness: one `{"id","kind","type","text"}` record per element (EPIC 8.1).

`text` is a compact natural-language rendering of the element (type + attributes;
for edges, the relation and its endpoints) suitable for embedding into a vector
index, so the extracted graph flows into graph+vector RAG without coupling.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### creel.to_graphml(graph)

Emit GraphML XML (string attributes; one `<key>` per attribute, id-sorted).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.to_jgf(graph)

Project to JSON Graph Format (v2-style: nodes as an id→object map).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.to_mermaid(graph, `*`, label_attr=None)

Render the graph as a Mermaid `flowchart` (ids aliased to be Mermaid-safe).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.to_node_edge_records(graph)

Flatten the graph to `{"nodes": [...], "edges": [...]}` of plain records.

Each node record is `{"id", "types", **attributes}`; each edge record is
`{"id", "type", "source", "target", **attributes}`. Ideal input for a
DataFrame, a table renderer, or a CSV export.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]

### creel.to_table(graph, type_id)

Rows for a single node-type *or* edge-type — one record per element.

Returns node rows if `type_id` is a node-type present in the graph, else edge
rows for that edge-type (else an empty list).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### creel.to_turtle(graph, `*`, base='https://creel.dev/ns/')

Emit RDF-star Turtle; edge attributes annotate quoted triples `<< s p o >>`.

This is the lossless LPG↔RDF-star export (report R01). Caveat: parallel edges of
the same `(source, type, target)` annotate the same quoted triple — distinguish
them downstream by also reifying on the edge id if needed.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.unreify(graph, edge_type, `*`, node_type=None, subject_edge_type=None, object_edge_type=None)

Invert [`reify()`](_autosummary/creel.html.md#creel.reify): collapse well-formed relation-nodes back into edges.

Only nodes of `node_type` that carry **both** a subject and object connector are
collapsed, and only *their* connector edges are removed — so foreign edges that
merely share the connector type, and incomplete/hand-authored nodes of the same
type, are preserved (the toggle is safe on partial/foreign input).

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.validate_canonical(data)

Validate a canonical document against the format schema.

Raises `jsonschema.ValidationError` if `data` is not a well-formed canonical
graph document.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### creel.validate_graph(graph, spec, `*`, raise_on_error=False)

Return the list of grammar-conformance issues for `graph` under `spec`.

With `raise_on_error=True`, raises [`GraphValidationError`](_autosummary/creel.html.md#creel.GraphValidationError) if any issue
is found instead of returning the list.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)]

### creel.verify_anchor(selector, text)

True if the selector’s `exact` quote still occurs verbatim in `text`.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### Modules

| [`annotate`](_autosummary/creel.annotate.html.md#module-creel.annotate)     | Annotations — the standoff overlay for machine insight AND human coding (D-OP9 / A2).    |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`bindings`](_autosummary/creel.bindings.html.md#module-creel.bindings)     | The extraction-metadata layer: which strategy populates each grammar element.            |
| [`evaluation`](_autosummary/creel.evaluation.html.md#module-creel.evaluation) | The evaluation runner — score an extraction corpus with pluggable verifiers.             |
| [`evidence`](_autosummary/creel.evidence.html.md#module-creel.evidence)     | Evidence — the separable per-element audit record (provenance + grounding + confidence). |
| [`export`](_autosummary/creel.export.html.md#module-creel.export)         | Export adapters — interchange formats for the canonical graph (EPIC 3.4 / 8.4).          |
| [`facade`](_autosummary/creel.facade.html.md#module-creel.facade)         | The facade: `extract(sources, graph_spec, extractors) -> graph`.                         |
| [`graph`](_autosummary/creel.graph.html.md#module-creel.graph)           | creel graph layer: the in-memory LPG and its canonical JSON serialisation.               |
| [`join`](_autosummary/creel.join.html.md#module-creel.join)             | Join the grammar and the extraction-metadata layers into a runnable plan.                |
| [`policy`](_autosummary/creel.policy.html.md#module-creel.policy)         | ExtractionPolicy — the operational policy layer for LLM extraction (decision #13).       |
| [`render`](_autosummary/creel.render.html.md#module-creel.render)         | The renderer contract — the three-layer annotated-graph renderers consume (D15).         |
| [`resolve`](_autosummary/creel.resolve.html.md#module-creel.resolve)       | Entity resolution — merge nodes that name the same real entity (decision #14 / D-OP8).   |
| [`sources`](_autosummary/creel.sources.html.md#module-creel.sources)       | Sources — the heterogeneous inputs creel reads.                                          |
| [`spec`](_autosummary/creel.spec.html.md#module-creel.spec)             | creel grammar layer: declare *what* graph to extract, and validate instances.            |
| [`temporal`](_autosummary/creel.temporal.html.md#module-creel.temporal)     | Reserved temporal vocabulary (decision #15 / D-OP9 — reserved, not yet enforced).        |
| [`trace`](_autosummary/creel.trace.html.md#module-creel.trace)           | Bidirectional source↔graph traceability (ADR D-OP9 — A1, A3, A4).                        |
| [`verify`](_autosummary/creel.verify.html.md#module-creel.verify)         | creel evaluation layer: pluggable verifiers (not hardcoded equality).                    |
| [`view`](_autosummary/creel.view.html.md#module-creel.view)             | Projections of the graph into views — "one model, many views" (decision D15).            |


# _autosummary/creel.annotate.html.md

# creel.annotate

Annotations — the standoff overlay for machine insight AND human coding (D-OP9 / A2).

A single [`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation) record serves both directions of authorship: an LLM/
analysis laying an insight over the graph (decision D15) and a human highlighting a
source passage and linking it to a node/edge/category (the manual-“coding” workflow).
They differ only by `motivation` + the provenance agent `kind` — never two
schemas. The overlay is standoff (kept separate from the graph; joined by target).

A [`Selection`](_autosummary/creel.annotate.html.md#creel.annotate.Selection) reifies a region of a source (id + selector) so several
annotations can share one highlighted span. Targets may be a graph element id, an
`(element_id, attribute)` pair (per-attribute, A1), or a [`Selection`](_autosummary/creel.annotate.html.md#creel.annotate.Selection).

### Classes

| [`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation)(id, target, body[, motivation, ...])   | A standoff annotation linking a `target` to a `body` with a `motivation`.      |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`Selection`](_autosummary/creel.annotate.html.md#creel.annotate.Selection)(id, source_id, selector)                | A reified, shareable selection of a source region (id + a grounding selector). |

### *class* creel.annotate.Annotation(id, target, body, motivation='commenting', provenance=None, confidence=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A standoff annotation linking a `target` to a `body` with a `motivation`.

`target`: an element id (str), an `(element_id, attribute)` tuple, or a
[`Selection`](_autosummary/creel.annotate.html.md#creel.annotate.Selection) (a source span). `body`: a graph-element/category ref (str),
a free-text comment, or any structured insight. `provenance`/`confidence` reuse
the evidence vocabulary; `provenance.attributed_kind` distinguishes a
`software_agent` annotation (machine insight) from a `person` one (human coding).

#### target_element_id()

The graph element id this annotation targets, if any (else `None`).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### to_dict()

Serialise to a plain, JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.annotate.Selection(id, source_id, selector)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A reified, shareable selection of a source region (id + a grounding selector).

#### to_dict()

Serialise to a plain dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/creel.bindings.html.md

# creel.bindings

The extraction-metadata layer: which strategy populates each grammar element.

Per decision D7 this is physically separate from the grammar (`GraphSpec`)
and joined to it on demand ([`creel.join.join()`](_autosummary/creel.join.html.md#creel.join.join)). A binding pairs a taxonomy
element id with either a registered strategy name + pure-data config, or a direct
extractor callable. Keeping this separate means the same grammar can be paired with
different extraction strategies for different source sets — reuse by join, not by
duplication.

Resolution is by a default chain (element-specific → type-default → global
default); unresolved elements fall back to schema-as-extractor at join time.

### Functions

| [`coerce_bindings`](_autosummary/creel.bindings.html.md#creel.bindings.coerce_bindings)(extractors)   | Normalise the facade's `extractors` argument into [`ExtractorBindings`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBindings).   |
|--------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|

### Classes

| [`ExtractorBinding`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBinding)(element_id[, strategy, ...])   | Bind one grammar element (or a cluster) to a strategy or a direct callable.                                 |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
| [`ExtractorBindings`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBindings)([bindings])                   | A collection of [`ExtractorBinding`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBinding), looked up by element id. |

### *class* creel.bindings.ExtractorBinding(element_id, strategy=None, config=dict(), extractor=None, elements=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Bind one grammar element (or a cluster) to a strategy or a direct callable.

When `elements` is set, this is a **cluster binding** (D-OP8): the extractor is
invoked **once** for the whole set of element ids (one pass over several coupled
types), rather than once per element. `element_id` is then just a label.

#### build()

Instantiate the bound extractor (direct callable wins over a named strategy).

Raises a binding-level [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError) (naming the element and strategy)
for a malformed config or missing required params, instead of leaking a
`dict`-internals or `__init__` traceback to the caller.

* **Return type:**
  [`Extractor`](_autosummary/creel.html.md#creel.Extractor)

### *class* creel.bindings.ExtractorBindings(bindings=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A collection of [`ExtractorBinding`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBinding), looked up by element id.

#### DEFAULT *= '\*'*

element id used for the catch-all / global default binding.

#### for_element(element_id)

Return the binding for `element_id`, else the global default, else `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`ExtractorBinding`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBinding)]

#### *classmethod* from_mapping(mapping)

Build bindings from `{element_id: spec}` where `spec` is flexible.

`spec` may be an [`ExtractorBinding`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBinding), a `(strategy, config)` tuple,
a `{"strategy": ..., "config": ...}` dict, or a bare extractor callable.

* **Return type:**
  [`ExtractorBindings`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBindings)

### creel.bindings.coerce_bindings(extractors)

Normalise the facade’s `extractors` argument into [`ExtractorBindings`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBindings).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`ExtractorBindings`](_autosummary/creel.bindings.html.md#creel.bindings.ExtractorBindings)]


# _autosummary/creel.evaluation.html.md

# creel.evaluation

The evaluation runner — score an extraction corpus with pluggable verifiers.

A corpus case is `{sources, spec, bindings, expected_graph, verifier_overrides?}`
(decision D9). The runner extracts the actual graph and scores it against the
expected one — by default with [`GraphMatch`](_autosummary/creel.verify.graph_match.html.md#creel.verify.graph_match.GraphMatch)
(decomposable partial credit), or with a caller-supplied verifier. Per-attribute
verifiers attach by `(type, attribute)` so most cases need zero per-item config.

This is deliberately thin (decision D11): a function over cases, not a framework.
Roll-ups (per-graph node/edge/attribute scores) come straight from the verdict
`details`; a richer per-type breakdown can be layered on without changing the
contract.

### Functions

| [`evaluate_case`](_autosummary/creel.evaluation.html.md#creel.evaluation.evaluate_case)(case)    | Extract `case.sources` and score the result against `case.expected_graph`.   |
|-------------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`evaluate_corpus`](_autosummary/creel.evaluation.html.md#creel.evaluation.evaluate_corpus)(cases) | Evaluate every case and aggregate the results.                               |

### Classes

| [`CaseResult`](_autosummary/creel.evaluation.html.md#creel.evaluation.CaseResult)(name, verdict, actual_graph)        | The outcome of evaluating one case: the verdict + the produced graph.   |
|-------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`CorpusCase`](_autosummary/creel.evaluation.html.md#creel.evaluation.CorpusCase)(name, sources, spec, bindings, ...) | One evaluation item: inputs + how to extract + the expected graph.      |
| [`CorpusResult`](_autosummary/creel.evaluation.html.md#creel.evaluation.CorpusResult)(cases)                            | Aggregate outcome over a corpus.                                        |

### *class* creel.evaluation.CaseResult(name, verdict, actual_graph)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of evaluating one case: the verdict + the produced graph.

#### *property* passed *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the case met its verifier’s threshold.

#### *property* score *: [float](https://docs.python.org/3/builtins/functions.html#float)*

The case’s normalised score in `[0, 1]`.

### *class* creel.evaluation.CorpusCase(name, sources, spec, bindings, expected_graph, verifier=None, attribute_verifiers=dict(), services=dict(), on_missing_binding='skip')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One evaluation item: inputs + how to extract + the expected graph.

### *class* creel.evaluation.CorpusResult(cases)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Aggregate outcome over a corpus.

#### *property* mean_score *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Mean case score (`1.0` for an empty corpus).

#### *property* pass_rate *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Fraction of cases that passed.

#### summary()

A compact, JSON-ready summary (mean score, pass rate, per-case scores).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.evaluation.evaluate_case(case)

Extract `case.sources` and score the result against `case.expected_graph`.

* **Return type:**
  [`CaseResult`](_autosummary/creel.evaluation.html.md#creel.evaluation.CaseResult)

### creel.evaluation.evaluate_corpus(cases)

Evaluate every case and aggregate the results.

* **Return type:**
  [`CorpusResult`](_autosummary/creel.evaluation.html.md#creel.evaluation.CorpusResult)


# _autosummary/creel.evidence.html.md

# creel.evidence

Evidence — the separable per-element audit record (provenance + grounding + confidence).

Per decision D8, auditability is structural: every extracted node, edge, and value
can carry a small [`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence) record answering three orthogonal questions —
*where from* (provenance), *where exactly* (grounding selectors), and *how sure*
(method-tagged confidence). The record is kept physically separable from the graph
definition (a sidecar keyed by element id) but joinable on demand.

The vocabulary deliberately uses the lightweight cores of W3C PROV / PAV and the
W3C Web Annotation Model as plain JSON (progressive disclosure), so a full
RDF/PROV-O export remains possible later without imposing it now.

### Module Attributes

| [`SOFTWARE_AGENT`](_autosummary/creel.evidence.html.md#creel.evidence.SOFTWARE_AGENT)   | agent kinds for `Provenance.attributed_kind` (A5) — derive machine vs manual.   |
|-------------------------------------------------------------------|---------------------------------------------------------------------------------|

### Functions

| [`deterministic_evidence`](_autosummary/creel.evidence.html.md#creel.evidence.deterministic_evidence)(\*, source_id, ...[, ...])   | Build an [`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence) record for a deterministic extraction (confidence 1.0).   |
|------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|

### Classes

| [`BoundingBoxSelector`](_autosummary/creel.evidence.html.md#creel.evidence.BoundingBoxSelector)(source_id, page, bbox[, ...])   | Anchor a value to a bounding box on a page (visual grounding for PDF/images).   |
|------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`CellSelector`](_autosummary/creel.evidence.html.md#creel.evidence.CellSelector)(source_id, row, column)                | Anchor a value to a table cell (row index + column key).                        |
| [`Confidence`](_autosummary/creel.evidence.html.md#creel.evidence.Confidence)(method, score[, verified, ...])          | How sure we are, tagged with the *method* (scores are not cross-comparable).    |
| [`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence)(provenance[, grounding, confidence])       | The full audit record for one element: provenance + grounding + confidence.     |
| [`JsonPathSelector`](_autosummary/creel.evidence.html.md#creel.evidence.JsonPathSelector)(expression[, source_id])           | Anchor a value to a JSON location via a JMESPath/JSONPath-style expression.     |
| [`PageSelector`](_autosummary/creel.evidence.html.md#creel.evidence.PageSelector)(source_id, page)                       | Anchor a value to a page (coarsest locator for PDF/scanned sources).            |
| [`Provenance`](_autosummary/creel.evidence.html.md#creel.evidence.Provenance)(derived_from, generated_by[, ...])       | Where an element came from (PROV-lite + PAV as plain JSON keys).                |
| [`TextPositionSelector`](_autosummary/creel.evidence.html.md#creel.evidence.TextPositionSelector)(start, end[, source_id])       | Anchor by character offsets `[start, end)` within a source.                     |
| [`TextQuoteSelector`](_autosummary/creel.evidence.html.md#creel.evidence.TextQuoteSelector)(exact[, prefix, suffix])          | Anchor by quoting the exact source text plus a little surrounding context.      |

### *class* creel.evidence.BoundingBoxSelector(source_id, page, bbox, normalized=True)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor a value to a bounding box on a page (visual grounding for PDF/images).

Coordinates are `[x0, y0, x1, y1]`; `normalized` indicates 0..1 fractions of
the page (recommended, since rasterisation DPI varies) vs absolute pixels.

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.CellSelector(source_id, row, column)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor a value to a table cell (row index + column key).

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.Confidence(method, score, verified=None, review_status='auto')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

How sure we are, tagged with the *method* (scores are not cross-comparable).

#### to_dict()

Serialise to a plain dict, omitting an unset `verified` flag.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.Evidence(provenance, grounding=(), confidence=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The full audit record for one element: provenance + grounding + confidence.

#### to_dict()

Serialise the whole record to plain, JSON-ready dicts.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.JsonPathSelector(expression, source_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor a value to a JSON location via a JMESPath/JSONPath-style expression.

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.PageSelector(source_id, page)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor a value to a page (coarsest locator for PDF/scanned sources).

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.Provenance(derived_from, generated_by, attributed_to=None, attributed_kind=None, coded_by=None, was_revision_of=None, generated_at=None, version=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Where an element came from (PROV-lite + PAV as plain JSON keys).

`attributed_kind` (`software_agent` | `person`) + `was_revision_of` make
the machine-extracted / manually-coded / human-corrected distinction *derivable*
(decision A5): non-destructive correction records a new provenance pointing at the
superseded one, rather than overwriting.

#### *property* is_corrected *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if this is a person’s revision of an earlier (machine or human) record.

#### *property* is_machine *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if attributed to a software agent and not a human correction.

#### *property* is_manual *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True if attributed to a person with no machine antecedent (manual coding).

#### to_dict()

Serialise to a plain dict, omitting unset optional keys.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.evidence.SOFTWARE_AGENT *= 'software_agent'*

agent kinds for `Provenance.attributed_kind` (A5) — derive machine vs manual.

### *class* creel.evidence.TextPositionSelector(start, end, source_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor by character offsets `[start, end)` within a source.

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.evidence.TextQuoteSelector(exact, prefix='', suffix='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Anchor by quoting the exact source text plus a little surrounding context.

#### to_dict()

Serialise to a plain dict with a `type` discriminator.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.evidence.deterministic_evidence(`*`, source_id, generated_by, grounding=())

Build an [`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence) record for a deterministic extraction (confidence 1.0).

* **Return type:**
  [`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence)


# _autosummary/creel.export.html.md

# creel.export

Export adapters — interchange formats for the canonical graph (EPIC 3.4 / 8.4).

Deterministic, **dependency-free** emitters that let the extracted graph flow into the
wider ecosystem without coupling the core to any DB/library (decision D2/D10):

- [`to_jgf()`](_autosummary/creel.export.html.md#creel.export.to_jgf) — JSON Graph Format (the de-facto JSON interchange).
- [`to_graphml()`](_autosummary/creel.export.html.md#creel.export.to_graphml) — GraphML (XML; Gephi/yEd/NetworkX).
- [`to_cypher()`](_autosummary/creel.export.html.md#creel.export.to_cypher) — **parameterized** Cypher statements as *data* (never string
  interpolation — injection-safe; bind the params with a Neo4j driver).
- [`to_turtle()`](_autosummary/creel.export.html.md#creel.export.to_turtle) — RDF-star Turtle; attributes-on-edges become annotations on
  quoted triples (`<< s p o >>`), the lossless LPG↔RDF-star mapping (report R01).

All outputs are id-sorted → stable and git-diffable.

### Functions

| [`to_jgf`](_autosummary/creel.export.html.md#creel.export.to_jgf)(graph)                | Project to JSON Graph Format (v2-style: nodes as an id→object map).          |
|-------------------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`to_graphml`](_autosummary/creel.export.html.md#creel.export.to_graphml)(graph)            | Emit GraphML XML (string attributes; one `<key>` per attribute, id-sorted).  |
| [`to_cypher`](_autosummary/creel.export.html.md#creel.export.to_cypher)(graph)             | Return `(statement, params)` pairs to load the graph into Neo4j safely.      |
| [`to_turtle`](_autosummary/creel.export.html.md#creel.export.to_turtle)(graph, \*[, base]) | Emit RDF-star Turtle; edge attributes annotate quoted triples `<< s p o >>`. |

### creel.export.to_cypher(graph)

Return `(statement, params)` pairs to load the graph into Neo4j safely.

Relationship *types* cannot be parameterized in Cypher, so a generic `:REL` is
used with a `type` property. Bind `params` via the driver — never interpolate.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]

### creel.export.to_graphml(graph)

Emit GraphML XML (string attributes; one `<key>` per attribute, id-sorted).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.export.to_jgf(graph)

Project to JSON Graph Format (v2-style: nodes as an id→object map).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.export.to_turtle(graph, `*`, base='https://creel.dev/ns/')

Emit RDF-star Turtle; edge attributes annotate quoted triples `<< s p o >>`.

This is the lossless LPG↔RDF-star export (report R01). Caveat: parallel edges of
the same `(source, type, target)` annotate the same quoted triple — distinguish
them downstream by also reifying on the edge id if needed.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### Modules

| [`to_lacing`](_autosummary/creel.export.to_lacing.html.md#module-creel.export.to_lacing)   | creel → lacing: carry a creel annotation into lacing's envelope, source link intact.   |
|--------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|


# _autosummary/creel.export.to_lacing.html.md

# creel.export.to_lacing

creel → lacing: carry a creel annotation into lacing’s envelope, source link intact.

A [`creel.annotate.Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation) knows where a fact came from: its `target` can be
a [`Selection`](_autosummary/creel.annotate.html.md#creel.annotate.Selection) (a source region plus a grounding selector) and its
`provenance` says whether a model or a person made it. lacing’s
`lacing.Annotation` is what decks, videos and reports render, but lacing has no
source selector of its own (its `Reference` is media, node or annotation). This
adapter is the bridge thorwhalen/loomun#35 and its ADR-0012 call for: one function
that maps the envelope and the provenance, and keeps the whole creel record in the
body, so a rendered fact can always drill back to its source.

```pycon
>>> from creel.annotate import Annotation, Selection
>>> from creel.evidence import Provenance, TextQuoteSelector, SOFTWARE_AGENT
>>> sel = Selection("s1", "report.pdf", TextQuoteSelector(exact="revenue grew 12%"))
>>> note = Annotation(
...     "a1", sel, "fact:revenue-growth", motivation="identifying",
...     provenance=Provenance("report.pdf", "llm:extract", attributed_to="model-x",
...                           attributed_kind=SOFTWARE_AGENT),
... )
>>> ann = to_lacing_annotation(note)
>>> source_selection(ann)["source"]
'report.pdf'
```

Needs lacing: `pip install creel[lacing]`. Nothing here is imported until called.

### Module Attributes

| [`CREEL_BODY_SCHEMA_URI`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.CREEL_BODY_SCHEMA_URI)   | The lacing `body_schema_uri` under which a creel annotation travels.       |
|--------------------------------------------------------------------------|----------------------------------------------------------------------------|
| [`DEFAULT_TIER`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.DEFAULT_TIER)            | Default lacing tier for exported creel annotations.                        |
| [`CREEL_ID_NAMESPACE`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.CREEL_ID_NAMESPACE)      | The `uuid5` namespace that turns a creel annotation id into a lacing UUID. |
| [`ACTIVITY_BY_KIND`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.ACTIVITY_BY_KIND)        | a model's output is inferred, a person's coding is authored.               |
| [`SOURCE_PATH_PREFIX`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.SOURCE_PATH_PREFIX)      | The path prefix of the `NodeRef` built for each kind of creel target.      |

### Functions

| [`lacing_id`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.lacing_id)(creel_id, \*[, namespace])              | The lacing UUID for a creel annotation id: stable across exports.                                         |
|----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| [`node_path`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.node_path)(target)                                 | The `NodeRef.scene_path` that stands for a creel `target`.                                                |
| [`register_creel_body_schema`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.register_creel_body_schema)()                      | Register [`CREEL_BODY_SCHEMA_URI`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.CREEL_BODY_SCHEMA_URI) with lacing (idempotent). |
| [`source_selection`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.source_selection)(lacing_annotation)               | The source region a lacing annotation made by this adapter points at, if any.                             |
| [`to_lacing_annotation`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.to_lacing_annotation)(annotation, \*[, tier, ...]) | A `lacing.Annotation` carrying *annotation*, source link intact.                                          |

### creel.export.to_lacing.ACTIVITY_BY_KIND *= {'person': 'create', 'software_agent': 'infer'}*

a model’s output is
inferred, a person’s coding is authored. Unknown kinds read as imported, and a
software agent whose confidence method is deterministic derived, not inferred.

* **Type:**
  `Provenance.activity` by creel `attributed_kind`

### creel.export.to_lacing.CREEL_BODY_SCHEMA_URI *= 'annot://schema/creel-annotation/v1'*

The lacing `body_schema_uri` under which a creel annotation travels. The body is
[`creel.annotate.Annotation.to_dict()`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation.to_dict), unchanged.

### creel.export.to_lacing.CREEL_ID_NAMESPACE *= UUID('9d6c3f0e-5b6a-5c1e-9a4e-6372656c0001')*

The `uuid5` namespace that turns a creel annotation id into a lacing UUID.
Fixed, so exporting the same annotation twice gives the same lacing id.

### creel.export.to_lacing.DEFAULT_TIER *= 'creel'*

Default lacing tier for exported creel annotations.

### creel.export.to_lacing.SOURCE_PATH_PREFIX *= 'creel/source'*

The path prefix of the `NodeRef` built for each kind of creel target.

### creel.export.to_lacing.lacing_id(creel_id, `*`, namespace=UUID('9d6c3f0e-5b6a-5c1e-9a4e-6372656c0001'))

The lacing UUID for a creel annotation id: stable across exports.

```pycon
>>> lacing_id("a1") == lacing_id("a1") != lacing_id("a2")
True
```

* **Return type:**
  [`UUID`](https://docs.python.org/3/library/uuid.html#uuid.UUID)

### creel.export.to_lacing.node_path(target)

The `NodeRef.scene_path` that stands for a creel `target`.

A source selection points at its source, a graph element at the element, and an
`(element_id, attribute)` pair at that attribute of the element. The precise
region (the selector) is in the body: see [`source_selection()`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.source_selection).

A `/` or `%` inside an id is percent-escaped, so `("a", "b")` and
`"a/b"` never share a path.

```pycon
>>> node_path("n1"), node_path(("n1", "name")), node_path("a/b")
('creel/element/n1', 'creel/element/n1/name', 'creel/element/a%2Fb')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.export.to_lacing.register_creel_body_schema()

Register [`CREEL_BODY_SCHEMA_URI`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.CREEL_BODY_SCHEMA_URI) with lacing (idempotent).

Called by [`to_lacing_annotation()`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.to_lacing_annotation), so lacing can validate the body.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### creel.export.to_lacing.source_selection(lacing_annotation)

The source region a lacing annotation made by this adapter points at, if any.

The drill-in: `{"id", "source", "selector"}` as
[`creel.annotate.Selection.to_dict()`](_autosummary/creel.annotate.html.md#creel.annotate.Selection.to_dict) wrote it, or `None` when the creel
target was a graph element rather than a source region.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### creel.export.to_lacing.to_lacing_annotation(annotation, `*`, tier='creel', reference=None, attributed_to=None, generated_by=None, namespace=UUID('9d6c3f0e-5b6a-5c1e-9a4e-6372656c0001'))

A `lacing.Annotation` carrying *annotation*, source link intact.

* **Parameters:**
  * **annotation** ([`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation)) – The creel annotation.
  * **tier** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – The lacing tier it goes in.
  * **reference** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation)], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – What it annotates in lacing: a lacing `Reference`, or a function
    of the creel annotation that returns one. Default: a `NodeRef` at
    [`node_path()`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.node_path), a point at time 0 (a document region has no time).
  * **attributed_to** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – Who is responsible, when the creel provenance does not say.
    Required in that case: lacing records a responsible party on everything.
  * **generated_by** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – lacing’s `was_generated_by`. Default:
    `adapter:creel@<creel version>`, as lacing’s own loaders stamp what they
    import; the creel extractor id stays in the body’s provenance.
  * **namespace** ([`UUID`](https://docs.python.org/3/library/uuid.html#uuid.UUID)) – The `uuid5` namespace of the lacing ids. creel ids are chosen
    per corpus, and lacing ids are unique across a whole store, so give each
    corpus its own namespace (`uuid.uuid5(CREEL_ID_NAMESPACE, corpus)`)
    when several share one lacing store.

The lacing id is [`lacing_id()`](_autosummary/creel.export.to_lacing.html.md#creel.export.to_lacing.lacing_id) of the creel id in *namespace*, so
re-exporting is idempotent. `was_derived_from` holds the lacing id of the record a creel
revision supersedes (`was_revision_of`). The body is the full creel record.


# _autosummary/creel.facade.html.md

# creel.facade

The facade: `extract(sources, graph_spec, extractors) -> graph`.

This is creel’s single public entry point and the embodiment of the whole package
(decisions D5/D7/D11). It:

1. normalises the flexible `sources` and `extractors` arguments;
2. equijoins the grammar with the extractor bindings into a runnable plan;
3. maps each resolved extractor over the sources (embarrassingly parallel in
   principle; run sequentially here for determinism and simplicity);
4. assembles the results into a Labeled Property Graph — nodes first, then the
   edges that reference them (by node id, or by name in what a language model wrote)
   — attaching each element’s evidence to the separable audit sidecar;
5. returns the graph (the single source of truth), with `graph.evidence` and
   `graph.report` carrying the joinable audit/diagnostic layers.

Value-level constraint checking and faithfulness verification are the job of the
verifier subsystem (decision D6), not of the facade.

### Functions

| [`extract`](_autosummary/creel.facade.html.md#creel.facade.extract)(sources, graph_spec[, extractors, ...])   | Read `sources`, populate the graph described by `graph_spec`, return it.   |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|

### creel.facade.extract(sources, graph_spec, extractors=None, `*`, cache=None, services=None, on_missing_binding='schema_as_extractor', schema_as_extractor=None, resolve=None)

Read `sources`, populate the graph described by `graph_spec`, return it.

Args (beyond the 3rd, keyword-only):
: cache: a [`Cache`](_autosummary/creel.html.md#creel.Cache) for expensive extractor calls.
  services: injected dependencies (e.g. an LLM client under key `"llm"`).
  on_missing_binding: what to do for grammar elements with no extractor —
  <br/>
  > `"schema_as_extractor"` (use the `schema_as_extractor` factory if
  > available, else skip), `"skip"`, or `"error"`.
  <br/>
  schema_as_extractor: factory `(element_type, spec) -> Extractor` used for
  : unbound elements (provided by the LLM strategy layer; `None` here).
  <br/>
  resolve: an optional [`Resolver`](_autosummary/creel.resolve.html.md#creel.resolve.Resolver). If given, run entity
  : resolution (merge same-entity nodes + remap edges) as a post-extraction
    pass — required for messy multi-source corpora (decision #14).

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)
* **Returns:**
  A [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph) (the SSOT). `graph.evidence` maps
  element id → evidence record; `graph.report` holds run diagnostics.


# _autosummary/creel.graph.html.md

# creel.graph

creel graph layer: the in-memory LPG and its canonical JSON serialisation.

Re-exports the graph model ([`creel.graph.model`](_autosummary/creel.graph.model.html.md#module-creel.graph.model)) and the canonical JSON
codec ([`creel.graph.canonical`](_autosummary/creel.graph.canonical.html.md#module-creel.graph.canonical)).

### Functions

| [`from_canonical_dict`](_autosummary/creel.graph.html.md#creel.graph.from_canonical_dict)(data, \*[, validate])    | Rebuild a [`Graph`](_autosummary/creel.graph.html.md#creel.graph.Graph) from a canonical dict.                                                                                 |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`from_canonical_json`](_autosummary/creel.graph.html.md#creel.graph.from_canonical_json)(text, \*[, validate])    | Parse canonical JSON `text` into a [`Graph`](_autosummary/creel.graph.html.md#creel.graph.Graph) (see [`from_canonical_dict()`](_autosummary/creel.graph.html.md#creel.graph.from_canonical_dict)). |
| [`to_canonical_dict`](_autosummary/creel.graph.html.md#creel.graph.to_canonical_dict)(graph, \*[, spec])         | Build the canonical dict for `graph` (edges id-sorted; ready to serialise).                                                                                             |
| [`to_canonical_json`](_autosummary/creel.graph.html.md#creel.graph.to_canonical_json)(graph, \*[, spec, indent]) | Serialise `graph` to canonical JSON text — deterministic and git-diffable.                                                                                              |
| [`validate_canonical`](_autosummary/creel.graph.html.md#creel.graph.validate_canonical)(data)                     | Validate a canonical document against the format schema.                                                                                                                |

### Classes

| [`Edge`](_autosummary/creel.graph.html.md#creel.graph.Edge)(id, source, target, type[, attributes])   | An immutable view of a graph edge: a first-class, identity-bearing relation.   |
|-------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`Graph`](_autosummary/creel.graph.html.md#creel.graph.Graph)()                                        | A labeled property (multi-)graph with stable ids on nodes and edges.           |
| [`Node`](_autosummary/creel.graph.html.md#creel.graph.Node)(id, types[, attributes])                  | An immutable view of a graph node: its id, type label(s), and attributes.      |

### *class* creel.graph.Edge(id, source, target, type, attributes=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An immutable view of a graph edge: a first-class, identity-bearing relation.

### *class* creel.graph.Graph

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A labeled property (multi-)graph with stable ids on nodes and edges.

Edge ids are unique across the whole graph (not merely per node pair); this is
what makes the canonical JSON edge-by-id map and per-element provenance possible
(decision D4/D8).

#### add_edge(edge_id, `*`, source, target, type, attributes=None)

Add a typed edge with an explicit, globally-unique id.

Raises `ValueError` if `edge_id` already exists (edge identity is
sacred) or if an endpoint is missing.

* **Return type:**
  [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)

#### add_node(node_id, `*`, types=(), attributes=None)

Add (or merge into) a node. Re-adding an id merges types/attributes.

Merging makes extraction idempotent: the same entity surfaced by two
extractors lands on one node rather than duplicating.

* **Return type:**
  [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)

#### edge(edge_id)

Return the [`Edge`](_autosummary/creel.graph.html.md#creel.graph.Edge) view, or raise `KeyError`.

* **Return type:**
  [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)

#### edges()

Iterate over all edges.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### edges_between(source, target)

Iterate over all (parallel) edges from `source` to `target`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### edges_of_type(type_id)

Iterate over edges of relation type `type_id`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### evidence *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

element id -> evidence record (D8). Populated by
the facade; deliberately NOT part of the canonical JSON (joined on demand).

* **Type:**
  Separable audit sidecar

#### has_edge(edge_id)

True if an edge with this id exists.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### has_node(node_id)

True if a node with this id exists.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### node(node_id)

Return the [`Node`](_autosummary/creel.graph.html.md#creel.graph.Node) view, or raise `KeyError`.

* **Return type:**
  [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)

#### nodes()

Iterate over all nodes.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)]

#### nodes_of_type(type_id)

Iterate over nodes carrying `type_id` as one of their labels.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)]

#### *property* number_of_edges *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Count of edges.

#### *property* number_of_nodes *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Count of nodes.

#### report *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

Free-form run report (e.g. skipped edges, unbound elements) attached by
the facade; also excluded from canonical JSON.

#### to_networkx()

Return a copy of the underlying `networkx.MultiDiGraph`.

* **Return type:**
  `MultiDiGraph`

### *class* creel.graph.Node(id, types, attributes=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An immutable view of a graph node: its id, type label(s), and attributes.

### creel.graph.from_canonical_dict(data, `*`, validate=True)

Rebuild a [`Graph`](_autosummary/creel.graph.html.md#creel.graph.Graph) from a canonical dict.

With `validate=True` (default) the document is checked against
`CANONICAL_GRAPH_SCHEMA` before loading, so malformed input fails fast
with a clear error rather than a confusing `KeyError` mid-build.

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.graph.from_canonical_json(text, `*`, validate=True)

Parse canonical JSON `text` into a [`Graph`](_autosummary/creel.graph.html.md#creel.graph.Graph) (see [`from_canonical_dict()`](_autosummary/creel.graph.html.md#creel.graph.from_canonical_dict)).

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.graph.to_canonical_dict(graph, `*`, spec=None)

Build the canonical dict for `graph` (edges id-sorted; ready to serialise).

If `spec` is given, a lightweight `{"id", "version"}` reference is recorded
so a reader knows which grammar the instance claims to conform to.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.graph.to_canonical_json(graph, `*`, spec=None, indent=2)

Serialise `graph` to canonical JSON text — deterministic and git-diffable.

Keys are sorted and edge arrays are id-sorted, so the same graph always yields
byte-identical output regardless of insertion order.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.graph.validate_canonical(data)

Validate a canonical document against the format schema.

Raises `jsonschema.ValidationError` if `data` is not a well-formed canonical
graph document.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### Modules

| [`canonical`](_autosummary/creel.graph.canonical.html.md#module-creel.graph.canonical)   | Canonical JSON for creel graphs — the deterministic, versioned on-disk truth.   |
|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`model`](_autosummary/creel.graph.model.html.md#module-creel.graph.model)           | The in-memory Labeled Property Graph (LPG) — creel's runtime source of truth.   |


# _autosummary/creel.graph.canonical.html.md

# creel.graph.canonical

Canonical JSON for creel graphs — the deterministic, versioned on-disk truth.

Per decision D4 the canonical form is creel-owned and versioned (`$schema` +
`version`), shapes nodes as an id→object map and edges as objects each with a
**required stable id**, and serialises with sorted keys + id-sorted arrays so that
diffs are one line and round-trips are byte-identical. That determinism is a tested
invariant (`to → from → to` reproduces the exact bytes).

## Public surface

- [`to_canonical_dict()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.to_canonical_dict) / [`to_canonical_json()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.to_canonical_json)
- [`from_canonical_dict()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.from_canonical_dict) / [`from_canonical_json()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.from_canonical_json)
- [`CANONICAL_SCHEMA_URL`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_SCHEMA_URL), [`CANONICAL_VERSION`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_VERSION), [`CANONICAL_GRAPH_SCHEMA`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_GRAPH_SCHEMA)
- [`validate_canonical()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.validate_canonical)

### Module Attributes

| [`CANONICAL_SCHEMA_URL`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_SCHEMA_URL)   | The creel-owned `$schema` identifier for the canonical graph format.     |
|-------------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`CANONICAL_VERSION`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_VERSION)      | bump on additive/breaking changes).                                      |
| [`CANONICAL_GRAPH_SCHEMA`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_GRAPH_SCHEMA) | JSON Schema (Draft 2020-12) describing a valid canonical graph document. |

### Functions

| [`from_canonical_dict`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.from_canonical_dict)(data, \*[, validate])    | Rebuild a `Graph` from a canonical dict.                                                                                 |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| [`from_canonical_json`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.from_canonical_json)(text, \*[, validate])    | Parse canonical JSON `text` into a `Graph` (see [`from_canonical_dict()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.from_canonical_dict)). |
| [`to_canonical_dict`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.to_canonical_dict)(graph, \*[, spec])         | Build the canonical dict for `graph` (edges id-sorted; ready to serialise).                                              |
| [`to_canonical_json`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.to_canonical_json)(graph, \*[, spec, indent]) | Serialise `graph` to canonical JSON text — deterministic and git-diffable.                                               |
| [`validate_canonical`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.validate_canonical)(data)                     | Validate a canonical document against the format schema.                                                                 |

### creel.graph.canonical.CANONICAL_GRAPH_SCHEMA *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]* *= {'$id': 'https://creel.dev/schema/graph/v1', '$schema': 'https://json-schema.org/draft/2020-12/schema', 'additionalProperties': False, 'properties': {'$schema': {'type': 'string'}, 'directed': {'type': 'boolean'}, 'edges': {'items': {'additionalProperties': False, 'properties': {'attributes': {'type': 'object'}, 'id': {'type': 'string'}, 'source': {'type': 'string'}, 'target': {'type': 'string'}, 'type': {'type': 'string'}}, 'required': ['id', 'source', 'target', 'type', 'attributes'], 'type': 'object'}, 'type': 'array'}, 'nodes': {'additionalProperties': {'additionalProperties': False, 'properties': {'attributes': {'type': 'object'}, 'types': {'items': {'type': 'string'}, 'type': 'array'}}, 'required': ['types', 'attributes'], 'type': 'object'}, 'type': 'object'}, 'spec': {'type': ['object', 'null']}, 'version': {'type': 'string'}}, 'required': ['$schema', 'version', 'nodes', 'edges'], 'title': 'creel canonical property graph', 'type': 'object'}*

JSON Schema (Draft 2020-12) describing a valid canonical graph document.

### creel.graph.canonical.CANONICAL_SCHEMA_URL *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'https://creel.dev/schema/graph/v1'*

The creel-owned `$schema` identifier for the canonical graph format. This is a
stable placeholder URL (decision D-OP4); it need not resolve to host the schema.

### creel.graph.canonical.CANONICAL_VERSION *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= '1.0'*

bump on additive/breaking changes).

* **Type:**
  Canonical-format version (SchemaVer-style

### creel.graph.canonical.from_canonical_dict(data, `*`, validate=True)

Rebuild a `Graph` from a canonical dict.

With `validate=True` (default) the document is checked against
[`CANONICAL_GRAPH_SCHEMA`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.CANONICAL_GRAPH_SCHEMA) before loading, so malformed input fails fast
with a clear error rather than a confusing `KeyError` mid-build.

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.graph.canonical.from_canonical_json(text, `*`, validate=True)

Parse canonical JSON `text` into a `Graph` (see [`from_canonical_dict()`](_autosummary/creel.graph.canonical.html.md#creel.graph.canonical.from_canonical_dict)).

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)

### creel.graph.canonical.to_canonical_dict(graph, `*`, spec=None)

Build the canonical dict for `graph` (edges id-sorted; ready to serialise).

If `spec` is given, a lightweight `{"id", "version"}` reference is recorded
so a reader knows which grammar the instance claims to conform to.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.graph.canonical.to_canonical_json(graph, `*`, spec=None, indent=2)

Serialise `graph` to canonical JSON text — deterministic and git-diffable.

Keys are sorted and edge arrays are id-sorted, so the same graph always yields
byte-identical output regardless of insertion order.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.graph.canonical.validate_canonical(data)

Validate a canonical document against the format schema.

Raises `jsonschema.ValidationError` if `data` is not a well-formed canonical
graph document.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/creel.graph.model.html.md

# creel.graph.model

The in-memory Labeled Property Graph (LPG) — creel’s runtime source of truth.

Per decision D1 the model is an LPG: nodes and edges each have a **stable string
id**, one or more type labels, and a typed attribute bag. Edges are first-class —
they carry their own identity and attributes, so parallel edges of the same type
between the same endpoints (two distinct fundings) stay distinguishable.

[`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph) is a thin, ergonomic wrapper over `networkx.MultiDiGraph`: the
MultiDiGraph gives us multi-edges and per-edge attribute dicts for free, while the
wrapper enforces creel’s invariants (globally-unique edge ids, typed accessors).

### Example

```pycon
>>> g = Graph()
>>> _ = g.add_node("d:gov-x", types=("donor",), attributes={"name": "Government X"})
>>> _ = g.add_node("p:water", types=("project",), attributes={"title": "Water Access"})
>>> _ = g.add_edge("f:1", source="d:gov-x", target="p:water", type="funds",
...                 attributes={"amount": 1_000_000, "currency": "USD"})
>>> _ = g.add_edge("f:2", source="d:gov-x", target="p:water", type="funds",
...                 attributes={"amount": 500_000, "currency": "USD"})
>>> sorted(e.id for e in g.edges_between("d:gov-x", "p:water"))   # parallel edges kept
['f:1', 'f:2']
```

### Classes

| [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)(id, source, target, type[, attributes])   | An immutable view of a graph edge: a first-class, identity-bearing relation.   |
|-------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)()                                        | A labeled property (multi-)graph with stable ids on nodes and edges.           |
| [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)(id, types[, attributes])                  | An immutable view of a graph node: its id, type label(s), and attributes.      |

### *class* creel.graph.model.Edge(id, source, target, type, attributes=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An immutable view of a graph edge: a first-class, identity-bearing relation.

### *class* creel.graph.model.Graph

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A labeled property (multi-)graph with stable ids on nodes and edges.

Edge ids are unique across the whole graph (not merely per node pair); this is
what makes the canonical JSON edge-by-id map and per-element provenance possible
(decision D4/D8).

#### add_edge(edge_id, `*`, source, target, type, attributes=None)

Add a typed edge with an explicit, globally-unique id.

Raises `ValueError` if `edge_id` already exists (edge identity is
sacred) or if an endpoint is missing.

* **Return type:**
  [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)

#### add_node(node_id, `*`, types=(), attributes=None)

Add (or merge into) a node. Re-adding an id merges types/attributes.

Merging makes extraction idempotent: the same entity surfaced by two
extractors lands on one node rather than duplicating.

* **Return type:**
  [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)

#### edge(edge_id)

Return the [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge) view, or raise `KeyError`.

* **Return type:**
  [`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)

#### edges()

Iterate over all edges.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### edges_between(source, target)

Iterate over all (parallel) edges from `source` to `target`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### edges_of_type(type_id)

Iterate over edges of relation type `type_id`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Edge`](_autosummary/creel.graph.model.html.md#creel.graph.model.Edge)]

#### evidence *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

element id -> evidence record (D8). Populated by
the facade; deliberately NOT part of the canonical JSON (joined on demand).

* **Type:**
  Separable audit sidecar

#### has_edge(edge_id)

True if an edge with this id exists.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### has_node(node_id)

True if a node with this id exists.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### node(node_id)

Return the [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node) view, or raise `KeyError`.

* **Return type:**
  [`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)

#### nodes()

Iterate over all nodes.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)]

#### nodes_of_type(type_id)

Iterate over nodes carrying `type_id` as one of their labels.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Node`](_autosummary/creel.graph.model.html.md#creel.graph.model.Node)]

#### *property* number_of_edges *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Count of edges.

#### *property* number_of_nodes *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Count of nodes.

#### report *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

Free-form run report (e.g. skipped edges, unbound elements) attached by
the facade; also excluded from canonical JSON.

#### to_networkx()

Return a copy of the underlying `networkx.MultiDiGraph`.

* **Return type:**
  `MultiDiGraph`

### *class* creel.graph.model.Node(id, types, attributes=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An immutable view of a graph node: its id, type label(s), and attributes.


# _autosummary/creel.join.html.md

# creel.join

Join the grammar and the extraction-metadata layers into a runnable plan.

Per decision D7 this is a pure equijoin by element id: for every node-type and
edge-type in the `GraphSpec`, find its `ExtractorBinding` (if any) and
resolve the concrete `Extractor`. Elements with no binding fall back to a
`schema_as_extractor` factory when one is supplied (the progressive-disclosure
default), otherwise they are reported as `unbound`.

The result, a [`ResolvedPlan`](_autosummary/creel.join.html.md#creel.join.ResolvedPlan), is what the facade maps over.

### Module Attributes

| [`SchemaAsExtractor`](_autosummary/creel.join.html.md#creel.join.SchemaAsExtractor)   | A factory `(element_type, spec) -> Extractor` used when an element has no binding.   |
|----------------------------------------------------------------------|--------------------------------------------------------------------------------------|

### Functions

| [`join`](_autosummary/creel.join.html.md#creel.join.join)(spec, bindings, \*[, schema_as_extractor])   | Equijoin `spec` with `bindings` by element id into a [`ResolvedPlan`](_autosummary/creel.join.html.md#creel.join.ResolvedPlan).   |
|----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|

### Classes

| [`ResolvedPlan`](_autosummary/creel.join.html.md#creel.join.ResolvedPlan)(steps, unbound)                | The full set of resolved extraction steps plus any unbound element ids.          |
|----------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`ResolvedStep`](_autosummary/creel.join.html.md#creel.join.ResolvedStep)(element_id, element_type, ...) | One element of the plan: the element(s), the resolved extractor, and the source. |

### *class* creel.join.ResolvedPlan(steps, unbound)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The full set of resolved extraction steps plus any unbound element ids.

### *class* creel.join.ResolvedStep(element_id, element_type, extractor, binding_source, element_types=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One element of the plan: the element(s), the resolved extractor, and the source.

`element_types` is the cluster this step covers (D-OP8); for an ordinary
per-element step it is just `(element_type,)`.

### creel.join.SchemaAsExtractor

A factory `(element_type, spec) -> Extractor` used when an element has no binding.

alias of `Callable`[[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType), [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)], [`Extractor`](_autosummary/creel.html.md#creel.Extractor)]

### creel.join.join(spec, bindings, `*`, schema_as_extractor=None)

Equijoin `spec` with `bindings` by element id into a [`ResolvedPlan`](_autosummary/creel.join.html.md#creel.join.ResolvedPlan).

Cluster bindings (`binding.elements`) are resolved first into one multi-element
step each (invoked once). Remaining elements resolve per-element. Node-types are
produced before edge-types so the facade adds nodes before the edges that
reference them.

* **Return type:**
  [`ResolvedPlan`](_autosummary/creel.join.html.md#creel.join.ResolvedPlan)


# _autosummary/creel.policy.html.md

# creel.policy

ExtractionPolicy — the operational policy layer for LLM extraction (decision #13).

This turns a recorded confidence into *action*: how hard to try (validate-retry), when
to spend more for reliability (self-consistency voting on high-value/low-confidence
fields), and when to flag an element for human review (`needs_review`). It is kept
**separate** from the grammar and the bindings (the same separation-of-concerns as
verifiers), and resolved by a chain: per-element → per-type → global default.

The deterministic extractor families ignore it (they are always
`deterministic, score=1.0`); it only bites for the probabilistic LLM extractor.

### Classes

| [`ExtractionPolicy`](_autosummary/creel.policy.html.md#creel.policy.ExtractionPolicy)([max_retries, ...])   | How the LLM extractor should try, escalate, and flag for review.   |
|-----------------------------------------------------------------------------------------|--------------------------------------------------------------------|

### *class* creel.policy.ExtractionPolicy(max_retries=2, self_consistency_samples=1, review_below=0.5, overrides=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

How the LLM extractor should try, escalate, and flag for review.

* **Parameters:**
  * **max_retries** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – validate-retry attempts for shape/constraint failures.
  * **self_consistency_samples** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – if >1, draw N samples and keep the modal result;
    confidence becomes the agreement fraction (`self_consistency` method).
  * **review_below** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – any element whose confidence score is below this is marked
    `needs_review` (human-in-the-loop gate).
  * **overrides** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`ExtractionPolicy`](_autosummary/creel.policy.html.md#creel.policy.ExtractionPolicy)]) – per element-id or per type-id policies (most specific wins).

#### for_element(element_id, type_id=None)

Resolve the effective policy for an element (element-id → type-id → self).

* **Return type:**
  [`ExtractionPolicy`](_autosummary/creel.policy.html.md#creel.policy.ExtractionPolicy)


# _autosummary/creel.render.html.md

# creel.render

The renderer contract — the three-layer annotated-graph renderers consume (D15).

creel ships the *contract*, not concrete renderers (those live in consumer packages).
An [`AnnotatedGraph`](_autosummary/creel.render.html.md#creel.render.AnnotatedGraph) is the three layers: the graph (the SSOT), a standoff
[`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation) overlay (insights/comments/codings keyed by
target), and optional presentation hints. A [`GraphRenderer`](_autosummary/creel.render.html.md#creel.render.GraphRenderer) turns one into a
[`RenderArtifact`](_autosummary/creel.render.html.md#creel.render.RenderArtifact) (bytes/text + media type).

Use [`creel.view`](_autosummary/creel.view.html.md#module-creel.view) for the dependency-free projections (DOT/Mermaid/Cytoscape/
tables) that concrete renderers build on.

### Classes

| [`AnnotatedGraph`](_autosummary/creel.render.html.md#creel.render.AnnotatedGraph)(graph[, annotations, ...])       | The render contract: graph + standoff annotation overlay + presentation hints.                                                                    |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------|
| [`GraphRenderer`](_autosummary/creel.render.html.md#creel.render.GraphRenderer)(\*args, \*\*kwargs)               | Render an [`AnnotatedGraph`](_autosummary/creel.render.html.md#creel.render.AnnotatedGraph) into a [`RenderArtifact`](_autosummary/creel.render.html.md#creel.render.RenderArtifact). |
| [`RenderArtifact`](_autosummary/creel.render.html.md#creel.render.RenderArtifact)(content, media_type[, metadata]) | The output of a renderer: content (str/bytes/dict) + its media type.                                                                              |

### *class* creel.render.AnnotatedGraph(graph, annotations=(), presentation=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The render contract: graph + standoff annotation overlay + presentation hints.

#### annotations_for(element_id)

Return the annotations whose target is (or starts at) `element_id`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Annotation`](_autosummary/creel.annotate.html.md#creel.annotate.Annotation)]

### *class* creel.render.GraphRenderer(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Render an [`AnnotatedGraph`](_autosummary/creel.render.html.md#creel.render.AnnotatedGraph) into a [`RenderArtifact`](_autosummary/creel.render.html.md#creel.render.RenderArtifact).

#### render(graph, `*`, options=None)

Produce the rendered artifact.

* **Return type:**
  [`RenderArtifact`](_autosummary/creel.render.html.md#creel.render.RenderArtifact)

### *class* creel.render.RenderArtifact(content, media_type, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The output of a renderer: content (str/bytes/dict) + its media type.


# _autosummary/creel.resolve.html.md

# creel.resolve

Entity resolution — merge nodes that name the same real entity (decision #14 / D-OP8).

Messy multi-source documents (field-written, non-native English, OCR’d) name the
same entity in different ways — “Foundation Alpha” / “Alpha Fnd. (MFA)” /
“the Alpha foundation”. Per the changed decision #14 (report R14 §5), resolution is a
**required**, pluggable cascade — *blocking → matching → merging* — defaulting to
cheap deterministic strategies (exact id → normalize-before-merge → registry) with
hooks for embedding/LLM adjudication.

A [`Resolver`](_autosummary/creel.resolve.html.md#creel.resolve.Resolver) decides whether two nodes are the same entity. [`resolve_graph()`](_autosummary/creel.resolve.html.md#creel.resolve.resolve_graph)
applies one as a post-extraction pass: it blocks by node type, clusters by transitive
sameness (union-find), merges each cluster into one canonical node, and remaps every
edge — non-destructively returning a new graph with a `merges` report.

### Functions

| [`normalize_entity`](_autosummary/creel.resolve.html.md#creel.resolve.normalize_entity)(text)                        | Normalize an entity mention for matching: casefold, strip punctuation/legal/honorific.   |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`resolve_graph`](_autosummary/creel.resolve.html.md#creel.resolve.resolve_graph)(graph, resolver, \*[, context]) | Return a new graph with same-entity nodes merged and edges remapped.                     |

### Classes

| [`CascadeResolver`](_autosummary/creel.resolve.html.md#creel.resolve.CascadeResolver)(resolvers)        | Try resolvers in order (cheapest first); two nodes match if ANY resolver matches.      |
|------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`LLMResolver`](_autosummary/creel.resolve.html.md#creel.resolve.LLMResolver)(judge[, key])         | Adjudicate hard pairs with an injected judge `(name_a, name_b) -> bool`.               |
| [`NormalizeResolver`](_autosummary/creel.resolve.html.md#creel.resolve.NormalizeResolver)([key, aliases]) | Match by a normalized key attribute (+ an optional alias table).                       |
| [`RegistryResolver`](_autosummary/creel.resolve.html.md#creel.resolve.RegistryResolver)(registry[, key]) | Resolve mentions to canonical ids via an authoritative lookup table (an org registry). |
| [`Resolver`](_autosummary/creel.resolve.html.md#creel.resolve.Resolver)(\*args, \*\*kwargs)      | Decide whether two nodes denote the same real entity.                                  |

### *class* creel.resolve.CascadeResolver(resolvers)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Try resolvers in order (cheapest first); two nodes match if ANY resolver matches.

#### canonical_id(cluster)

Use the first resolver that can name a canonical id; else the smallest id.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* creel.resolve.LLMResolver(judge, key='name')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Adjudicate hard pairs with an injected judge `(name_a, name_b) -> bool`.

The judge is injected (testable with a fake; an LLM in production via `creel[llm]`).
Reserve this for pairs the cheap resolvers leave ambiguous — it is the costly tail.

### *class* creel.resolve.NormalizeResolver(key='name', aliases=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Match by a normalized key attribute (+ an optional alias table). The cheap default.

#### canonical_id(cluster)

A stable id from the normalized key + type.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* creel.resolve.RegistryResolver(registry, key='name')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Resolve mentions to canonical ids via an authoritative lookup table (an org registry).

#### canonical_id(cluster)

The registry’s canonical id for the cluster.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* creel.resolve.Resolver(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Decide whether two nodes denote the same real entity.

#### same(a, b, `*`, context=None)

Return `True` if `a` and `b` are the same entity.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### creel.resolve.normalize_entity(text)

Normalize an entity mention for matching: casefold, strip punctuation/legal/honorific.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.resolve.resolve_graph(graph, resolver, `*`, context=None)

Return a new graph with same-entity nodes merged and edges remapped.

Blocking (by node type-tuple) → matching (`resolver.same`) → merging (union-find;
one canonical node per cluster, attributes first-wins) → edge remap. The original
graph is untouched; the result’s `report["merges"]` lists each merge.

* **Return type:**
  [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph)


# _autosummary/creel.sources.html.md

# creel.sources

Sources — the heterogeneous inputs creel reads.

A [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source) is one unit of input with a stable `id`, a `kind` (so the
right extractor strategy can be routed to it — prose to an LLM, a table to a query
extractor), its `content`, and optionally its own `schema` (when a structured
source carries one, extraction can be made more robust).

A [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle) is an addressable collection of sources. [`coerce_sources()`](_autosummary/creel.sources.html.md#creel.sources.coerce_sources)
makes the common cases simple: a bare string becomes one text source, a list of
sources becomes a bundle, etc. (progressive disclosure).

### Module Attributes

| [`TEXT`](_autosummary/creel.sources.html.md#creel.sources.TEXT)   | Known source kinds.   |
|---------------------------------------------------------|-----------------------|

### Functions

| [`coerce_sources`](_autosummary/creel.sources.html.md#creel.sources.coerce_sources)(sources)   | Normalise a flexible `sources` argument into a [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle).   |
|----------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|

### Classes

| [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)(id, content[, kind, schema, metadata])   | One input unit: prose, a table, a JSON document, etc.                                                   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle)([sources])                         | An addressable, iterable collection of [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source) objects. |

### *class* creel.sources.Source(id, content, kind='text', schema=None, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One input unit: prose, a table, a JSON document, etc.

### *class* creel.sources.SourceBundle(sources=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An addressable, iterable collection of [`Source`](_autosummary/creel.sources.html.md#creel.sources.Source) objects.

#### get(source_id)

Return the source with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)]

#### of_kind(kind)

Iterate over sources whose `kind` equals `kind`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)]

#### texts()

Iterate over text (prose) sources.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source)]

### creel.sources.TEXT *= 'text'*

Known source kinds. Extra kinds are allowed; these are the ones built-in
strategies recognise for routing.

### creel.sources.coerce_sources(sources)

Normalise a flexible `sources` argument into a [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle).

Accepts a bare string (→ one `text` source with id `"source"`), a single
[`Source`](_autosummary/creel.sources.html.md#creel.sources.Source), an existing [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle), an iterable of sources, or a
`{id: content_or_source}` mapping.

* **Return type:**
  [`SourceBundle`](_autosummary/creel.sources.html.md#creel.sources.SourceBundle)


# _autosummary/creel.spec.html.md

# creel.spec

creel grammar layer: declare *what* graph to extract, and validate instances.

Re-exports the grammar model ([`creel.spec.model`](_autosummary/creel.spec.model.html.md#module-creel.spec.model)) and instance validation
([`creel.spec.validate`](_autosummary/creel.spec.validate.html.md#module-creel.spec.validate)).

### Functions

| [`effective_attributes`](_autosummary/creel.spec.html.md#creel.spec.effective_attributes)(spec, type_id)               | Resolve the full attribute set for a type, including inherited attributes.                                              |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| [`validate_graph`](_autosummary/creel.spec.html.md#creel.spec.validate_graph)(graph, spec, \*[, raise_on_error]) | Return the list of grammar-conformance issues for `graph` under `spec`.                                                 |
| [`validate_spec`](_autosummary/creel.spec.html.md#creel.spec.validate_spec)(spec)                               | Check the grammar's own referential integrity (independent of any instance).                                            |
| [`to_linkml`](_autosummary/creel.spec.html.md#creel.spec.to_linkml)(spec)                                   | Emit a LinkML schema dict (pass to `yaml.safe_dump` to write a `.yaml`).                                                |
| [`load_linkml`](_autosummary/creel.spec.html.md#creel.spec.load_linkml)(schema)                               | Parse a LinkML schema (dict, or a path to a `.yaml`) into a [`GraphSpec`](_autosummary/creel.spec.html.md#creel.spec.GraphSpec). |
| [`generate_json_schema`](_autosummary/creel.spec.html.md#creel.spec.generate_json_schema)(spec)                        | Generate a JSON Schema with a `$def` per node/edge type (for external validators).                                      |
| [`generate_pydantic`](_autosummary/creel.spec.html.md#creel.spec.generate_pydantic)(spec)                           | Generate one Pydantic v2 model per node/edge type (typed access at the IO boundary).                                    |

### Classes

| [`AttrSchema`](_autosummary/creel.spec.html.md#creel.spec.AttrSchema)(name[, range, required, ...])          | Typed schema for a single attribute (a "leaf" value) of a node or edge.   |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`EdgeType`](_autosummary/creel.spec.html.md#creel.spec.EdgeType)(id[, description, is_a, mixins, ...])    | An edge-type (a.k.a.                                                      |
| [`ElementType`](_autosummary/creel.spec.html.md#creel.spec.ElementType)(id[, description, is_a, mixins, ...]) | Base for a node-type or edge-type — a position in a recursive taxonomy.   |
| [`EnumDef`](_autosummary/creel.spec.html.md#creel.spec.EnumDef)(name, permissible_values[, description])  | A named, reusable set of permissible values (a constrained value-set).    |
| [`GraphSpec`](_autosummary/creel.spec.html.md#creel.spec.GraphSpec)([node_types, edge_types, enums, ...])   | A complete graph grammar: node-types, edge-types, and reusable enums.     |
| [`NodeType`](_autosummary/creel.spec.html.md#creel.spec.NodeType)(id[, description, is_a, mixins, ...])    | A node-type (a.k.a.                                                       |
| [`ValidationIssue`](_autosummary/creel.spec.html.md#creel.spec.ValidationIssue)(element, element_id, code, ...)   | A single grammar-conformance problem found in an instance graph.          |

### Exceptions

| [`GraphValidationError`](_autosummary/creel.spec.html.md#creel.spec.GraphValidationError)(issues)   | Raised by [`validate_graph()`](_autosummary/creel.spec.html.md#creel.spec.validate_graph) when `raise_on_error` and issues exist.   |
|---------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|

### *class* creel.spec.AttrSchema(name, range='string', required=False, multivalued=False, enum=None, minimum=None, maximum=None, pattern=None, description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Typed schema for a single attribute (a “leaf” value) of a node or edge.

These follow ordinary schema semantics: a value may be a freeform string or
number (or lists thereof via `multivalued`), or constrained to an `enum`,
bounded by `minimum`/`maximum`, or matched against a `pattern`.

The `description` is load-bearing: it doubles as the default natural-language
instruction for the *schema-as-extractor* and *schema-as-verifier* defaults, so
a usable extraction/verification can often be derived from the grammar alone.

#### NOTE
`minimum`/`maximum` are *value-level* constraints. Per decision D6
they are enforced in the verification pass, not by an LLM decoder’s grammar.

### *class* creel.spec.EdgeType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False, subject_type=None, object_type=None)

Bases: [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)

An edge-type (a.k.a. link type): first-class, with its own typed attributes.

`subject_type` and `object_type` name the node-types this edge connects
(its endpoints). Edges have their own identity, so two `funds` edges between
the same donor and project (two distinct fundings) are distinguishable.

### *class* creel.spec.ElementType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Base for a node-type or edge-type — a position in a recursive taxonomy.

The taxonomy is expressed by `is_a` (single-inheritance parent) plus
`mixins` (multiple inheritance). An element’s *effective* attributes are its
own plus all inherited ones (see [`effective_attributes()`](_autosummary/creel.spec.html.md#creel.spec.effective_attributes)). `id` is an
opaque identifier and may be a dotted path (e.g. `"result.outcome"`) by
convention, but the real hierarchy is the `is_a`/`mixins` graph.

#### attribute(name)

Return this type’s *own* attribute schema named `name` (no inheritance).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)]

#### *property* parents *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

All direct supertype ids (`is_a` then `mixins`).

### *class* creel.spec.EnumDef(name, permissible_values, description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A named, reusable set of permissible values (a constrained value-set).

### *class* creel.spec.GraphSpec(node_types=(), edge_types=(), enums=(), id=None, version='0.1.0', description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A complete graph grammar: node-types, edge-types, and reusable enums.

This is the graph-definition layer (SSOT). It knows nothing about extraction.

#### edge_type(type_id)

Return the edge-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`EdgeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.EdgeType)]

#### element_type(type_id)

Return the node- or edge-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]

#### enum(name)

Return the named enum, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`EnumDef`](_autosummary/creel.spec.model.html.md#creel.spec.model.EnumDef)]

#### is_subtype(type_id, ancestor_id)

True if `type_id` equals or descends from `ancestor_id` (is_a + mixins).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### iter_element_types()

Yield every node-type then every edge-type.

* **Return type:**
  [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]

#### node_type(type_id)

Return the node-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`NodeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.NodeType)]

#### with_(\*\*changes)

Return a copy of this spec with the given top-level fields replaced.

* **Return type:**
  [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)

### *exception* creel.spec.GraphValidationError(issues)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

Raised by [`validate_graph()`](_autosummary/creel.spec.html.md#creel.spec.validate_graph) when `raise_on_error` and issues exist.

### *class* creel.spec.NodeType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False)

Bases: [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)

A node-type (a.k.a. point type). Carries typed attributes and a taxonomy.

### *class* creel.spec.ValidationIssue(element, element_id, code, message)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A single grammar-conformance problem found in an instance graph.

### creel.spec.effective_attributes(spec, type_id)

Resolve the full attribute set for a type, including inherited attributes.

Walks `is_a` then `mixins` (depth-first), with a subtype’s own attributes
overriding inherited ones of the same name. Returns an insertion-ordered dict
keyed by attribute name. Unknown `type_id` yields an empty dict. On a cycle of
types, one that is met again among its own descendants adds nothing.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)]

### creel.spec.generate_json_schema(spec)

Generate a JSON Schema with a `$def` per node/edge type (for external validators).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.spec.generate_pydantic(spec)

Generate one Pydantic v2 model per node/edge type (typed access at the IO boundary).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`type`](https://docs.python.org/3/builtins/functions.html#type)]

### creel.spec.load_linkml(schema)

Parse a LinkML schema (dict, or a path to a `.yaml`) into a [`GraphSpec`](_autosummary/creel.spec.html.md#creel.spec.GraphSpec).

* **Return type:**
  [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)

### creel.spec.to_linkml(spec)

Emit a LinkML schema dict (pass to `yaml.safe_dump` to write a `.yaml`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.spec.validate_graph(graph, spec, `*`, raise_on_error=False)

Return the list of grammar-conformance issues for `graph` under `spec`.

With `raise_on_error=True`, raises [`GraphValidationError`](_autosummary/creel.spec.html.md#creel.spec.GraphValidationError) if any issue
is found instead of returning the list.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)]

### creel.spec.validate_spec(spec)

Check the grammar’s own referential integrity (independent of any instance).

Every edge endpoint type and every `is_a` parent must resolve to a declared
node type — otherwise a spec that references a nonexistent node-type is silently
accepted and never caught. Returns `[]` for a sound grammar.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)]

### Modules

| [`linkml`](_autosummary/creel.spec.linkml.html.md#module-creel.spec.linkml)     | LinkML bridge + schema codegen for the grammar (EPIC 2.4, decision D3).                                                                                                   |
|--------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`model`](_autosummary/creel.spec.model.html.md#module-creel.spec.model)       | The grammar layer: a typed description of *what* graph creel should extract.                                                                                              |
| [`validate`](_autosummary/creel.spec.validate.html.md#module-creel.spec.validate) | Validate an instance [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph) against a [`GraphSpec`](_autosummary/creel.spec.html.md#creel.spec.GraphSpec). |


# _autosummary/creel.spec.linkml.html.md

# creel.spec.linkml

LinkML bridge + schema codegen for the grammar (EPIC 2.4, decision D3).

LinkML is creel’s optional **build-time authoring front-end**, not the runtime SSOT
(the Python [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec) is). This module bridges the two and
generates validation artifacts — all **dependency-free** for the common subset (a
LinkML schema is YAML with `classes` / `attributes` / `enums`), so it is fully
testable without the heavy `linkml` package:

- [`to_linkml()`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.to_linkml) — `GraphSpec` → a LinkML schema dict (YAML-able).
- [`load_linkml()`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.load_linkml) — a LinkML schema (dict or YAML path) → `GraphSpec`.
- [`generate_json_schema()`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.generate_json_schema) — `GraphSpec` → JSON Schema (a `$def` per type,
  with enums/ranges/cardinality) for external validators.
- [`generate_pydantic()`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.generate_pydantic) — a Pydantic model per node/edge type for typed access.

Edges are LinkML classes flagged `represents_relationship: true` (the LinkML idiom
for first-class, attribute-bearing relations).

### Functions

| [`to_linkml`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.to_linkml)(spec)            | Emit a LinkML schema dict (pass to `yaml.safe_dump` to write a `.yaml`).             |
|-----------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`load_linkml`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.load_linkml)(schema)        | Parse a LinkML schema (dict, or a path to a `.yaml`) into a `GraphSpec`.             |
| [`generate_json_schema`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.generate_json_schema)(spec) | Generate a JSON Schema with a `$def` per node/edge type (for external validators).   |
| [`generate_pydantic`](_autosummary/creel.spec.linkml.html.md#creel.spec.linkml.generate_pydantic)(spec)    | Generate one Pydantic v2 model per node/edge type (typed access at the IO boundary). |

### creel.spec.linkml.generate_json_schema(spec)

Generate a JSON Schema with a `$def` per node/edge type (for external validators).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.spec.linkml.generate_pydantic(spec)

Generate one Pydantic v2 model per node/edge type (typed access at the IO boundary).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`type`](https://docs.python.org/3/builtins/functions.html#type)]

### creel.spec.linkml.load_linkml(schema)

Parse a LinkML schema (dict, or a path to a `.yaml`) into a `GraphSpec`.

* **Return type:**
  [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)

### creel.spec.linkml.to_linkml(spec)

Emit a LinkML schema dict (pass to `yaml.safe_dump` to write a `.yaml`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/creel.spec.model.html.md

# creel.spec.model

The grammar layer: a typed description of *what* graph creel should extract.

A [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec) is creel’s **graph-definition** layer and single source of
truth for structure (decision D1/D3/D7). It declares a taxonomy of node-types and
edge-types, each carrying typed attribute schemas. Edges are **first-class**: they
have their own identity and their own typed attributes (funding amounts, indicator
values), and they declare which node-types they connect.

The model is deliberately small, immutable (frozen dataclasses), and free of any
extraction concern — *how* to populate the graph lives in a physically separate
bindings layer joined on demand (see [`creel.bindings`](_autosummary/creel.bindings.html.md#module-creel.bindings)).

### Example

```pycon
>>> spec = GraphSpec(
...     node_types=(
...         NodeType("donor", attributes=(AttrSchema("name"),)),
...         NodeType("project", attributes=(AttrSchema("title"),)),
...     ),
...     edge_types=(
...         EdgeType(
...             "funds", subject_type="donor", object_type="project",
...             attributes=(AttrSchema("amount", range="decimal", minimum=0),),
...         ),
...     ),
... )
>>> spec.node_type("donor").id
'donor'
>>> [a.name for a in spec.edge_type("funds").attributes]
['amount']
```

### Module Attributes

| [`PRIMITIVE_RANGES`](_autosummary/creel.spec.model.html.md#creel.spec.model.PRIMITIVE_RANGES)   | Primitive attribute ranges creel understands out of the box.   |
|---------------------------------------------------------------------|----------------------------------------------------------------|

### Functions

| [`effective_attributes`](_autosummary/creel.spec.model.html.md#creel.spec.model.effective_attributes)(spec, type_id)   | Resolve the full attribute set for a type, including inherited attributes.   |
|----------------------------------------------------------------------------------------|------------------------------------------------------------------------------|

### Classes

| [`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)(name[, range, required, ...])          | Typed schema for a single attribute (a "leaf" value) of a node or edge.   |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`EdgeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.EdgeType)(id[, description, is_a, mixins, ...])    | An edge-type (a.k.a.                                                      |
| [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)(id[, description, is_a, mixins, ...]) | Base for a node-type or edge-type — a position in a recursive taxonomy.   |
| [`EnumDef`](_autosummary/creel.spec.model.html.md#creel.spec.model.EnumDef)(name, permissible_values[, description])  | A named, reusable set of permissible values (a constrained value-set).    |
| [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)([node_types, edge_types, enums, ...])   | A complete graph grammar: node-types, edge-types, and reusable enums.     |
| [`NodeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.NodeType)(id[, description, is_a, mixins, ...])    | A node-type (a.k.a.                                                       |

### *class* creel.spec.model.AttrSchema(name, range='string', required=False, multivalued=False, enum=None, minimum=None, maximum=None, pattern=None, description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Typed schema for a single attribute (a “leaf” value) of a node or edge.

These follow ordinary schema semantics: a value may be a freeform string or
number (or lists thereof via `multivalued`), or constrained to an `enum`,
bounded by `minimum`/`maximum`, or matched against a `pattern`.

The `description` is load-bearing: it doubles as the default natural-language
instruction for the *schema-as-extractor* and *schema-as-verifier* defaults, so
a usable extraction/verification can often be derived from the grammar alone.

#### NOTE
`minimum`/`maximum` are *value-level* constraints. Per decision D6
they are enforced in the verification pass, not by an LLM decoder’s grammar.

### *class* creel.spec.model.EdgeType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False, subject_type=None, object_type=None)

Bases: [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)

An edge-type (a.k.a. link type): first-class, with its own typed attributes.

`subject_type` and `object_type` name the node-types this edge connects
(its endpoints). Edges have their own identity, so two `funds` edges between
the same donor and project (two distinct fundings) are distinguishable.

### *class* creel.spec.model.ElementType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Base for a node-type or edge-type — a position in a recursive taxonomy.

The taxonomy is expressed by `is_a` (single-inheritance parent) plus
`mixins` (multiple inheritance). An element’s *effective* attributes are its
own plus all inherited ones (see [`effective_attributes()`](_autosummary/creel.spec.model.html.md#creel.spec.model.effective_attributes)). `id` is an
opaque identifier and may be a dotted path (e.g. `"result.outcome"`) by
convention, but the real hierarchy is the `is_a`/`mixins` graph.

#### attribute(name)

Return this type’s *own* attribute schema named `name` (no inheritance).

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)]

#### *property* parents *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

All direct supertype ids (`is_a` then `mixins`).

### *class* creel.spec.model.EnumDef(name, permissible_values, description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A named, reusable set of permissible values (a constrained value-set).

### *class* creel.spec.model.GraphSpec(node_types=(), edge_types=(), enums=(), id=None, version='0.1.0', description=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A complete graph grammar: node-types, edge-types, and reusable enums.

This is the graph-definition layer (SSOT). It knows nothing about extraction.

#### edge_type(type_id)

Return the edge-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`EdgeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.EdgeType)]

#### element_type(type_id)

Return the node- or edge-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]

#### enum(name)

Return the named enum, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`EnumDef`](_autosummary/creel.spec.model.html.md#creel.spec.model.EnumDef)]

#### is_subtype(type_id, ancestor_id)

True if `type_id` equals or descends from `ancestor_id` (is_a + mixins).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### iter_element_types()

Yield every node-type then every edge-type.

* **Return type:**
  [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)]

#### node_type(type_id)

Return the node-type with this id, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`NodeType`](_autosummary/creel.spec.model.html.md#creel.spec.model.NodeType)]

#### with_(\*\*changes)

Return a copy of this spec with the given top-level fields replaced.

* **Return type:**
  [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec)

### *class* creel.spec.model.NodeType(id, description=None, is_a=None, mixins=(), attributes=(), abstract=False)

Bases: [`ElementType`](_autosummary/creel.spec.model.html.md#creel.spec.model.ElementType)

A node-type (a.k.a. point type). Carries typed attributes and a taxonomy.

### creel.spec.model.PRIMITIVE_RANGES *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= frozenset({'boolean', 'date', 'datetime', 'decimal', 'float', 'integer', 'string'})*

Primitive attribute ranges creel understands out of the box. Anything else is
treated as a reference to a named [`EnumDef`](_autosummary/creel.spec.model.html.md#creel.spec.model.EnumDef) or (later) a node-type id.

### creel.spec.model.effective_attributes(spec, type_id)

Resolve the full attribute set for a type, including inherited attributes.

Walks `is_a` then `mixins` (depth-first), with a subtype’s own attributes
overriding inherited ones of the same name. Returns an insertion-ordered dict
keyed by attribute name. Unknown `type_id` yields an empty dict. On a cycle of
types, one that is met again among its own descendants adds nothing.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`AttrSchema`](_autosummary/creel.spec.model.html.md#creel.spec.model.AttrSchema)]


# _autosummary/creel.spec.validate.html.md

# creel.spec.validate

Validate an instance [`Graph`](_autosummary/creel.graph.model.html.md#creel.graph.model.Graph) against a `GraphSpec`.

This is *structural/shape* validation of an extracted graph against its grammar
(decision D6: the grammar enforces shape; deeper semantic faithfulness is the job
of the verifier subsystem). It checks that node/edge types are declared, that edge
endpoints have conformant node-types, that required attributes are present, and
that attribute values respect their declared range / enum / bounds / pattern.

Use [`validate_graph()`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.validate_graph) to collect issues, or pass `raise_on_error=True` to
raise a [`GraphValidationError`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.GraphValidationError) summarising them.

### Functions

| [`validate_attributes`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.validate_attributes)(attributes, type_id, spec, \*)   | Validate a single element's `attributes` against its type's effective schema.   |
|-------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`validate_graph`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.validate_graph)(graph, spec, \*[, raise_on_error])    | Return the list of grammar-conformance issues for `graph` under `spec`.         |
| [`validate_spec`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.validate_spec)(spec)                                  | Check the grammar's own referential integrity (independent of any instance).    |

### Classes

| [`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)(element, element_id, code, ...)   | A single grammar-conformance problem found in an instance graph.   |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|

### Exceptions

| [`GraphValidationError`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.GraphValidationError)(issues)   | Raised by [`validate_graph()`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.validate_graph) when `raise_on_error` and issues exist.   |
|---------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|

### *exception* creel.spec.validate.GraphValidationError(issues)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

Raised by [`validate_graph()`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.validate_graph) when `raise_on_error` and issues exist.

### *class* creel.spec.validate.ValidationIssue(element, element_id, code, message)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A single grammar-conformance problem found in an instance graph.

### creel.spec.validate.validate_attributes(attributes, type_id, spec, `*`, element_id='')

Validate a single element’s `attributes` against its type’s effective schema.

Used by the LLM extractor’s validate-retry loop (decision D6): the LLM emits
shape-valid JSON, and value-level constraints (enums, ranges, required) are
checked here so the model can be re-asked with the specific failures.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)]

### creel.spec.validate.validate_graph(graph, spec, `*`, raise_on_error=False)

Return the list of grammar-conformance issues for `graph` under `spec`.

With `raise_on_error=True`, raises [`GraphValidationError`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.GraphValidationError) if any issue
is found instead of returning the list.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)]

### creel.spec.validate.validate_spec(spec)

Check the grammar’s own referential integrity (independent of any instance).

Every edge endpoint type and every `is_a` parent must resolve to a declared
node type — otherwise a spec that references a nonexistent node-type is silently
accepted and never caught. Returns `[]` for a sound grammar.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`ValidationIssue`](_autosummary/creel.spec.validate.html.md#creel.spec.validate.ValidationIssue)]


# _autosummary/creel.temporal.html.md

# creel.temporal

Reserved temporal vocabulary (decision #15 / D-OP9 — reserved, not yet enforced).

Temporal modeling is deferred for v1, but the attribute names are **reserved now** so
adding it later (validity intervals, ingestion timestamps, invalidate-don’t-delete)
is purely additive — no schema migration. Extractors/consumers that want to stamp
time should use exactly these keys.

A time-series of indicator readings can be carried today as \*\*parallel `measured_by`
edges\*\* distinguished by `period` (creel’s LPG supports parallel edges natively);
when readings need shared Period/Source/dimension nodes or cross-period merging,
promote them with `creel.reify.reify()` (decision #12).

### Module Attributes

| [`VALID_FROM`](_autosummary/creel.temporal.html.md#creel.temporal.VALID_FROM)   | Start of the validity interval for a fact (valid-time, ISO-8601 string).         |
|---------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`VALID_TO`](_autosummary/creel.temporal.html.md#creel.temporal.VALID_TO)     | End of the validity interval (open-ended if absent).                             |
| [`OBSERVED_AT`](_autosummary/creel.temporal.html.md#creel.temporal.OBSERVED_AT)  | When the fact was observed/measured (e.g. an indicator reading's period anchor). |
| [`RECORDED_AT`](_autosummary/creel.temporal.html.md#creel.temporal.RECORDED_AT)  | When creel ingested/recorded the fact (transaction-time).                        |
| [`RESERVED`](_autosummary/creel.temporal.html.md#creel.temporal.RESERVED)     | The reserved temporal attribute names.                                           |

### Functions

| [`is_temporal_attribute`](_autosummary/creel.temporal.html.md#creel.temporal.is_temporal_attribute)(name)   | True if `name` is one of the reserved temporal attribute keys.   |
|--------------------------------------------------------------------------------|------------------------------------------------------------------|

### creel.temporal.OBSERVED_AT *= 'observed_at'*

When the fact was observed/measured (e.g. an indicator reading’s period anchor).

### creel.temporal.RECORDED_AT *= 'recorded_at'*

When creel ingested/recorded the fact (transaction-time).

### creel.temporal.RESERVED *= ('valid_from', 'valid_to', 'observed_at', 'recorded_at')*

The reserved temporal attribute names. Use these keys for any temporal stamping.

### creel.temporal.VALID_FROM *= 'valid_from'*

Start of the validity interval for a fact (valid-time, ISO-8601 string).

### creel.temporal.VALID_TO *= 'valid_to'*

End of the validity interval (open-ended if absent).

### creel.temporal.is_temporal_attribute(name)

True if `name` is one of the reserved temporal attribute keys.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/creel.trace.html.md

# creel.trace

Bidirectional source↔graph traceability (ADR D-OP9 — A1, A3, A4).

Three additive capabilities that make the extracted graph clickable both ways and
robust to re-ingestion, without changing the canonical graph:

- **A1 — per-attribute grounding.** Attach/read evidence keyed by `(element_id,
  attribute)` (the evidence sidecar already accepts arbitrary keys), so a single
  *property* — not just the node/edge — traces to its source span.
- **A3 — reverse-trace index.** [`TraceIndex`](_autosummary/creel.trace.html.md#creel.trace.TraceIndex) is a rebuildable index over the
  evidence grounding selectors answering “which elements did this source span/cell/
  page produce?” (the inverse of element→source).
- **A4 — anchor robustness.** [`reanchor()`](_autosummary/creel.trace.html.md#creel.trace.reanchor) re-locates a `TextQuoteSelector` after
  the source text changes or is re-OCR’d (quote = system of record; position = hint),
  falling back from exact+context to a bounded fuzzy match.

### Functions

| [`attribute_evidence`](_autosummary/creel.trace.html.md#creel.trace.attribute_evidence)(graph, element_id, attribute)   | Return the per-attribute evidence for `(element_id, attribute)`, or the element-level evidence as a fallback, or `None`.   |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| [`reanchor`](_autosummary/creel.trace.html.md#creel.trace.reanchor)(selector, text, \*[, hint, fuzzy])        | Re-locate a `TextQuoteSelector` in (possibly changed) `text`.                                                              |
| [`set_attribute_evidence`](_autosummary/creel.trace.html.md#creel.trace.set_attribute_evidence)(graph, element_id, ...)     | Attach an evidence record to a specific attribute value (key `(id, attribute)`).                                           |
| [`verify_anchor`](_autosummary/creel.trace.html.md#creel.trace.verify_anchor)(selector, text)                      | True if the selector's `exact` quote still occurs verbatim in `text`.                                                      |

### Classes

| [`TraceIndex`](_autosummary/creel.trace.html.md#creel.trace.TraceIndex)(graph)   | A rebuildable index from source locations to the elements grounded there.   |
|----------------------------------------------------------------------|-----------------------------------------------------------------------------|

### *class* creel.trace.TraceIndex(graph)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A rebuildable index from source locations to the elements grounded there.

Built from a graph’s evidence sidecar. Keys returned are the evidence keys, i.e.
an element id or an `(element_id, attribute)` pair (per-attribute grounding).

#### elements_at(source_id, offset)

Evidence keys whose text span contains `offset` (stabbing query).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### elements_in_cell(source_id, row, column)

Evidence keys grounded in table cell `(row, column)`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### elements_on_page(source_id, page)

Evidence keys grounded on `page`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### elements_overlapping(source_id, start, end)

Evidence keys whose text span overlaps `[start, end)` (range query).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.trace.attribute_evidence(graph, element_id, attribute)

Return the per-attribute evidence for `(element_id, attribute)`, or the
element-level evidence as a fallback, or `None`.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Evidence`](_autosummary/creel.evidence.html.md#creel.evidence.Evidence)]

### creel.trace.reanchor(selector, text, `*`, hint=None, fuzzy=True)

Re-locate a `TextQuoteSelector` in (possibly changed) `text`.

Strategy (Hypothes.is-style): exact match → disambiguate multiple hits by
prefix/suffix context (and `hint` position) → bounded fuzzy fallback. Returns the
`(start, end)` of the relocated quote, or `None` if it can’t be found. A caller
that resolves only via the fuzzy path should downgrade the element to needs-review.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]]

### creel.trace.set_attribute_evidence(graph, element_id, attribute, evidence)

Attach an evidence record to a specific attribute value (key `(id, attribute)`).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### creel.trace.verify_anchor(selector, text)

True if the selector’s `exact` quote still occurs verbatim in `text`.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/creel.verify.html.md

# creel.verify

creel evaluation layer: pluggable verifiers (not hardcoded equality).

Re-exports the verifier contract ([`creel.verify.protocol`](_autosummary/creel.verify.protocol.html.md#module-creel.verify.protocol)), the kind taxonomy
([`creel.verify.kinds`](_autosummary/creel.verify.kinds.html.md#module-creel.verify.kinds)), the natural-language `llm_rubric` ([`creel.verify.rubric`](_autosummary/creel.verify.rubric.html.md#module-creel.verify.rubric)),
and the registry. Importing this package registers the built-in verifier kinds.

### Functions

| [`schema_description_verifier`](_autosummary/creel.verify.html.md#creel.verify.schema_description_verifier)(element_type, \*)   | Build the default `llm_rubric` for an element, seeded from its `description`.   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`available_verifiers`](_autosummary/creel.verify.html.md#creel.verify.available_verifiers)()                           | Return the sorted names of all registered verifiers (incl.                      |
| [`build_verifier`](_autosummary/creel.verify.html.md#creel.verify.build_verifier)(name, \*\*config)                | Instantiate the named verifier with its `config`.                               |
| [`register_verifier`](_autosummary/creel.verify.html.md#creel.verify.register_verifier)(name)                         | Decorator registering a verifier *factory* under `name`.                        |

### Classes

| [`Verdict`](_autosummary/creel.verify.html.md#creel.verify.Verdict)(score, passed[, reason, details])        | The result of a verification: a normalised score plus an audit trail.           |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`VerificationContext`](_autosummary/creel.verify.html.md#creel.verify.VerificationContext)([element_type, spec, ...])   | Optional context a verifier may consult (element schema, services, config).     |
| [`Verifier`](_autosummary/creel.verify.html.md#creel.verify.Verifier)(\*args, \*\*kwargs)                     | A strategy that scores an `actual` value against an `expected` one.             |
| [`ExactMatch`](_autosummary/creel.verify.html.md#creel.verify.ExactMatch)()                                     | `score=1.0` iff `actual == expected`; else `0.0`.                               |
| [`NormalizedMatch`](_autosummary/creel.verify.html.md#creel.verify.NormalizedMatch)([casefold, strip, collapse_ws])  | Equality after normalising strings (casefold / strip / collapse whitespace).    |
| [`NumericTolerance`](_autosummary/creel.verify.html.md#creel.verify.NumericTolerance)([abs_tol, rel_tol])             | Compare numbers within an absolute and/or relative tolerance.                   |
| [`SetMatch`](_autosummary/creel.verify.html.md#creel.verify.SetMatch)([key, threshold])                       | Set-based precision/recall/F1 over (canonicalised) collections.                 |
| [`SchemaConstraint`](_autosummary/creel.verify.html.md#creel.verify.SchemaConstraint)([spec, predicate, description]) | Property-based check with **no expected value** — validates `actual` itself.    |
| [`SemanticSimilarity`](_autosummary/creel.verify.html.md#creel.verify.SemanticSimilarity)([threshold])                  | Similarity of free text.                                                        |
| [`Composite`](_autosummary/creel.verify.html.md#creel.verify.Composite)([components, threshold])               | Weighted combination of named sub-verifiers (promptfoo-style).                  |
| [`GraphMatch`](_autosummary/creel.verify.html.md#creel.verify.GraphMatch)([spec, attribute_verifiers, ...])     | Score an `actual` `Graph` against an `expected` one (partial credit).           |
| [`LLMRubric`](_autosummary/creel.verify.html.md#creel.verify.LLMRubric)(criterion[, threshold, ...])           | Grade `actual` (optionally against `expected`) by a natural-language criterion. |

### *class* creel.verify.Composite(components=tuple(), threshold=0.5)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Weighted combination of named sub-verifiers (promptfoo-style).

### *class* creel.verify.ExactMatch

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

`score=1.0` iff `actual == expected`; else `0.0`. The auditable default.

### *class* creel.verify.GraphMatch(spec=None, attribute_verifiers=dict(), node_weight=1.0, edge_weight=1.0, attr_weight=1.0, threshold=0.8)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Score an `actual` `Graph` against an `expected` one (partial credit).

### *class* creel.verify.LLMRubric(criterion, threshold=0.5, reference_free=False, instructions=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Grade `actual` (optionally against `expected`) by a natural-language criterion.

Set `reference_free=True` to grade `actual` against the criterion alone (no
gold value). `threshold` sets the pass bar.

### *class* creel.verify.NormalizedMatch(casefold=True, strip=True, collapse_ws=True)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Equality after normalising strings (casefold / strip / collapse whitespace).

### *class* creel.verify.NumericTolerance(abs_tol=0.0, rel_tol=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Compare numbers within an absolute and/or relative tolerance.

For funding amounts and indicator values on edges — a brittle `==` would
spuriously fail on `1000000` vs `1000000.0` or rounding.

### *class* creel.verify.SchemaConstraint(spec=None, predicate=None, description='schema constraint')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Property-based check with **no expected value** — validates `actual` itself.

Pass either a [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec) (validates a graph against the
grammar) or a `predicate(actual) -> bool` with a `description`.

### *class* creel.verify.SemanticSimilarity(threshold=0.8)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Similarity of free text. Uses an injected `embedder` if available, else a
deterministic lexical fallback (`difflib` ratio) — which is flagged, because
similarity is not equivalence.

### *class* creel.verify.SetMatch(key=None, threshold=1.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Set-based precision/recall/F1 over (canonicalised) collections.

`key` maps each item to a hashable canonical form before comparing (so dicts
or fuzzy items can be aligned). `score` is the F1.

### *class* creel.verify.Verdict(score, passed, reason='', details=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of a verification: a normalised score plus an audit trail.

#### to_dict()

Serialise to a plain dict (reasons retained for audit).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.verify.VerificationContext(element_type=None, spec=None, services=dict(), config=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Optional context a verifier may consult (element schema, services, config).

`services` carries injected dependencies such as an LLM `"judge"` (which
must differ from the extractor model — D9) or an `"embedder"` for semantic
similarity. `element_type`/`spec` let a verifier read the schema (e.g. to
seed an `llm_rubric` from a `description`).

### *class* creel.verify.Verifier(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

A strategy that scores an `actual` value against an `expected` one.

### creel.verify.available_verifiers()

Return the sorted names of all registered verifiers (incl. entry points).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### creel.verify.build_verifier(name, \*\*config)

Instantiate the named verifier with its `config`.

* **Return type:**
  [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)

### creel.verify.register_verifier(name)

Decorator registering a verifier *factory* under `name`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]], [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]]

### creel.verify.schema_description_verifier(element_type, `*`, threshold=0.5)

Build the default `llm_rubric` for an element, seeded from its `description`.

This is the schema-as-verifier default: the same `description` that drives the
schema-as-extractor also becomes the grading criterion.

* **Return type:**
  [`LLMRubric`](_autosummary/creel.verify.rubric.html.md#creel.verify.rubric.LLMRubric)

### Modules

| [`graph_match`](_autosummary/creel.verify.graph_match.html.md#module-creel.verify.graph_match)   | `graph_match` — compare a whole extracted graph to an expected one.                |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`kinds`](_autosummary/creel.verify.kinds.html.md#module-creel.verify.kinds)               | The verifier-kind taxonomy — pick the comparison that matches the field's nature.  |
| [`protocol`](_autosummary/creel.verify.protocol.html.md#module-creel.verify.protocol)         | The verifier contract — the evaluation-time dual of the extractor contract.        |
| [`registry`](_autosummary/creel.verify.registry.html.md#module-creel.verify.registry)         | Verifier discovery: a decorator registry + entry points (group `creel.verifiers`). |
| [`rubric`](_autosummary/creel.verify.rubric.html.md#module-creel.verify.rubric)             | `llm_rubric` — a verifier defined purely by natural-language instructions.         |


# _autosummary/creel.verify.graph_match.html.md

# creel.verify.graph_match

`graph_match` — compare a whole extracted graph to an expected one.

Per decision D9 this is **decomposable partial credit**, not all-or-nothing: it
scores nodes and edges with set-based precision/recall/F1 (after canonicalisation)
*and* scores the attributes of matched elements with per-attribute sub-verifiers
(`numeric_tolerance` for amounts, `normalized` for strings, …). The overall
score is a weighted blend, and `details` carries a full breakdown for audit.

Nodes are matched by id (creel’s ids are deterministic, so a correct extraction and
the expected graph share them). Edges are matched by their canonical key
`(type, source, target)` with greedy best-attribute alignment for parallel edges.

### Classes

| [`GraphMatch`](_autosummary/creel.verify.graph_match.html.md#creel.verify.graph_match.GraphMatch)([spec, attribute_verifiers, ...])   | Score an `actual` `Graph` against an `expected` one (partial credit).   |
|-------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------|

### *class* creel.verify.graph_match.GraphMatch(spec=None, attribute_verifiers=dict(), node_weight=1.0, edge_weight=1.0, attr_weight=1.0, threshold=0.8)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Score an `actual` `Graph` against an `expected` one (partial credit).


# _autosummary/creel.verify.kinds.html.md

# creel.verify.kinds

The verifier-kind taxonomy — pick the comparison that matches the field’s nature.

These parallel the node/edge/attribute taxonomy (decision D9). The rule: use the
*cheapest verifier that is right* — `exact` only where exactness is correct,
`numeric_tolerance` for amounts/indicator values, `set_match` for unordered
collections, `schema_constraint` for no-gold property checks, `semantic_similarity`
or `llm_rubric` (see [`creel.verify.rubric`](_autosummary/creel.verify.rubric.html.md#module-creel.verify.rubric)) for free text, and `composite`
to weight several together.

Each kind is a callable verifier; each is registered so a binding can name it.
`graph_match` (whole-graph comparison) lives in [`creel.verify.graph_match`](_autosummary/creel.verify.graph_match.html.md#module-creel.verify.graph_match).

### Classes

| [`Composite`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.Composite)([components, threshold])               | Weighted combination of named sub-verifiers (promptfoo-style).               |
|---------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`ExactMatch`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.ExactMatch)()                                     | `score=1.0` iff `actual == expected`; else `0.0`.                            |
| [`NormalizedMatch`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.NormalizedMatch)([casefold, strip, collapse_ws])  | Equality after normalising strings (casefold / strip / collapse whitespace). |
| [`NumericTolerance`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.NumericTolerance)([abs_tol, rel_tol])             | Compare numbers within an absolute and/or relative tolerance.                |
| [`SchemaConstraint`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.SchemaConstraint)([spec, predicate, description]) | Property-based check with **no expected value** — validates `actual` itself. |
| [`SemanticSimilarity`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.SemanticSimilarity)([threshold])                  | Similarity of free text.                                                     |
| [`SetMatch`](_autosummary/creel.verify.kinds.html.md#creel.verify.kinds.SetMatch)([key, threshold])                       | Set-based precision/recall/F1 over (canonicalised) collections.              |

### *class* creel.verify.kinds.Composite(components=tuple(), threshold=0.5)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Weighted combination of named sub-verifiers (promptfoo-style).

### *class* creel.verify.kinds.ExactMatch

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

`score=1.0` iff `actual == expected`; else `0.0`. The auditable default.

### *class* creel.verify.kinds.NormalizedMatch(casefold=True, strip=True, collapse_ws=True)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Equality after normalising strings (casefold / strip / collapse whitespace).

### *class* creel.verify.kinds.NumericTolerance(abs_tol=0.0, rel_tol=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Compare numbers within an absolute and/or relative tolerance.

For funding amounts and indicator values on edges — a brittle `==` would
spuriously fail on `1000000` vs `1000000.0` or rounding.

### *class* creel.verify.kinds.SchemaConstraint(spec=None, predicate=None, description='schema constraint')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Property-based check with **no expected value** — validates `actual` itself.

Pass either a [`GraphSpec`](_autosummary/creel.spec.model.html.md#creel.spec.model.GraphSpec) (validates a graph against the
grammar) or a `predicate(actual) -> bool` with a `description`.

### *class* creel.verify.kinds.SemanticSimilarity(threshold=0.8)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Similarity of free text. Uses an injected `embedder` if available, else a
deterministic lexical fallback (`difflib` ratio) — which is flagged, because
similarity is not equivalence.

### *class* creel.verify.kinds.SetMatch(key=None, threshold=1.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Set-based precision/recall/F1 over (canonicalised) collections.

`key` maps each item to a hashable canonical form before comparing (so dicts
or fuzzy items can be aligned). `score` is the F1.


# _autosummary/creel.verify.protocol.html.md

# creel.verify.protocol

The verifier contract — the evaluation-time dual of the extractor contract.

The user-emphasized principle (decision D9): comparing an *actual* extraction to an
*expected* one is **not** a hardcoded equality check, but a pluggable
[`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier) — and many verifiers are fully defined by natural-language
instructions to an LLM (see [`creel.verify.rubric`](_autosummary/creel.verify.rubric.html.md#module-creel.verify.rubric)).

A [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier) is any callable `(actual, expected, *, context) -> Verdict`,
mirroring the callable [`Extractor`](_autosummary/creel.html.md#creel.Extractor). Every verdict is
a normalised `score` in `[0, 1]` plus a boolean `passed`, an auditable
`reason` (mandatory for LLM judges), and structured `details` (per-component
scores, matched pairs) — the exact shape the whole eval ecosystem converged on.

### Functions

| [`passed_at`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.passed_at)(score, threshold)   | Helper: `True` iff `score >= threshold` (used uniformly by all kinds).   |
|--------------------------------------------------------------------------------|--------------------------------------------------------------------------|

### Classes

| [`Verdict`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verdict)(score, passed[, reason, details])      | The result of a verification: a normalised score plus an audit trail.       |
|-------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`VerificationContext`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.VerificationContext)([element_type, spec, ...]) | Optional context a verifier may consult (element schema, services, config). |
| [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)(\*args, \*\*kwargs)                   | A strategy that scores an `actual` value against an `expected` one.         |

### *class* creel.verify.protocol.Verdict(score, passed, reason='', details=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of a verification: a normalised score plus an audit trail.

#### to_dict()

Serialise to a plain dict (reasons retained for audit).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* creel.verify.protocol.VerificationContext(element_type=None, spec=None, services=dict(), config=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Optional context a verifier may consult (element schema, services, config).

`services` carries injected dependencies such as an LLM `"judge"` (which
must differ from the extractor model — D9) or an `"embedder"` for semantic
similarity. `element_type`/`spec` let a verifier read the schema (e.g. to
seed an `llm_rubric` from a `description`).

### *class* creel.verify.protocol.Verifier(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

A strategy that scores an `actual` value against an `expected` one.

### creel.verify.protocol.passed_at(score, threshold)

Helper: `True` iff `score >= threshold` (used uniformly by all kinds).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/creel.verify.registry.html.md

# creel.verify.registry

Verifier discovery: a decorator registry + entry points (group `creel.verifiers`).

Mirrors `creel.extract.registry` (decision D12). A registered factory is
`(**config) -> Verifier`.

### Functions

| [`available_verifiers`](_autosummary/creel.verify.registry.html.md#creel.verify.registry.available_verifiers)()            | Return the sorted names of all registered verifiers (incl.                     |
|-----------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`build_verifier`](_autosummary/creel.verify.registry.html.md#creel.verify.registry.build_verifier)(name, \*\*config) | Instantiate the named verifier with its `config`.                              |
| [`get_verifier_factory`](_autosummary/creel.verify.registry.html.md#creel.verify.registry.get_verifier_factory)(name)       | Return the registered factory for `name` (loading entry points on first miss). |
| [`register_verifier`](_autosummary/creel.verify.registry.html.md#creel.verify.registry.register_verifier)(name)          | Decorator registering a verifier *factory* under `name`.                       |

### creel.verify.registry.available_verifiers()

Return the sorted names of all registered verifiers (incl. entry points).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### creel.verify.registry.build_verifier(name, \*\*config)

Instantiate the named verifier with its `config`.

* **Return type:**
  [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)

### creel.verify.registry.get_verifier_factory(name)

Return the registered factory for `name` (loading entry points on first miss).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]

### creel.verify.registry.register_verifier(name)

Decorator registering a verifier *factory* under `name`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]], [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Verifier`](_autosummary/creel.verify.protocol.html.md#creel.verify.protocol.Verifier)]]


# _autosummary/creel.verify.rubric.html.md

# creel.verify.rubric

`llm_rubric` — a verifier defined purely by natural-language instructions.

This is the capability the user emphasised: a verifier that is *fully specified by
instructions to an LLM*, which judges robustly where a hardcoded comparison cannot
(decision D9). It follows the G-Eval shape — a criterion (optionally expanded into
chain-of-thought eval steps) form-filled into a normalised `[0, 1]` score with a
mandatory `reason`.

The judge model is **injected** via `context.services["judge"]` so the core never
pins a provider SDK, the call is testable with a fake judge, and the **judge can be
held distinct from the extractor model** (self-preference-bias mitigation). The
default rubric is \*seeded from the element’s own schema 

```
``
```

description\`\`\* — the dual
of schema-as-extractor (schema-as-verifier).

A judge is any callable `(prompt: str) -> {"score": float, "reason": str}` (a raw
JSON string with those keys is also accepted).

### Functions

| [`schema_description_verifier`](_autosummary/creel.verify.rubric.html.md#creel.verify.rubric.schema_description_verifier)(element_type, \*)   | Build the default `llm_rubric` for an element, seeded from its `description`.   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|

### Classes

| [`LLMRubric`](_autosummary/creel.verify.rubric.html.md#creel.verify.rubric.LLMRubric)(criterion[, threshold, ...])   | Grade `actual` (optionally against `expected`) by a natural-language criterion.   |
|-------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### *class* creel.verify.rubric.LLMRubric(criterion, threshold=0.5, reference_free=False, instructions=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Grade `actual` (optionally against `expected`) by a natural-language criterion.

Set `reference_free=True` to grade `actual` against the criterion alone (no
gold value). `threshold` sets the pass bar.

### creel.verify.rubric.schema_description_verifier(element_type, `*`, threshold=0.5)

Build the default `llm_rubric` for an element, seeded from its `description`.

This is the schema-as-verifier default: the same `description` that drives the
schema-as-extractor also becomes the grading criterion.

* **Return type:**
  [`LLMRubric`](_autosummary/creel.verify.rubric.html.md#creel.verify.rubric.LLMRubric)


# _autosummary/creel.view.html.md

# creel.view

Projections of the graph into views — “one model, many views” (decision D15).

These are *not* renderers; they are deterministic, dependency-free projections of the
canonical graph into the shapes downstream consumers and tools want: flat records
and per-type tables (for DataFrames/reports), DOT and Mermaid (zero-config
visualisation), and Cytoscape.js elements (the reference interactive view). Concrete
renderers (PNG/PPTX/HTML) live in consumer packages on top of these.

All projections are deterministic (nodes/edges id-sorted) so output is stable and
git-diffable.

### Functions

| [`to_cytoscape`](_autosummary/creel.view.html.md#creel.view.to_cytoscape)(graph)                 | Project to Cytoscape.js `elements` (the reference interactive-view shape).      |
|--------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`to_dot`](_autosummary/creel.view.html.md#creel.view.to_dot)(graph, \*[, label_attr])     | Render the graph as Graphviz DOT (a directed multigraph).                       |
| [`to_embedding_records`](_autosummary/creel.view.html.md#creel.view.to_embedding_records)(graph)         | RAG-readiness: one `{"id","kind","type","text"}` record per element (EPIC 8.1). |
| [`to_mermaid`](_autosummary/creel.view.html.md#creel.view.to_mermaid)(graph, \*[, label_attr]) | Render the graph as a Mermaid `flowchart` (ids aliased to be Mermaid-safe).     |
| [`to_node_edge_records`](_autosummary/creel.view.html.md#creel.view.to_node_edge_records)(graph)         | Flatten the graph to `{"nodes": [...], "edges": [...]}` of plain records.       |
| [`to_table`](_autosummary/creel.view.html.md#creel.view.to_table)(graph, type_id)            | Rows for a single node-type *or* edge-type — one record per element.            |

### creel.view.to_cytoscape(graph)

Project to Cytoscape.js `elements` (the reference interactive-view shape).

Node `data` is near-isomorphic to the canonical node object, which is why
Cytoscape is the natural default interactive view (decision D15).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### creel.view.to_dot(graph, `*`, label_attr=None)

Render the graph as Graphviz DOT (a directed multigraph).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.view.to_embedding_records(graph)

RAG-readiness: one `{"id","kind","type","text"}` record per element (EPIC 8.1).

`text` is a compact natural-language rendering of the element (type + attributes;
for edges, the relation and its endpoints) suitable for embedding into a vector
index, so the extracted graph flows into graph+vector RAG without coupling.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### creel.view.to_mermaid(graph, `*`, label_attr=None)

Render the graph as a Mermaid `flowchart` (ids aliased to be Mermaid-safe).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### creel.view.to_node_edge_records(graph)

Flatten the graph to `{"nodes": [...], "edges": [...]}` of plain records.

Each node record is `{"id", "types", **attributes}`; each edge record is
`{"id", "type", "source", "target", **attributes}`. Ideal input for a
DataFrame, a table renderer, or a CSV export.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]

### creel.view.to_table(graph, type_id)

Rows for a single node-type *or* edge-type — one record per element.

Returns node rows if `type_id` is a node-type present in the graph, else edge
rows for that edge-type (else an empty list).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]


# ai-agents.html.md

# For AI agents

`creel` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `creel-ai`

Use a real LLM with creel — wire an injected LLM client, run AI-powered graph extraction, and judge/resolve with a model. Use when the user wants schema-as-extractor extraction, to inject an LLM client (services={‘llm’: aix_client()} or anthropic_client()), the (‘llm’, {}) binding, an LLM judge for llm_rubric verification, LLM entity resolution, self-consistency policy, or to test LLM code with a fake client. Triggers on “use a real LLM with creel”, “extract with an LLM / GPT / Claude”, “schema-as-extractor”, “inject an LLM client”, “aix_client / anthropic_client”, “services={‘llm’:…}”, “the (‘llm’,{}) binding”, “LLM as a judge”, “LLM entity resolution”, “self-consistency voting”, “ExtractionPolicy”, “AI-powered graph extraction”, “fake LLM client for tests”. The LLM is a swappable strategy — no provider SDK lives in creel’s core.

```bash
gh skill install thorwhalen/creel creel-ai --agent claude-code
```

Source: [`creel/data/skills/creel-ai`](https://github.com/thorwhalen/creel/tree/HEAD/creel/data/skills/creel-ai) (bundled with the pip package).

### `creel-bindings`

Write creel bindings: map each grammar element to an extractor strategy. Use when you need to choose an extractor strategy for a node-type or edge-type, decide pattern vs query vs LLM extraction, write regex_node/regex_edge over prose, or table_map/sql/json_query over structured sources. Covers the binding mental model ({element_id: (strategy, params)} or a bare callable), id templates and casts, endpoint templates for edges, exclude_groups, cluster bindings (cluster_llm), registering a custom extractor strategy, and how unbound elements behave (on_missing_binding). Trigger on: map grammar elements to extractors, route prose to regex and tables to query, bind a funds/measures edge, derive node ids, id_template/id_from, register_extractor a custom strategy, cluster_llm one-pass extraction, on_missing_binding, fix a binding error.

```bash
gh skill install thorwhalen/creel creel-bindings --agent claude-code
```

Source: [`creel/data/skills/creel-bindings`](https://github.com/thorwhalen/creel/tree/HEAD/creel/data/skills/creel-bindings) (bundled with the pip package).

### `creel-evaluation`

Evaluate / verify a creel extraction — the answer to “is this extraction correct?” is a pluggable Verifier, NOT a hardcoded == . Use when you need to score extraction quality, compare an actual graph to an expected_graph, build a test corpus, or pick the right comparison per attribute. Covers the verifier-kind taxonomy (exact, normalized, numeric_tolerance, set_match, schema_constraint, semantic_similarity, composite), graph_match (decomposable partial credit with a structured mismatch report), and llm_rubric (a verifier defined by a natural-language criterion, graded by an injected LLM judge). Keywords: pluggable Verifier not equality, graph_match partial credit, numeric_tolerance, semantic similarity, natural-language LLM rubric verifier, score extraction quality.

```bash
gh skill install thorwhalen/creel creel-evaluation --agent claude-code
```

Source: [`creel/data/skills/creel-evaluation`](https://github.com/thorwhalen/creel/tree/HEAD/creel/data/skills/creel-evaluation) (bundled with the pip package).

### `creel-extract`

Extract a typed property graph from messy sources with creel. Use when the user wants to turn prose, tables, JSON, or PDFs/documents into a clean, typed graph — i.e. run extract(), build a property graph, go sources->graph, use the creel facade, or get started with creel. Triggers on “extract a graph from documents”, “build a knowledge/property graph with creel”, “creel quickstart”, “how do I call extract()”, “sources to graph”, “turn this prose/table/JSON into a typed graph”, “ingest a folder of files/PDFs into a graph”, “the one-call creel workflow”. This is the ENTRY/orchestrator skill: it covers the end-to-end extract(sources, graph_spec, extractors) -> graph call, its keyword args (services, on_missing_binding, resolve, cache), and how to read the returned Graph (nodes, edges, evidence, report, validate_graph, to_canonical_json). Hand off to creel-grammar, creel-bindings, creel-ai, creel-evaluation, creel-projections for the deeper pieces.

```bash
gh skill install thorwhalen/creel creel-extract --agent claude-code
```

Source: [`creel/data/skills/creel-extract`](https://github.com/thorwhalen/creel/tree/HEAD/creel/data/skills/creel-extract) (bundled with the pip package).

### `creel-grammar`

Use when you need to define a creel grammar (a GraphSpec) — the typed schema for the graph you want to extract. Covers declaring node-types and edge-types with AttrSchema attributes; first-class edges that carry their own typed attributes (a funds edge with amount/currency); attribute options (required, range, enum, minimum/maximum, pattern, multivalued, description); reusable EnumDef value-sets and named ranges; inheritance via is_a/abstract/mixins; validating a grammar (validate_spec) and an instance graph (validate_graph); and optionally authoring in LinkML to generate JSON-Schema or Pydantic. Trigger on “define a creel grammar”, “declare node-types and edge-types”, “typed attributes on edges”, “enums/ranges/inheritance for graph extraction”, “schema for graph extraction”, “LinkML authoring”, or “validate a spec”.

```bash
gh skill install thorwhalen/creel creel-grammar --agent claude-code
```

Source: [`creel/data/skills/creel-grammar`](https://github.com/thorwhalen/creel/tree/HEAD/creel/data/skills/creel-grammar) (bundled with the pip package).

### `creel-projections`

Project/transform a creel graph into everything downstream — persist, query, view, export, annotate are all projections of the one graph, never engine features. Use after you have a Graph and want to clean it up or get it OUT. Covers entity resolution (merge duplicate/same-entity nodes via Normalize/Registry/LLM/Cascade resolvers, the resolve= facade arg, or resolve_graph); the reify/unreify toggle (attributed edge ⇄ relation node when it goes n-ary, losslessly); view projections (to_node_edge_records/to_table/to_dot/to_mermaid/to_cytoscape); export adapters (to_jgf/to_graphml/to_cypher/to_turtle — GraphML, JGF, parameterized Cypher for Neo4j, RDF-star Turtle); the annotate/render contract; and trace (per-attribute grounding, TraceIndex reverse lookup, reanchor to source span). Triggers on “merge duplicate nodes”, “entity resolution”, “reify edge to node”, “view as Mermaid/DOT/Cytoscape”, “export to GraphML/Cypher/RDF/Turtle”, “annotate a graph”, “trace a value to its source span”, “downstream rendering”.

```bash
gh skill install thorwhalen/creel creel-projections --agent claude-code
```

Source: [`creel/data/skills/creel-projections`](https://github.com/thorwhalen/creel/tree/HEAD/creel/data/skills/creel-projections) (bundled with the pip package).

### `creel-architecture`

Use when working anywhere inside the creel package internals — the source-to-graph extraction engine. Covers the architecture map (layers/modules), the 15 design decisions D1–D15, the key Protocol interfaces, the canonical JSON contract, the two-layer (grammar vs bindings) join, and where each choice is justified in the research. Trigger when adding/changing core modules, wiring the extract() facade, the graph model, the spec/grammar layer, or canonical JSON; or when a design question needs the authoritative answer.

```bash
gh skill install thorwhalen/creel creel-architecture --agent claude-code
```

Source: [`skills/creel-architecture`](https://github.com/thorwhalen/creel/tree/HEAD/skills/creel-architecture).

### `creel-eval`

Use when building or extending creel’s evaluation/verification subsystem, or when writing tests for extraction. Covers the Verifier Protocol, the verifier-kind taxonomy (exact/normalized/numeric_tolerance/set_match/graph_match/schema_constraint/semantic_similarity/llm_rubric/composite), how an LLM-instruction (G-Eval) verifier is specified and run, the test-corpus layout ({sources, expected_graph, verifier_overrides?}), per-element→per-type→per-graph score roll-up, and the rule that comparisons are pluggable verifiers — NOT hardcoded equality. Trigger on work in creel/verify/, the eval runner, the RBM corpus, or any extraction test.

```bash
gh skill install thorwhalen/creel creel-eval --agent claude-code
```

Source: [`skills/creel-eval`](https://github.com/thorwhalen/creel/tree/HEAD/skills/creel-eval).

### `creel-extractors`

Use when adding, changing, or wiring an extraction strategy in creel — the pluggable mechanisms that detect and pull a graph element’s value(s) from sources. Covers the Extractor Protocol, the three strategy families (LLM/NL-description, query over structured sources, pattern/function), the registry + entry points, the schema-as-extractor default, the bindings→join→facade flow, and how every extraction attaches an evidence record (provenance + grounding + confidence). Trigger on work in creel/extract/, bindings.py, join.py, facade.py, or evidence.py.

```bash
gh skill install thorwhalen/creel creel-extractors --agent claude-code
```

Source: [`skills/creel-extractors`](https://github.com/thorwhalen/creel/tree/HEAD/skills/creel-extractors).

### `creel-ingestion`

Use when building or changing creel’s document ingestion layer — turning raw files (PDF, DOCX, XLSX, HTML, Markdown, images) into Sources the extractors consume. Covers the route-by-format + quality-gate escalation strategy, the structure-preserving local default (Docling), grounding/provenance requirements (page/cell/char-span/bbox), the permissive-license discipline, and when to escalate to OCR/VLM or a multimodal model (Claude native PDF + Citations). Trigger on work in creel/ingest/, file loaders, format handling, OCR, or document parsing. Authoritative source: misc/docs/research/13-document-ingestion.md and decision D-OP7.

```bash
gh skill install thorwhalen/creel creel-ingestion --agent claude-code
```

Source: [`skills/creel-ingestion`](https://github.com/thorwhalen/creel/tree/HEAD/skills/creel-ingestion).

The bundled skills are also on disk after `pip install creel`, under the package’s `data/skills/` directory; link them into an agent without network access with `skill link-skills <that directory>`.

## Instruction files

Files agents read before working in this repository.

- [`.claude/CLAUDE.md`](https://github.com/thorwhalen/creel/tree/HEAD/.claude/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://thorwhalen.github.io/creel/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`creel.md`](https://thorwhalen.github.io/creel/creel.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://thorwhalen.github.io/creel/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-23 19:27 UTC** from commit 76977a8 on branch main, for **creel 0.1.7** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.7) is behind the latest release on PyPI (0.1.8): `pip install creel` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 76977a83e434aca3f2a9616052e408430423d6bb |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/creel      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/creel                                                              |
| Run          | 51418492531                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 76977a83e434aca3f2a9616052e408430423d6bb (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                           |
|---------------|---------------------------|
| theme         | auto (Sphinx theme furo)  |
| accent        | #006981                   |
| api_generator | autosummary               |
| ignore        | tests/, scrap/, examples/ |
| agent_outputs | true                      |
| aggregates    | md                        |
| ai_artifacts  | true                      |

## Package on PyPI

Latest release: 0.1.8, newer than the documented version (0.1.7).

## Reproduce

```bash
git clone https://github.com/thorwhalen/creel && cd creel
git checkout 76977a83e434aca3f2a9616052e408430423d6bb
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


