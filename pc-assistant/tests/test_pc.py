"""Testes do modo operador: permissões, confirmação, memória e integrações."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["SEVERINO_PC_DATA_DIR"] = tempfile.mkdtemp(prefix="severino-pc-test-")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, guard, integrations, memory, tools  # noqa: E402

memory.init()


def test_leitura_sempre_liberada():
    decision, _ = guard.evaluate("status_pc", {}, False)
    assert decision == "allow"


def test_acao_pede_confirmacao_mesmo_com_confirmado_do_modelo():
    decision, context = guard.evaluate(
        "abrir", {"tipo": "app", "alvo": "notepad", "confirmado": True}, False
    )
    assert decision == "confirm"
    assert context["id"]


def test_confirmacao_real_vem_do_endpoint_da_interface():
    args = {"servico": "gmail", "acao": "status"}
    first = tools.dispatch("integracao", args, operator_mode=False)
    assert first.get("precisa_confirmacao") is True

    request = memory.get_pending(first["id"])
    assert request["arguments"] == args

    result = tools.dispatch(
        "memoria", request["arguments"], operator_mode=False, user_confirmed=True
    )
    memory.drop_pending(first["id"])
    assert "precisa_confirmacao" not in result
    assert "permissao_negada" not in result


def test_avancado_exige_modo_operador():
    decision, context = guard.evaluate(
        "executar_comando", {"comando": "ipconfig"}, False
    )
    assert decision == "deny"
    assert "modo operador" in context["erro"].lower()


def test_comando_fora_da_allowlist_e_recusado():
    decision, _ = guard.evaluate(
        "executar_comando", {"comando": "Remove-Item -Recurse C:\\"}, True
    )
    assert decision == "deny"


def test_caminho_protegido_e_recusado():
    decision, _ = guard.evaluate(
        "ler_arquivo",
        {"caminho": "C:\\empresa\\01-APLICATIVOS\\01-jogo-terra-sem-olhos\\package.json"},
        False,
    )
    assert decision == "deny"


def test_memoria_persiste_fora_do_projeto():
    memory.init()
    memory.add_task("comprar café")
    textos = [item["text"] for item in memory.list_tasks()]
    assert "comprar café" in textos
    assert str(config.DB_PATH).startswith(str(config.DATA_DIR))
    assert "C:\\empresa" not in str(config.DB_PATH)


def test_integracoes_nao_conectadas_sem_vazar_segredos(monkeypatch):
    monkeypatch.delenv("SEVERINO_PC_GMAIL_CLIENT_ID", raising=False)
    monkeypatch.delenv("SEVERINO_PC_GMAIL_TOKEN_JSON", raising=False)
    result = integrations.execute("gmail", "status", {})
    assert result["conectado"] is False
    assert "não está conectada" in result["mensagem"]


def test_integracao_configurada_nao_devolve_credencial(monkeypatch):
    monkeypatch.setenv("SEVERINO_PC_GMAIL_CLIENT_ID", "id-local")
    monkeypatch.setenv("SEVERINO_PC_GMAIL_TOKEN_JSON", '{"refresh_token": "SEGREDO-ABC"}')
    result = integrations.execute("gmail", "status", {})
    assert result["conectado"] is True
    assert "SEGREDO-ABC" not in str(result)
    assert "id-local" not in str(result)


def test_integracao_nao_anuncia_acoes_nao_suportadas():
    result = integrations.execute("gmail", "enviar", {"para": "x@y.z"})
    assert result["ok"] is False
    assert result["suportado"] is False
    assert "não estão disponíveis nesta versão" in result["mensagem"]


def test_auditoria_reduz_segredos():
    from app import audit

    audit.log("integracao", {"token": "segredo", "texto": "oi"}, "deny", {"ok": False})
    content = config.AUDIT_PATH.read_text(encoding="utf-8")
    assert "segredo" not in content
    assert "***" in content
