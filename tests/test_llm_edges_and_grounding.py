"""Relations named by the model land on their nodes, and evidence names the right source.

The LLM client is injected and faked: no network.
"""

import pytest

from creel import AttrSchema, EdgeType, GraphSpec, NodeType, extract
from creel.extract.llm import LLMExtractor, items_to_extraction
from creel.extract.protocol import (
    ExtractedEdge,
    ExtractedNode,
    Extraction,
    ExtractionContext,
)
from creel.sources import Source, coerce_sources
from creel.spec.model import effective_attributes

FUNDS = EdgeType("funds", subject_type="donor", object_type="project")
SPEC = GraphSpec(
    node_types=(
        NodeType("donor", attributes=(AttrSchema("name"), AttrSchema("code"))),
        NodeType("project", attributes=(AttrSchema("title"),)),
    ),
    edge_types=(FUNDS,),
)


class FakeLLM:
    def __init__(self, **by_element):
        self.by_element = by_element

    def complete_json(self, *, prompt, schema, system=None):
        for element_id, items in self.by_element.items():
            if f"every {element_id} (" in prompt:
                return {"items": items}
        return {"items": []}


def _graph(source="Donors fund projects.", spec=SPEC, bindings=None, **by_element):
    return extract(source, spec, bindings, services={"llm": FakeLLM(**by_element)})


def _ends(graph):
    return [(e.source, e.target) for e in graph.edges_of_type("funds")]


@pytest.mark.parametrize(
    "source, target",
    [
        ("Gov X", "Water Access"),  # names, as the prompt asks
        ("gov x ", "WATER ACCESS"),
        ("donor:gov-x", "project:water-access"),  # ids
        ("donor:gov-x", "Water Access"),
        ("Gov  X", "water access"),
    ],
)
def test_a_relation_lands_on_the_nodes_it_names(source, target):
    g = _graph(
        donor=[{"name": "Gov X"}, {"name": "Gov Y"}],
        project=[{"title": "Water Access"}],
        funds=[{"_source": source, "_target": target}],
    )
    assert _ends(g) == [("donor:gov-x", "project:water-access")]
    assert g.report["skipped_edges"] == []


def test_a_name_is_looked_up_among_the_types_of_that_end():
    g = _graph(
        donor=[{"name": "Water"}],
        project=[{"title": "Water"}],
        funds=[{"_source": "Water", "_target": "Water"}],
    )
    assert _ends(g) == [("donor:water", "project:water")]


def test_two_nodes_of_one_name_are_reported_not_guessed():
    g = _graph(
        bindings={"donor": LLMExtractor(id_attribute="code")},
        donor=[{"name": "Gov X", "code": "301"}, {"name": "Gov X", "code": "302"}],
        project=[{"title": "Water"}],
        funds=[
            {"_source": "Gov X", "_target": "Water"},
            {"_source": "302", "_target": "Water"},
        ],
    )
    assert _ends(g) == [("donor:302", "project:water")]
    (skipped,) = g.report["skipped_edges"]
    assert skipped == {
        "edge_id": "funds:0",
        "reason": "ambiguous-endpoint",
        "source": "Gov X",
        "target": "Water",
    }


def _donors(*donors, source, spec=SPEC, edge="funds", id_attribute="code"):
    """Whom a relation from ``source`` lands on, and why not."""
    g = _graph(
        spec=spec,
        bindings={"donor": LLMExtractor(id_attribute=id_attribute)},
        donor=list(donors),
        project=[{"title": "Water"}],
        **{edge: [{"_source": source, "_target": "Water"}]},
    )
    ends = [e.source for e in g.edges_of_type(edge)]
    return ends, [s["reason"] for s in g.report["skipped_edges"]]


def test_names_that_differ_only_in_marks_are_told_apart():
    cs = {"name": "C++", "code": "1"}, {"name": "C#", "code": "2"}
    assert _donors(*cs, source="c#") == (["donor:2"], [])
    assert _donors(cs[0], source="C#") == ([], ["missing-endpoint"])
    assert _donors(cs[0], source="C") == ([], ["missing-endpoint"])


