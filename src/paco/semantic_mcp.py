"""Opt-in bounded semantic MCP extension; original six structured tools are unchanged."""

from threading import Lock
from typing import Literal

from paco.compute_models import Model
from paco.models import Event
from paco.semantic_compiler import SemanticCompiler
from paco.semantic_models import Approval, Proposal, Source


class CompileResponse(Model):
    proposal: Proposal
    review_digest: str


class ValidationResponse(Model):
    status: Literal["valid"]
    proposed_events: int
    checkpoint: str | None
    events: list[Event]


class CommitResponse(Model):
    inserted_events: int


def register_semantic_tools(server, service, provider):
    from mcp.types import ToolAnnotations

    from paco.mcp_server import bounded

    guard = Lock()
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    write = ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
    )

    def compiler(source):
        return SemanticCompiler(service.client(source.namespace, source.writer), provider)

    @server.tool(annotations=read)
    def semantic_compile(source: Source) -> CompileResponse:
        """Propose grounded knowledge using local inference; never append ledger events."""
        with guard:
            proposal = compiler(source).compile(source)
        return bounded(CompileResponse(proposal=proposal, review_digest=proposal.review_digest))

    @server.tool(annotations=read)
    def semantic_validate(proposal: Proposal, approval: Approval) -> ValidationResponse:
        """Read-only validation of explicit reviewed mappings using ledger validators."""
        return bounded(
            ValidationResponse.model_validate(
                compiler(proposal.source).validate(proposal, approval)
            )
        )

    @server.tool(annotations=write)
    def semantic_commit(proposal: Proposal, approval: Approval) -> CommitResponse:
        """STATE CHANGING: append explicitly approved proposal at its reviewed checkpoint."""
        return CommitResponse(inserted_events=compiler(proposal.source).commit(proposal, approval))
