"""Briefing matinal determinístico, montado só com adaptadores já existentes.

Não há modelo novo, prompt remoto, tabela nova nem chamada à nuvem: o texto vem
da memória local do operador, do status do PC e do estado dos adaptadores de
integração. A rota HTTP que o expõe exige o mesmo token local das demais rotas.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from . import memory, tools


def _period(hour: int) -> str:
    if 5 <= hour < 12:
        return "manhã"
    if 12 <= hour < 18:
        return "tarde"
    if 18 <= hour < 23:
        return "noite"
    return "madrugada"


def _greeting(period: str) -> str:
    return {
        "manhã": "Bom dia, chefia.",
        "tarde": "Boa tarde, chefia.",
        "noite": "Boa noite, chefia.",
        "madrugada": "Ainda acordado, chefia.",
    }[period]


def _shorten(items: List[str], limit: int = 2) -> str:
    visible = [item[:110] for item in items[:limit]]
    if not visible:
        return ""
    if len(items) > limit:
        visible[-1] += " etc."
    return "; ".join(visible)


def build(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Devolve o briefing em forma estruturada + um ``resumo`` falável."""
    moment = now or datetime.now()
    period = _period(moment.hour)
    greeting = _greeting(period)

    tasks = [str(item.get("text", "")) for item in memory.list_tasks()]
    reminders = [
        f"{item.get('text', '')} ({item['due_at']})" if item.get("due_at") else str(item.get("text", ""))
        for item in memory.list_reminders()
    ]
    pending = [str(item.get("preview", "")) for item in memory.list_pending()]
    facts = [
        f"{item.get('key', '')}: {item.get('value', '')}"
        for item in memory.recall()[:5]
    ]

    status = tools.IMPLEMENTATIONS["status_pc"]({})
    capabilities = tools.IMPLEMENTATIONS["capacidades_pc"]({})
    integrations = capabilities.get("integracoes") or {}
    connected = [
        str(info.get("servico", name))
        for name, info in integrations.items()
        if isinstance(info, dict) and info.get("conectado")
    ]

    lines = [greeting]
    if tasks:
        lines.append(f"Pauta de hoje: {len(tasks)} tarefa(s) aberta(s). {_shorten(tasks)}.")
    else:
        lines.append("Sem tarefas abertas na memória local.")
    if reminders:
        lines.append(f"Lembrete: {_shorten(reminders, 1)}.")
    if pending:
        lines.append("Há uma confirmação pendente no painel do PC.")
    cpu = status.get("cpu_percent")
    ram = status.get("ram_percent")
    if isinstance(cpu, (int, float)) and isinstance(ram, (int, float)):
        lines.append(f"PC em {cpu:.0f}% de CPU e {ram:.0f}% de memória.")
    lines.append(
        "Integrações conectadas: " + (", ".join(connected) if connected else "nenhuma.")
        + " Tô na área, chefia."
    )

    return {
        "gerado_em": moment.isoformat(timespec="seconds"),
        "periodo": period,
        "saudacao": greeting,
        "resumo": " ".join(lines),
        "tarefas": tasks[:10],
        "lembretes": reminders[:10],
        "fatos": facts,
        "pendentes": pending[:5],
        "pc": status,
        "integracoes_conectadas": connected,
        "fonte": "memória local + status_pc + capacidades_pc (adaptadores existentes)",
    }
