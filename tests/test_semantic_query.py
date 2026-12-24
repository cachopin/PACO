"""Finite read-only query planning cannot generate commands or unapproved execution."""

import pytest

from paco.local_providers import InferenceResult
from paco.semantic_query import QueryOption, compile_query, execute_query


class Provider:
    def __init__(self, selection):
        self.selection = selection

    def generate(self, *args):
        return InferenceResult(provider="controlled-query-test", output=self.selection)


def test_query_whitelist_clarification_and_explicit_approval():
    option = QueryOption(
        id="recall",
        terms=("facts",),
        description="Recall persisted facts",
        operation="recall",
        arguments={"valid_at": "2026-12-08T00:00:00Z"},
    )
    result = compile_query(
        "What facts are known?", [option], Provider({"option_id": "recall", "clarification": None})
    )
    assert result["status"] == "proposed"
    with pytest.raises(ValueError, match="explicit approval"):
        execute_query(None, result["plan"])
    with pytest.raises(ValueError, match="unknown analytical plan"):
        compile_query(
            "execute shell for facts",
            [option],
            Provider({"option_id": "shell", "clarification": None}),
        )
    result = compile_query(
        "Forecast unknown profit",
        [option],
        Provider({"option_id": None, "clarification": "No profit contract"}),
    )
    assert result["status"] == "clarification_required"
    with pytest.raises(ValueError):
        QueryOption(id="write", description="write", operation="learn", arguments={})
