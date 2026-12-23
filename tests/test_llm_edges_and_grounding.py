"""Relations named by the model land on their nodes, and evidence names the right source.

The LLM client is injected and faked: no network.
"""

import pytest

from creel import AttrSchema, EdgeType, GraphSpec, NodeType, extract
from creel.extract.llm import LLMExtractor
from creel.sources import Source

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


@pytest.mark.parametrize("source", ["Gov Z", "", "!!!", None])
def test_a_name_of_no_node_is_a_missing_endpoint(source):
    g = _graph(
        donor=[{"name": "Gov X", "code": "Gov Z"}, {"name": "x"}],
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
        assert texts[source_id].endswith(quote.suffix) or quote.suffix
        assert quote.prefix + quote.exact + quote.suffix in texts[source_id]


def test_text_across_two_sources_is_no_evidence():
    g = _graph(
        [Source("one", "ends with Gov"), Source("two", "X starts here")],
        donor=[{"name": "Gov\n\nX"}],
    )
    evidence = g.evidence["donor:gov-x"]
    assert evidence.grounding == () and evidence.confidence.verified is False
