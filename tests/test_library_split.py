"""The files that are shared with the library hegel-connect-client must not need Home Assistant."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parent.parent / "custom_components" / "hegel_connect"
SHARED = {"api", "metadata", "places"}


@pytest.mark.parametrize("name", sorted(SHARED))
def test_the_shared_files_do_not_import_home_assistant(name: str) -> None:
    """Not directly, and not through another file of the integration."""
    for node in ast.walk(ast.parse((PACKAGE / f"{name}.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules = [node.module or ""]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 1
            assert node.module in SHARED, f"{name}.py imports .{node.module}, which the library does not have"
            continue
        else:
            continue
        assert not [m for m in modules if m.split(".")[0] in ("homeassistant", "custom_components")]
