"""The facade: ``extract(sources, graph_spec, extractors) -> graph``.

This is creel's single public entry point and the embodiment of the whole package
(decisions D5/D7/D11). It:

1. normalises the flexible ``sources`` and ``extractors`` arguments;
2. equijoins the grammar with the extractor bindings into a runnable plan;
3. maps each resolved extractor over the sources (embarrassingly parallel in
   principle; run sequentially here for determinism and simplicity);
4. assembles the results into a Labeled Property Graph — nodes first, then the
   edges that reference them, by node id or by name — attaching each element's
   evidence to the separable audit sidecar;
5. returns the graph (the single source of truth), with ``graph.evidence`` and
   ``graph.report`` carrying the joinable audit/diagnostic layers.

Value-level constraint checking and faithfulness verification are the job of the
verifier subsystem (decision D6), not of the facade.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Optional, Union

from creel.bindings import ExtractorBindings, coerce_bindings
from creel.extract.cache import Cache, NullCache
from creel.extract.protocol import ExtractedEdge, ExtractionContext
from creel.extract.transforms import slug
from creel.graph.model import Graph, Node
from creel.join import ResolvedPlan, SchemaAsExtractor, join
from creel.sources import SourcesArg, coerce_sources
from creel.spec.model import GraphSpec

# on_missing_binding policies
SCHEMA_AS_EXTRACTOR = "schema_as_extractor"
SKIP = "skip"
ERROR = "error"


def extract(
    sources: SourcesArg,
    graph_spec: GraphSpec,
    extractors: Union[ExtractorBindings, Mapping, None] = None,
    *,
    cache: Optional[Cache] = None,
    services: Optional[Mapping[str, Any]] = None,
    on_missing_binding: str = SCHEMA_AS_EXTRACTOR,
    schema_as_extractor: Optional[SchemaAsExtractor] = None,
    resolve: Any = None,
) -> Graph:
    """Read ``sources``, populate the graph described by ``graph_spec``, return it.

    Args (beyond the 3rd, keyword-only):
        cache: a :class:`~creel.extract.cache.Cache` for expensive extractor calls.
        services: injected dependencies (e.g. an LLM client under key ``"llm"``).
        on_missing_binding: what to do for grammar elements with no extractor —
            ``"schema_as_extractor"`` (use the ``schema_as_extractor`` factory if
            available, else skip), ``"skip"``, or ``"error"``.
        schema_as_extractor: factory ``(element_type, spec) -> Extractor`` used for
            unbound elements (provided by the LLM strategy layer; ``None`` here).
        resolve: an optional :class:`~creel.resolve.Resolver`. If given, run entity
            resolution (merge same-entity nodes + remap edges) as a post-extraction
            pass — required for messy multi-source corpora (decision #14).

    Returns:
        A :class:`~creel.graph.model.Graph` (the SSOT). ``graph.evidence`` maps
        element id → evidence record; ``graph.report`` holds run diagnostics.
    """
    bundle = coerce_sources(sources)
    bindings = coerce_bindings(extractors)
    cache = cache or NullCache()
    services = dict(services or {})

    fallback = None
    default_llm_fallback = False
    if on_missing_binding == SCHEMA_AS_EXTRACTOR:
        if schema_as_extractor is None:
            # Default: the schema-as-extractor LLM strategy. Lazy import to keep core
            # import light.
            from creel.extract.llm import schema_as_extractor as _llm_fallback

            schema_as_extractor = _llm_fallback
            default_llm_fallback = True
        fallback = schema_as_extractor
    plan = join(graph_spec, bindings, schema_as_extractor=fallback)

    if plan.unbound and on_missing_binding == ERROR:
        raise ValueError(f"no extractor bound for elements: {list(plan.unbound)}")
    if default_llm_fallback and "llm" not in services:
        # Elements routed to the default schema-as-extractor LLM fallback need a
        # client; fail early and actionably rather than deep inside the extractor.
        routed = [
            s.element_id
            for s in plan.steps
            if s.binding_source == "schema_as_extractor"
        ]
        if routed:
            raise ValueError(
                f"elements {routed} have no extractor binding, and the default "
                f"schema-as-extractor fallback needs an LLM client at services['llm']. Either "
                f"bind those elements, inject a client (e.g. services={{'llm': aix_client()}}), "
                f"or pass on_missing_binding='skip'."
            )

    graph = Graph()
    graph.report["unbound_elements"] = list(plan.unbound)
    _run_plan(plan, bundle, graph_spec, cache, services, graph)
    if resolve is not None:
        from creel.resolve import resolve_graph

        unbound = graph.report.get("unbound_elements", [])
        graph = resolve_graph(graph, resolve)
        graph.report.setdefault("unbound_elements", unbound)
    return graph


def _names(node: Node) -> set[str]:
    """The names a relation may give a node, slugged: its id's, and what identifies it.

    What identifies a node is its ``name`` and its first attribute, from which the LLM
    strategy makes its id.
    """
    first = next(iter(node.attributes.values()), None)
    named = [node.id.partition(":")[2], node.attributes.get("name"), first]
    return {slug(n) for n in named if _has_name(n)}


def _has_name(value: Any) -> bool:
    return value is not None and any(ch.isalnum() for ch in str(value))


class _Endpoints:
    """Finds the node an edge's end refers to: by id, else by a name only one node has."""

    def __init__(self, graph: Graph, spec: GraphSpec):
        self._graph, self._spec = graph, spec
        self._by_name: dict[str, list[Node]] = defaultdict(list)
        for node in graph.nodes():
            for name in _names(node):
                self._by_name[name].append(node)

    def find(self, ref: str, type_id: Optional[str]) -> list[str]:
        """The ids of the nodes ``ref`` may mean, of type ``type_id`` when it is given."""
        if self._graph.has_node(ref):
            return [ref]
        if not _has_name(ref):
            return []
        return [
            node.id
            for node in self._by_name.get(slug(ref), ())
            if type_id is None
            or any(self._spec.is_subtype(t, type_id) for t in node.types)
        ]

    def of(self, edge: ExtractedEdge) -> tuple[list[str], list[str]]:
        """The candidate nodes for the two ends of ``edge``."""
        edge_type = self._spec.edge_type(edge.type)
        return (
            self.find(edge.source, getattr(edge_type, "subject_type", None)),
            self.find(edge.target, getattr(edge_type, "object_type", None)),
        )


def _run_plan(
    plan: ResolvedPlan,
    bundle,
    graph_spec: GraphSpec,
    cache: Cache,
    services: Mapping[str, Any],
    graph: Graph,
) -> None:
    """Execute every step, then assemble nodes-before-edges into ``graph``."""
    all_nodes = []
    all_edges = []
    for step in plan.steps:
        ctx = ExtractionContext(
            element_id=step.element_id,
            element_type=step.element_type,
            sources=bundle,
            spec=graph_spec,
            cache=cache,
            services=services,
            element_types=step.element_types,
        )
        extraction = step.extractor(ctx)
        all_nodes.extend(extraction.nodes)
        all_edges.extend(extraction.edges)

    for node in all_nodes:
        graph.add_node(node.id, types=(node.type,), attributes=node.attributes)
        if node.evidence is not None:
            graph.evidence[node.id] = node.evidence

    skipped: list[dict[str, str]] = []
    endpoints = _Endpoints(graph, graph_spec)
    for edge in all_edges:
        sources, targets = endpoints.of(edge)
        if not (len(sources) == len(targets) == 1):
            is_missing = not sources or not targets
            skipped.append(
                {
                    "edge_id": edge.id,
                    "reason": "missing-endpoint" if is_missing else "ambiguous-endpoint",
                    "source": edge.source,
                    "target": edge.target,
                }
            )
            continue
        graph.add_edge(
            edge.id,
            source=sources[0],
            target=targets[0],
            type=edge.type,
            attributes=edge.attributes,
        )
        if edge.evidence is not None:
            graph.evidence[edge.id] = edge.evidence

    graph.report["skipped_edges"] = skipped
