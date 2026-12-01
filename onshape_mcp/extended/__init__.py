"""Extended tool set (registered via :mod:`.registry`).

Importing this package registers all tools of its modules in ``TOOLS``.
"""

from . import analysis, assembly, documents, features, parts  # noqa: F401
from .registry import TOOLS, run_tool

__all__ = ["TOOLS", "run_tool"]
