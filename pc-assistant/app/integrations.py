"""Consulta de disponibilidade das integrações do PC.

Nenhum valor de segredo é lido para a resposta: só a presença das variáveis
de ambiente é verificada. Esta versão não envia mensagens nem cria eventos.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

VARS = {
    "gmail": ["SEVERINO_PC_GMAIL_CLIENT_ID", "SEVERINO_PC_GMAIL_TOKEN_JSON"],
    "agenda": ["SEVERINO_PC_GOOGLE_CALENDAR_TOKEN_JSON"],
    "whatsapp": ["SEVERINO_PC_WHATSAPP_TOKEN", "SEVERINO_PC_WHATSAPP_PHONE_ID"],
}

LABELS = {
    "gmail": "Gmail",
    "agenda": "Google Agenda",
    "whatsapp": "WhatsApp",
}


def status() -> Dict[str, Any]:
    return {
        name: {
            "servico": label,
            "conectado": all(os.getenv(item, "").strip() for item in vars_),
            "variaveis_necessarias": vars_,
        }
        for name, label in LABELS.items()
        for vars_ in [VARS[name]]
    }


def execute(service: str, action: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    service = (service or "").strip().lower()
    if service not in VARS:
        return {
            "ok": False,
            "erro": f"Integração desconhecida: {service}. Disponíveis: {', '.join(LABELS)}.",
        }

    connected = all(os.getenv(item, "").strip() for item in VARS[service])
    label = LABELS[service]

    if action not in ("status", ""):
        return {
            "ok": False,
            "suportado": False,
            "conectado": connected,
            "servico": label,
            "mensagem": (
                f"Envio e ações de {label} não estão disponíveis nesta versão. "
                "A consulta de disponibilidade é o único recurso suportado."
            ),
        }

    if connected:
        return {
            "ok": True,
            "conectado": True,
            "servico": label,
            "mensagem": (
                f"{label} está configurada neste ambiente. "
                "Nenhuma credencial é lida para dentro da resposta."
            ),
        }

    return {
        "ok": True,
        "conectado": False,
        "servico": label,
        "mensagem": (
            f"{label} não está conectada. "
            f"Configure {', '.join(VARS[service])} no ambiente local do seu usuário. "
            "Nenhuma credencial deve ser gravada em C:\\empresa."
        ),
    }
