"""The facade: ``extract(sources, graph_spec, extractors) -> graph``.

This is creel's single public entry point and the embodiment of the whole package
(decisions D5/D7/D11). It:

1. normalises the flexible ``sources`` and ``extractors`` arguments;
2. equijoins the grammar with the extractor bindings into a runnable plan;
3. maps each resolved extractor over the sources (embarrassingly parallel in
   principle; run sequentially here for determinism and simplicity);
4. assembles the results into a Labeled Property Graph — nodes first, then the
   edges that reference them (by node id, or by name in what a language model wrote)
   — attaching each element's evidence to the separable audit sidecar;
5. returns the graph (the single source of truth), with ``graph.evidence`` and
   ``graph.report`` carrying the joinable audit/diagnostic layers.

Value-level constraint checking and faithfulness verification are the job of the
verifier subsystem (decision D6), not of the facade.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from functools import cached_property
from typing import Any, Mapping, Optional, Union

from creel.bindings import ExtractorBindings, coerce_bindings
from creel.extract.cache import Cache, NullCache
from creel.extract.protocol import ExtractedEdge, ExtractionContext
from creel.extract.transforms import slug
from creel.graph.model import Graph, Node
from creel.join import ResolvedPlan, SchemaAsExtractor, join
from creel.sources import SourcesArg, coerce_sources
from creel.spec.model import GraphSpec, effective_attributes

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


class _Endpoints:
    """Finds the node an edge's end refers to: by id, else by a name only one node has.

    A name is looked up only for the edges a language model wrote: it is asked for "the
    names/ids" of the two ends, where another extractor's endpoint is an id or a mistake.
    """

    def __init__(self, graph: Graph, spec: GraphSpec):
        self._graph, self._spec = graph, spec
        self._found: dict[tuple[str, tuple[str, ...]], list[str]] = {}

    @cached_property
    def _by_name(self) -> dict[str, list[Node]]:
        by_name = defaultdict(list)
        for node in self._graph.nodes():
            for name in self._names(node):
                by_name[name].append(node)
        return by_name

    def _names(self, node: Node) -> set[str]:
        """What a text may call ``node``: its ``name``, or when its type has no such
        attribute the first one it has; and the attribute its id was made from."""
        attributes = node.attributes
        types = [t for t in node.types if self._spec.node_type(t)]
        declared = [list(effective_attributes(self._spec, t)) for t in types]
        first = [names[0] for names in declared if names and "name" not in names]
        id_part = str(node.id).partition(":")[2]
        names = [
            attributes.get(a) for a in (["name"] if "name" in attributes else first)
        ]
        names += [
            v
            for v in attributes.values()
            if isinstance(v, (str, int)) and slug(v) == id_part
        ]
        return {key for key in map(_name_key, names) if key}

    def of(self, edge: ExtractedEdge, *, by_name: bool) -> tuple[list[str], list[str]]:
        """The ids of the nodes that the source and the target of ``edge`` may mean."""
        return (
            self._find(edge.source, edge.type, "subject_type", by_name=by_name),
            self._find(edge.target, edge.type, "object_type", by_name=by_name),
        )

    def _find(self, ref: str, edge_type: str, role: str, *, by_name: bool) -> list[str]:
        if self._graph.has_node(ref):
            return [ref]
        name = _name_key(ref)
        if not by_name or not name or self._spec.edge_type(edge_type) is None:
            return []
        type_ids = tuple(self._endpoint_types(edge_type, role))
        if (name, type_ids) not in self._found:
            self._found[name, type_ids] = [
                node.id
                for node in self._by_name.get(name, ())
                if not type_ids
                or any(
                    self._spec.is_subtype(t, u) for t in node.types for u in type_ids
                )
            ]
        return self._found[name, type_ids]

    def _endpoint_types(self, edge_type: str, role: str) -> list[str]:
        """What ``edge_type`` says of that end, or else the edge types it inherits from."""
        seen, level = set(), [edge_type]
        while level:
            types = [self._spec.edge_type(t) for t in level if t not in seen]
            seen.update(level)
            if found := [getattr(t, role) for t in types if t and getattr(t, role)]:
                return found
            level = [parent for t in types if t for parent in t.parents]
        return []


def _name_key(name: Any) -> str:
    """``name`` without its case and spacing; empty when there is nothing to read in it."""
    key = unicodedata.normalize("NFKC", "" if name is None else str(name)).casefold()
    return " ".join(key.split()) if any(ch.isalnum() for ch in key) else ""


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
        by_name = getattr(step.extractor, "endpoints_may_be_names", False)
        all_edges.extend((edge, by_name) for edge in extraction.edges)

    for node in all_nodes:
        graph.add_node(node.id, types=(node.type,), attributes=node.attributes)
        if node.evidence is not None:
            graph.evidence[node.id] = node.evidence

    skipped: list[dict[str, str]] = []
    endpoints = _Endpoints(graph, graph_spec)
    for edge, by_name in all_edges:
        sources, targets = endpoints.of(edge, by_name=by_name)
        if not (len(sources) == len(targets) == 1):
            is_missing = not sources or not targets
            skipped.append(
                {
                    "edge_id": edge.id,
                    "reason": "missing-endpoint"
                    if is_missing
                    else "ambiguous-endpoint",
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