def test_only_what_names_a_node_is_looked_up():
    donor = {"country": "France", "name": "AFD", "code": "GX-1"}
    assert _donors(donor, source="AFD") == (["donor:gx-1"], [])
    assert _donors(donor, source="GX-1") == (["donor:gx-1"], [])
    assert _donors(donor, source="France") == ([], ["missing-endpoint"])
    unnamed = {"country": "France", "name": "", "code": "7"}
    assert _donors(unnamed, source="France") == ([], ["missing-endpoint"])


@pytest.mark.parametrize("target, found", [("Rural Roads", True), ("Kenya", False)])
def test_without_a_name_the_first_attribute_of_the_type_is_one(target, found):
    project = {"country": "Kenya", "title": "Rural Roads", "code": "P1"}
    g = _graph(
        bindings={"project": LLMExtractor(id_attribute="code")},
        donor=[{"name": "AFD"}],
        project=[project],
        funds=[{"_source": "AFD", "_target": target}],
    )
    assert _ends(g) == ([("donor:afd", "project:p1")] if found else [])


@pytest.mark.parametrize("own", [(), (AttrSchema("country"),)])
def test_an_inherited_attribute_comes_first(own):
    project = NodeType("project", attributes=(AttrSchema("title"), AttrSchema("code")))
    road = NodeType("road", is_a="project", attributes=own)
    spec = GraphSpec(node_types=(SPEC.node_types[0], project, road), edge_types=(FUNDS,))
    g = _graph(
        spec=spec,
        bindings={"road": LLMExtractor(id_attribute="code")},
        donor=[{"name": "AFD"}, {"name": "KfW"}],
        road=[{"country": "Kenya", "title": "Rural Roads", "code": "P1"}],
        funds=[
            {"_source": "AFD", "_target": "Rural Roads"},
            {"_source": "KfW", "_target": "Kenya"},
        ],
    )
    assert _ends(g) == [("donor:afd", "road:p1")]


def test_types_that_inherit_from_each_other_have_the_attributes_of_both():
    work = NodeType("work", is_a="project", attributes=(AttrSchema("title"),))
    project = NodeType("project", is_a="work", attributes=(AttrSchema("code"),))
    spec = GraphSpec(node_types=(SPEC.node_types[0], work, project), edge_types=(FUNDS,))
    assert set(effective_attributes(spec, "project")) == {"title", "code"}
    assert set(effective_attributes(spec, "work")) == {"title", "code"}
    g = _graph(
        spec=spec,
        donor=[{"name": "AFD"}],
        project=[{"title": "Water", "code": "1"}],
        funds=[{"_source": "AFD", "_target": "Water"}],
    )
    assert _ends(g) == [("donor:afd", "project:water")]


def test_a_name_that_was_left_out_is_not_replaced():
    donor = NodeType("donor", attributes=(AttrSchema("country"), AttrSchema("name")))
    spec = GraphSpec(node_types=(donor, SPEC.node_types[1]), edge_types=(FUNDS,))
    unnamed = {"country": "France", "code": "7"}
    assert _donors(unnamed, source="France", spec=spec) == ([], ["missing-endpoint"])
    assert _donors(unnamed, source="7", spec=spec) == (["donor:7"], [])


def test_a_target_that_two_nodes_have_is_not_guessed():
    twins = [{"title": "Water", "code": "1"}, {"title": "Water", "code": "2"}]
    g = _graph(
        bindings={"project": LLMExtractor(id_attribute="code")},
        donor=[{"name": "AFD"}],
        project=twins,
        funds=[{"_source": "AFD", "_target": "Water"}],
    )
    assert _ends(g) == []
    assert [s["reason"] for s in g.report["skipped_edges"]] == ["ambiguous-endpoint"]


def test_a_number_is_a_name_too():
    assert _donors({"name": "Nought", "code": 0}, source=0) == (["donor:0"], [])


def test_an_edge_type_inherits_the_types_of_its_ends():
    spec = GraphSpec(
        node_types=SPEC.node_types,
        edge_types=(FUNDS, EdgeType("cofunds", is_a="funds")),
    )
    found = _donors({"name": "X"}, source="Water", spec=spec, edge="cofunds")
    assert found == ([], ["missing-endpoint"])
    found = _donors({"name": "X", "code": "1"}, source="x", spec=spec, edge="cofunds")
    assert found == (["donor:1"], [])


