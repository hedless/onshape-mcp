"""Extended tool set (registered via :mod:`.registry`).

Importing this package registers all tools of its modules in ``TOOLS``.
"""

from . import (  # noqa: F401
    analysis,
    assembly,
    assembly_more,
    calc,
    config,
    documents,
    exporting,
    features,
    library,
    parts,
    printing,
    studio,
)
from .registry import TOOLS, run_tool

__all__ = ["TOOLS", "run_tool"]
