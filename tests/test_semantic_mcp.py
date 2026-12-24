"""Opt-in registration tests; real local-model protocol acceptance is separate."""

import asyncio

from paco.mcp_server import create_server
from paco.shared import KnowledgeService


def test_optional_semantic_schemas_preserve_default_tools():
    import jsonschema

    async def inspect():
        with KnowledgeService(":memory:") as service:
            default = await create_server(service).list_tools()
            assert len(default) == 6
            optional = await create_server(service, semantic_provider=object()).list_tools()
            assert len(optional) == 9
            for tool in optional:
                jsonschema.Draft202012Validator.check_schema(tool.inputSchema)
                assert tool.annotations.readOnlyHint == (
                    tool.name not in ("learn", "semantic_commit")
                )

    asyncio.run(inspect())