def test_an_extractor_of_ids_never_lands_on_a_name():
    def projects(ctx):
        return Extraction(
            nodes=[ExtractedNode("project:7", "project", {"title": "Project 3"})]
        )

    def funds(ctx):
        return Extraction(
            edges=[
                ExtractedEdge("funds:0", "funds", "project:7", ref, {})
                for ref in ("project:3", "Project 3")
            ]
        )

    g = _graph(bindings={"project": projects, "funds": funds})
    assert _ends(g) == []
    assert [s["reason"] for s in g.report["skipped_edges"]] == ["missing-endpoint"] * 2


def test_a_cycle_of_types_ends():
    spec = GraphSpec(node_types=(NodeType("a", is_a="b"), NodeType("b", is_a="a")))
    assert spec.is_subtype("a", "b") and not spec.is_subtype("a", "c")


def test_items_without_text_sources_are_grounded_in_the_text_given():
    ctx = ExtractionContext("donor", SPEC.node_type("donor"), coerce_sources([]), SPEC)
    made = items_to_extraction([{"name": "Gov X"}], ctx.element_type, ctx, "by Gov X.")
    quote, position = made.nodes[0].evidence.grounding
    assert (position.source_id, position.start, quote.suffix) == ("source", 3, ".")


@pytest.mark.parametrize("source", ["Gov Z", "", "!!!", None])
def test_a_name_of_no_node_is_a_missing_endpoint(source):
    g = _graph(
        donor=[{"name": "Gov X", "code": "Gov Z"}, {"name": "x"}, {"name": "?"}],
        project=[{"title": "Water"}],
        funds=[{"_source": source, "_target": "Water"}],
    )
    assert _ends(g) == []
    assert [s["reason"] for s in g.report["skipped_edges"]] == ["missing-endpoint"]


def test_a_name_reaches_a_node_of_a_subtype():
    spec = GraphSpec(
        node_types=(
            NodeType("donor", attributes=(AttrSchema("name"),)),
            NodeType("agency", is_a="donor"),
            NodeType("project", attributes=(AttrSchema("title"),)),
        ),
        edge_types=(FUNDS,),
    )
    g = _graph(
        spec=spec,
        agency=[{"name": "Gov X"}],
        project=[{"title": "Water"}],
        funds=[{"_source": "Gov X", "_target": "Water"}],
    )
    assert _ends(g) == [("agency:gov-x", "project:water")]


def test_a_value_is_grounded_in_the_source_that_holds_it():
    texts = {"one": "Gov X is a donor.", "two": "So is the City of Y, since 2019."}
    g = _graph(
        [Source(k, v) for k, v in texts.items()],
        donor=[{"name": "Gov X"}, {"name": "City of Y"}],
    )
    for node, source_id, name in (
        ("donor:gov-x", "one", "Gov X"),
        ("donor:city-of-y", "two", "City of Y"),
    ):
        quote, position = g.evidence[node].grounding
        assert position.source_id == source_id
        assert texts[source_id][position.start : position.end] == name == quote.exact
        assert quote.prefix + quote.exact + quote.suffix == texts[source_id]


def test_text_across_two_sources_is_no_evidence():
    g = _graph(
        [Source("one", "ends with Gov"), Source("two", "X starts here")],
        donor=[{"name": "Gov\n\nX"}],
    )
    evidence = g.evidence["donor:gov-x"]
    assert evidence.grounding == () and evidence.confidence.verified is False


def test_a_cluster_pass_gives_names_too():
    class ClusterLLM:
        def complete_json(self, *, prompt, schema, system=None):
            return {
                "donor": [{"name": "Gov X"}],
                "project": [{"title": "Water Access"}],
                "funds": [{"_source": "Gov X", "_target": "Water Access"}],
            }

    cluster = {"strategy": "cluster_llm", "elements": ("donor", "project", "funds")}
    services = {"llm": ClusterLLM()}
    g = extract("Gov X funds Water Access.", SPEC, {"all": cluster}, services=services)
    assert _ends(g) == [("donor:gov-x", "project:water-access")]
