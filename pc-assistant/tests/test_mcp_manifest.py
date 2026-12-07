"""Manifesto MCP da estação PC (somente ferramentas já registradas)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import tools  # noqa: E402


def test_manifest_cobre_todas_as_ferramentas():
    manifest = tools.mcp_manifest()
    assert len(manifest) == len(tools.TOOL_SCHEMAS)
    assert {item["name"] for item in manifest} == {
        item["function"]["name"] for item in tools.TOOL_SCHEMAS
    }


def test_anotacoes_de_leitura_escrita():
    by_name = {item["name"]: item for item in tools.mcp_manifest()}
    assert by_name["ler_arquivo"]["annotations"]["readOnlyHint"] is True
    assert by_name["executar_comando"]["annotations"]["readOnlyHint"] is False
    assert by_name["executar_comando"]["annotations"]["requiresConfirmation"] is True
