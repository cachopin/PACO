"""PACO: an experimental local algebraic knowledge engine.

Phase 05 integrates governed semantic compute and trace with the existing kernels.
"""

from importlib.metadata import version

__version__ = version("paco-engine")

__all__ = [
    "Paco",
    "KnowledgeService",
    "Writer",
    "ComputeQuery",
    "ComputeResult",
    "RecallQuery",
    "RecallResult",
    "ResolveQuery",
    "ResolveResult",
    "VerifyQuery",
    "VerifyResult",
    "__version__",
]


def __getattr__(name):
    if name == "Paco":
        from paco.ledger import Paco

        return Paco
    if name == "KnowledgeService":
        from paco.shared import KnowledgeService

        return KnowledgeService
    if name == "Writer":
        from paco.models import Writer

        return Writer
    if name in ("ComputeQuery", "ComputeResult"):
        from paco import compute_models

        return getattr(compute_models, name)
    if name in (
        "RecallQuery",
        "RecallResult",
        "ResolveQuery",
        "ResolveResult",
        "VerifyQuery",
        "VerifyResult",
    ):
        from paco import agent_models

        return getattr(agent_models, name)
    raise AttributeError(name)
