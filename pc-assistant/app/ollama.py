"""Cliente Ollama com Tool Calling para o modo operador."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

import httpx

from . import config, tools
from .prompt import build_system_prompt


class OllamaUnavailable(Exception):
    pass


def _post_chat(messages: List[Dict[str, Any]], with_tools: bool = True) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": config.OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }
    if with_tools:
        payload["tools"] = tools.TOOL_SCHEMAS
    try:
        response = httpx.post(
            f"{config.OLLAMA_BASE_URL}/api/chat", json=payload, timeout=config.OLLAMA_TIMEOUT
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise OllamaUnavailable(f"Ollama respondeu {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise OllamaUnavailable(
            f"Ollama indisponível em {config.OLLAMA_BASE_URL} ({type(exc).__name__})"
        ) from None
    try:
        return response.json()
    except ValueError as exc:
        raise OllamaUnavailable("resposta inválida do Ollama") from exc


def _extract_calls(message: Dict[str, Any]) -> List[Dict[str, Any]]:
    calls = message.get("tool_calls") or []
    result: List[Dict[str, Any]] = []
    for call in calls:
        fn = call.get("function") or {}
        if not fn.get("name"):
            continue
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        result.append({
            "name": str(fn["name"]),
            "arguments": args if isinstance(args, dict) else {},
        })
    return result


def run(
    message: str,
    history: Optional[List[Dict[str, str]]] = None,
    operator_mode: bool = False,
    didactic: bool = False,
) -> Tuple[str, List[Dict[str, Any]]]:
    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": build_system_prompt(didactic=didactic)}
    ]
    for item in (history or [])[-config.MAX_HISTORY:]:
        role, content = item.get("role"), item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            messages.append({"role": role, "content": content[:2000]})
    messages.append({"role": "user", "content": message})

    actions: List[Dict[str, Any]] = []
    for _ in range(config.MAX_TOOL_ROUNDS):
        data = _post_chat(messages)
        assistant = data.get("message") or {}
        calls = _extract_calls(assistant)

        if not calls:
            content = (assistant.get("content") or "").strip()
            if not content:
                # O qwen2.5:3b occasionally devolve content vazio ao avaliar
                # ferramentas de integração. Uma segunda passada sem tools
                # resolve sem custo extra de modelo.
                retry = list(messages)
                retry.append({
                    "role": "user",
                    "content": "Responda em uma frase curta, em português, sem ferramentas.",
                })
                try:
                    second = _post_chat(retry, with_tools=False)
                    content = ((second.get("message") or {}).get("content") or "").strip()
                except OllamaUnavailable:
                    pass
            return content or "Cara, sem resposta do modelo. Tente de novo, chefia.", actions

        messages.append({
            "role": "assistant",
            "content": assistant.get("content") or "",
            "tool_calls": calls,
        })
        for call in calls:
            result = tools.dispatch(call["name"], call["arguments"], operator_mode)
            actions.append({
                "ferramenta": call["name"],
                "argumentos": call["arguments"],
                "resultado": result,
            })
            messages.append({
                "role": "tool",
                "content": json.dumps(result, ensure_ascii=False),
            })

    return (
        "Cara, entrei em loop de ferramentas e parei por segurança. "
        "Me diz de novo mais específico, chefia.",
        actions,
    )
