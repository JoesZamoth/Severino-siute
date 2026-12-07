"""Política de permissões do modo operador.

Três camadas:
  - leitura/observação: sempre liberada;
  - ação comum: exige confirmação explícita;
  - automação de tela e comandos: exige a frase “modo operador” + confirmação.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import apps, config, memory

READ_ONLY = {
    "capacidades_pc",
    "status_pc",
    "listar_processos",
    "janelas_abertas",
    "ler_clipboard",
    "listar_arquivos",
    "ler_arquivo",
    "memoria",
}
CONFIRM_ONLY = {"abrir", "open_app", "definir_volume", "integracao"}
ADVANCED = {"automatizar_tela", "executar_comando"}


def is_protected(path: str) -> bool:
    parts = {part.lower() for part in Path(path).parts}
    return bool(parts & {item.lower() for item in config.PROTECTED_PARTS})


def resolve_allowed(path: str, must_exist: bool = True) -> Tuple[Optional[Path], Optional[str]]:
    """Resolve um caminho garantindo que ele fique dentro de uma pasta permitida."""
    try:
        candidate = Path(path).expanduser().resolve()
    except (OSError, RuntimeError):
        return None, "Caminho inválido."

    if is_protected(str(candidate)):
        return None, "Caminho protegido: essa área não pode ser alterada pelo agente."

    for allowed in config.ALLOWED_DIRS:
        try:
            if candidate.is_relative_to(allowed):
                if must_exist and not candidate.exists():
                    return None, "Arquivo ou pasta não encontrado."
                return candidate, None
        except AttributeError:  # Python 3.8
            if str(candidate).lower().startswith(str(allowed).lower()):
                if must_exist and not candidate.exists():
                    return None, "Arquivo ou pasta não encontrado."
                return candidate, None
    return None, "Fora das pastas permitidas. Ajuste SEVERINO_PC_ALLOWED_DIRS se precisar."


def evaluate(
    tool: str, arguments: Dict[str, Any], operator_mode: bool, user_confirmed: bool = False
) -> Tuple[str, Dict[str, Any]]:
    """Devolve (decisão, contexto). decisão: allow | confirm | deny.

    ``confirmado`` enviado pelo modelo é ignorado: só o clique do usuário no
    cartão de confirmação (via /api/confirm/{id}) pode autorizar uma ação.
    """
    args = arguments or {}

    # Area protegida: vale para leitura e para escrita, antes de qualquer
    # outra regra (inclusive ferramentas somente-leitura).
    for value in args.values():
        if isinstance(value, str) and ("\\" in value or "/" in value) and is_protected(value):
            return "deny", {"erro": "Caminho protegido: essa área não pode ser acessada pelo agente."}

    if tool in READ_ONLY:
        return "allow", {}

    if tool in ADVANCED and not operator_mode:
        return "deny", {
            "erro": (
                "Isso mexe na interface do PC ou executa comando. "
                f"Diga “{config.OPERATOR_PHRASE.title()}, chefia” para liberar."
            )
        }

    if tool == "executar_comando":
        command = str(args.get("comando", "")).strip().lower()
        if not any(command.startswith(item.lower()) for item in config.ALLOWED_COMMANDS):
            return "deny", {"erro": "Comando fora da allowlist. Não vou executar isso, chefia."}

    if tool in {"abrir", "open_app"}:
        target = str(args.get("nome") if tool == "open_app" else args.get("alvo", ""))
        if tool == "open_app" or args.get("tipo") == "app":
            if apps.is_denied(target):
                return "deny", {"erro": "Bloqueio de segurança: ferramenta crítica do sistema."}
        if args.get("tipo") == "arquivo" and "protect" in target.lower():
            return "deny", {"erro": "Alvo protegido."}
        if is_protected(target):
            return "deny", {"erro": "Alvo protegido: área reservada do ecossistema."}

    if tool == "ler_arquivo" and is_protected(str(args.get("caminho", ""))):
        return "deny", {"erro": "Leitura bloqueada nessa área protegida."}

    if user_confirmed:
        return "allow", {}

    pending_id = uuid.uuid4().hex[:12]
    preview = _preview(tool, args)
    memory.create_pending(tool, args, preview, pending_id)
    return "confirm", {"id": pending_id, "preview": preview}


def _preview(tool: str, args: Dict[str, Any]) -> str:
    labels = {
        "abrir": lambda a: f"Abrir {a.get('tipo', 'item')}: {a.get('alvo', '')}",
        "open_app": lambda a: f"Abrir aplicativo: {a.get('nome', '')}",
        "definir_volume": lambda a: f"Ajustar volume para {a.get('nivel', '?')}%",
        "integracao": lambda a: f"{a.get('acao', 'ação')} em {a.get('servico', 'integração')}",
        "automatizar_tela": lambda a: f"{a.get('acao', 'ação')} na tela",
        "executar_comando": lambda a: f"Executar: {a.get('comando', '')}",
    }
    maker = labels.get(tool)
    return maker(args) if maker else f"Executar {tool}"
