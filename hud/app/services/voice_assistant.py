"""Comando de voz/texto do S.E.V.E.R.I.N.O. — uma única voz, XTTS v2 local.

Toda fala passa por ``POST http://127.0.0.1:8001/speak`` no serviço
``severino-voice``, com a voz clonada do perfil. Não há segundo modelo,
edge-tts, pyttsx3 nem voz de navegador: se o serviço estiver fora, a HUD fica
em silêncio e registra o evento no log, sem trocar de timbre.

O texto é sanitizado uma única vez em ``shape_for_speech`` (mantém a acentuação
pt-BR, expande números e siglas, transforma pausas), dividido em frases curtas
e guardado em ``state/voice_cache`` para repetição instantânea.

Tudo assíncrono: reconhecimento, LLM, geocodificação e síntese rodam em QThread;
a interface nunca bloqueia. Sem microfone, o modo texto continua disponível.
"""

import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
from datetime import datetime

import requests
from PySide6.QtCore import (
    QMutex, QObject, QThread, QTimer, QUrl, QWaitCondition, Signal,
)

from ..isolation import is_local_path, voice_cache_dir, voice_profile_dir
from . import geo_resolver
from .briefing_bridge import fetch_summary, focus_node

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
except Exception:
    QAudioOutput = None
    QMediaPlayer = None

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

# Persona "Severino Conspiracionista Bem-Humorado". A tirada entra só no campo
# falado, depois da leitura exata: nunca altera número, preço, horário ou fato.
QUIPS = {
    "screen": "O painel foi lido na catraca; o roteador está ouvindo demais.",
    "overlay": "Os bastidores já estão se reorganizando antes que você olhe.",
    "dock_open": "Cuidado com o que você commita, o algoritmo está anotando tudo.",
    "task_add": "O caderno foi hackeado pelo sindicato das segundas-feiras.",
    "task_toggle": "Até parece que o sistema vai admitir que você ganhou essa.",
    "media": "A playlist foi treinada para desviar da sua atenção.",
    "refresh": "Os números voltam diferentes, claro. Ninguém mexeu em nada.",
    "weather": "Coincidência logo no dia que você precisa sair? Claramente manipulação climática para vender guarda-chuva.",
    "weather_clear": "O termostato da Serra foi ajustado antes do café. Suspeito.",
    "traffic": "Oficialmente dizem que é obra, mas eu sei que estão testando um portal dimensional no quilômetro oitenta.",
    "news": "As manchetes chegaram antes do café; alguém está aquecendo a narrativa.",
    "arcs": "As rotas estão no globo; até o algoritmo desenhou o caminho antes de você pedir.",
    "market": "Eles acham que a gente não percebeu que isso é só distração para esconder o que estão fazendo nos bastidores.",
    "chat": "Vou tratar disso antes que o algoritmo mude de ideia.",
    "briefing": "O café ainda vai esfriar antes que o algoritmo mude a manchete.",
    "station": "Tudo no lugar de origem. Até o algoritmo precisou respirar.",
    "error": "O sinal caiu justo agora. Coincidência demais para ser acaso.",
}
_MODE_QUIPS = (
    "O painel está aberto; o algoritmo já anotou que você está de olho.",
    "Os engenheiros fingem que era plano, mas era teste de portal.",
    "Agora o portal dimensional não enxerga você.",
)

# ---------------------------------------------------------------------------
# Normalização de texto falado
# ---------------------------------------------------------------------------

_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_HTML_RE = re.compile(r"<[^>]+>")
_MARKDOWN_RE = re.compile(r"[*_`>#]{1,3}")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\[^\s]+|(?:/[\w.\-]+){2,})")
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_LOG_RE = re.compile(
    r"\b(?:traceback|stack\s*trace|exception|payload|websocket|sqlite|markdown|"
    r"verbose|debug|json|api\s*key|access\s*token|token|user\s*agent|details|"
    r"headers|status\s*code|uuid|guid|hash)\b", re.IGNORECASE)
_NUM_RE = re.compile(r"(?<![\w])(\d+(?:[.,]\d+)*)(?![\w])")
_SPACE_RE = re.compile(r"\s+")
# Pausa dramática do AGENTS.md: travessão/reticência viram vírgula falada,
# que o XTTS renderiza como quebra curta sem ler o símbolo em voz alta.
_PAUSE_RE = re.compile(r"\s*(?:—|–|…|\.\.\.)\s*")

_ONES = (
    "zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito",
    "nove", "dez", "onze", "doze", "treze", "quatorze", "quinze", "dezesseis",
    "dezessete", "dezoito", "dezenove",
)
_TENS = {
    20: "vinte", 30: "trinta", 40: "quarenta", 50: "cinquenta",
    60: "sessenta", 70: "setenta", 80: "oitenta", 90: "noventa",
}
_HUNDREDS = {
    100: "cem", 200: "duzentos", 300: "trezentos", 400: "quatrocentos",
    500: "quinhentos", 600: "seiscentos", 700: "setecentos",
    800: "oitocentos", 900: "novecentos",
}
# Siglas inequívocas: podem ser expandidas em qualquer caixa.
_ACRONYMS = (
    ("ibov", "ibovespa"), ("usd", "dólar"), ("brl", "reais"),
    ("btc", "bitcoin"), ("bcb", "banco central"), ("cdi", "cê dê í"),
)
# Siglas curtas que também são palavras comuns ("ia", "ws", "api"...):
# só são expandidas quando digitadas em maiúsculas, para não corromper
# verbos como "ele ia" ou "a api" em texto corrido.
_ACRONYMS_UPPER = (
    ("G1", "g um"), ("WS", "websocket"), ("TTS", "síntese de voz"),
    ("URL", "endereço"), ("API", "api"), ("IA", "inteligência artificial"),
)
_SYMBOL_REPLACEMENTS = (
    ("°c", " graus celsius "), ("°f", " graus fahrenheit "), ("°", " graus "),
    ("%", " por cento "), ("&", " e "), ("@", " arroba "),
    ("km/h", " quilômetros por hora "), ("→", " para "), ("<-", " "),
    ("—", " "), ("–", " "), ("·", " "), ("•", " "), ("…", " "),
    ("+", " mais "), ("=", " "), ("~", " "), ("^", " "), ("#", " "),
    ("|", " "), ("[", " "), ("]", " "), ("{", " "), ("}", " "),
    ("<", " "), (">", " "), ("«", " "), ("»", " "),
)


def norm(text):
    value = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(char for char in value if not unicodedata.combining(char)).lower()


def _int_to_words(number):
    number = int(number)
    if number < 0:
        return "menos " + _int_to_words(-number)
    if number < 20:
        return _ONES[number]
    if number < 100:
        tens, ones = divmod(number, 10)
        return _TENS[tens * 10] + (" e " + _ONES[ones] if ones else "")
    if number < 1000:
        hundreds, rest = divmod(number, 100)
        if hundreds == 1:
            head = "cem" if rest == 0 else "cento"
        else:
            head = _HUNDREDS[hundreds * 100]
        return head + (" e " + _int_to_words(rest) if rest else "")
    if number < 1000000:
        thousands, rest = divmod(number, 1000)
        head = "mil" if thousands == 1 else _int_to_words(thousands) + " mil"
        return head + (" e " + _int_to_words(rest) if rest else "")
    # Números grandes são ditados por grupos de três, como em boletins.
    groups = []
    while number:
        groups.append(number % 1000)
        number //= 1000
    names = {0: "", 1: "mil", 2: "milhão", 3: "bilhão"}
    parts = []
    for index in range(len(groups) - 1, -1, -1):
        value = groups[index]
        if not value:
            continue
        word = _int_to_words(value)
        if index and value == 1:
            word = "um " + names[index]
        elif index:
            word = word + " " + (names[index] + "s" if value > 1 and index >= 2
                                 else names[index])
        parts.append(word)
    return " ".join(parts) or "zero"


def _decimals_to_words(decimals):
    """Casa decimal falada: 05 -> 'zero cinco', 75 -> 'setenta e cinco'."""
    if len(decimals) == 2 and decimals[0] != "0":
        return _int_to_words(int(decimals))
    return " ".join(_ONES[int(char)] if char.isdigit() else char for char in decimals)


def _number_to_words(raw):
    """1,05 -> 'um vírgula zero cinco'; 172.410 -> 'cento e setenta e dois mil quatrocentos e dez'."""
    value = str(raw)
    # Em pt-BR o ponto agrupa milhar (172.410), não decimal.
    if re.match(r"^\d{1,3}(?:\.\d{3})+(?:,\d+)?$", value):
        integer, _, decimals = value.partition(",")
        head = _int_to_words(int(integer.replace(".", "")))
        if decimals:
            return "%s vírgula %s" % (head, _decimals_to_words(decimals))
        return head
    value = value.replace(".", ",")
    if "," in value:
        integer, decimals = value.split(",", 1)
        head = _int_to_words(int(integer or 0))
        return "%s vírgula %s" % (head, _decimals_to_words(decimals))
    return _int_to_words(int(value))


def sanitize_for_speech(text, max_chars=600):
    """Texto limpo, natural e curto, pronto para a voz clonada.

    Remove markdown, URLs, caminhos, IPs, símbolos e ruído técnico; expande
    siglas e números para português falado. Determinístico: o mesmo texto
    sempre gera o mesmo hash de cache.
    """
    value = str(text or "")
    value = value.replace("\\n", " ").replace("\r", " ").replace("\n", " ")
    value = _PAUSE_RE.sub(", ", value)
    # Índices americanos: tratados antes de & e de números virarem palavras.
    value = re.sub(r"(?i)\bs\s*&\s*p\b", " es e p ", value)
    value = re.sub(r"(?i)\bsp\s*500\b", " es e p quinhentos ", value)
    value = _URL_RE.sub(" ", value)
    value = _HTML_RE.sub(" ", value)
    value = _LOG_RE.sub(" ", value)
    value = _IP_RE.sub(" endereço ", value)
    value = _PATH_RE.sub(" ", value)
    value = _MARKDOWN_RE.sub(" ", value)
    for token, spoken in _SYMBOL_REPLACEMENTS:
        value = re.sub(re.escape(token), spoken, value, flags=re.IGNORECASE)
    # Moeda falada: "R$ 5,75" vira "cinco vírgula setenta e cinco reais".
    # "US$" some: índice em pontos não deve virar "dólares" inventados.
    value = re.sub(r"(?i)us\$\s*", " ", value)
    value = re.sub(r"(?i)r\$\s*(\d+(?:[.,]\d+)*)", r" \1 reais ", value)
    value = _NUM_RE.sub(lambda match: " " + _number_to_words(match.group(1)) + " ", value)
    # Siglas ambíguas primeiro, enquanto ainda há caixa original.
    for short, spoken in _ACRONYMS_UPPER:
        value = re.sub(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(short),
                       " " + spoken + " ", value)
    # Atenção: Não usar norm() aqui. Remover acentos do texto falado faz o
    # XTTS ler "informação", "vírgula" e "coração" errado.
    value = value.lower()
    for short, spoken in _ACRONYMS:
        value = re.sub(r"(?<![a-zà-ú0-9])%s(?![a-zà-ú0-9])" % re.escape(short),
                       " " + spoken + " ", value)
    value = re.sub(r"\breais reais\b", "reais", value)
    value = re.sub(r"[^a-zà-ú0-9\s.,!?:;'-]", " ", value)
    value = re.sub(r"\s+([.,!?:;])", r"\1", value)
    value = re.sub(r"([.,!?:;])(?=[a-zà-ú0-9])", r"\1 ", value)
    value = _SPACE_RE.sub(" ", value).strip(" ,;:-")
    value = re.sub(r"[.,]{2,}", ".", value)
    if len(value) > max_chars:
        value = value[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:") + "."
    return value


def shape_for_speech(text, max_chars=600):
    """Única sanitização aplicada antes do POST /speak.

    Limpa markdown, links, caminhos e símbolos, converte a pontuação dramática
    em pausa falada e mantém a acentuação pt-BR. Determinística: o mesmo texto
    sempre gera o mesmo hash de cache.
    """
    return sanitize_for_speech(text, max_chars=max_chars)


def speech_phrases(text, max_chars=170):
    """Divide texto JÁ limpo em frases; não sanitiza uma segunda vez."""
    clean = str(text or "").strip()
    if not clean:
        return []
    phrases = []
    for piece in re.split(r"(?<=[.!?;])\s+", clean):
        piece = piece.strip()
        if not piece:
            continue
        # Frases longas são cortadas em clauses; as curtas viram um chunk só.
        while len(piece) > max_chars:
            cut = piece.rfind(" ", 0, max_chars)
            if cut < max_chars // 2:
                cut = max_chars
            phrases.append(piece[:cut].rstrip(" ,;:"))
            piece = piece[cut:].lstrip(" ,;:")
        if piece:
            phrases.append(piece)
    return phrases


def cache_key_for(text, config=None):
    """Hash da frase já limpa + assinatura da ÚNICA voz clonada."""
    ref = str(config.get("voice.ref_wav", "severino_ref.wav")) if config else "severino_ref.wav"
    stamp = ""
    try:
        stat = (voice_profile_dir() / os.path.basename(ref)).stat()
        stamp = "%s:%d" % (stat.st_size, int(stat.st_mtime))
    except OSError:
        pass
    raw = "|".join(("xtts_v2", str(text), os.path.basename(ref), stamp))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:28]


# ---------------------------------------------------------------------------
# Reconhecimento de voz
# ---------------------------------------------------------------------------

class VoiceListener(QThread):
    """Escuta por comando (botão/atalho) ou em modo contínuo."""

    heard = Signal(str)
    failed = Signal(str)
    state = Signal(str)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self.language = str(config.get("voice.language", "pt-BR"))
        self.continuous = bool(config.get("voice.continuous", False))
        self.engine = str(config.get("voice.stt_engine", "google")).lower()
        self._mutex = QMutex()
        self._wake = QWaitCondition()
        self._pending = self.continuous
        self._active = True

    def trigger(self):
        self._mutex.lock()
        self._pending = True
        self._wake.wakeAll()
        self._mutex.unlock()

    def stop(self):
        self._mutex.lock()
        self._active = False
        self._wake.wakeAll()
        self._mutex.unlock()
        if self.isRunning():
            self.wait(5000)

    def _wait_trigger(self):
        self._mutex.lock()
        while not self._pending and self._active:
            self._wake.wait(self._mutex)
        pending, active = self._pending, self._active
        self._pending = False
        self._mutex.unlock()
        return pending, active

    def run(self):
        if self.engine in ("vosk", "offline", "wake_word"):
            self._run_offline()
        else:
            self._run_online()

    def _run_offline(self):
        """Ctrl+Shift+V: ditado local, sem Google/Sphinx.

        Rota (dez/2026): ``offline_dictation.dictate`` -> ``wake_word.dictate``,
        que usa faster-whisper quando ``SEVERINO_STT_ENGINE=faster-whisper``
        e Vosk nos demais casos (padrão). Silero VAD é usado no gravador
        quando ``SEVERINO_VAD_ENGINE=silero`` (ver wake_word/vad.py).
        """
        from .offline_dictation import dictate, is_available

        if not is_available():
            self.failed.emit("ditado Vosk indisponível — use o campo de texto")
            return
        self.state.emit("OUVIDO")
        while True:
            pending, active = self._wait_trigger()
            if not active:
                break
            if not pending and not self.continuous:
                continue
            self.state.emit("ESCUCHANDO")
            try:
                text = dictate(
                    max_seconds=self.config.get("voice.dictate_max_seconds", 30),
                    silence_timeout=self.config.get("voice.dictate_silence_timeout", 1.5),
                )
                if text and text.strip():
                    self.heard.emit(text.strip())
            except Exception as exc:
                name = type(exc).__name__
                if name not in ("WaitTimeoutException", "UnknownValueError"):
                    self.failed.emit("ditado offline falhou (%s)" % name)
            finally:
                self.state.emit("OUVIDO")

    def _run_online(self):
        """Legado explícito: usado só se stt_engine for google/sphinx."""
        try:
            import speech_recognition as sr
            device = self.config.get("voice.device_index", None)
            source = sr.Microphone(device_index=int(device) if device not in (None, "") else None)
            recognizer = sr.Recognizer()
            recognizer.pause_threshold = 0.8
            with source as mic:
                recognizer.adjust_for_ambient_noise(mic, duration=0.5)
            self.state.emit("OUVIDO")
        except Exception as exc:
            self.failed.emit("microfone indisponível (%s) — use o campo de texto" % type(exc).__name__)
            return

        while True:
            pending, active = self._wait_trigger()
            if not active:
                break
            if not pending and not self.continuous:
                continue
            self.state.emit("ESCUCHANDO")
            try:
                with source as mic:
                    audio = recognizer.listen(mic, timeout=2.0, phrase_time_limit=8)
                if self.engine == "sphinx":
                    text = recognizer.recognize_sphinx(audio, language=self.language)
                else:
                    text = recognizer.recognize_google(audio, language=self.language)
                if text and text.strip():
                    self.heard.emit(text.strip())
            except Exception as exc:
                name = type(exc).__name__
                if name not in ("WaitTimeoutException", "UnknownValueError"):
                    self.failed.emit("reconhecimento falhou (%s)" % name)
            finally:
                self.state.emit("OUVIDO")


# ---------------------------------------------------------------------------
# Interpretação: comandos do HUD e conversa livre
# ---------------------------------------------------------------------------

_OPEN_VERBS = (
    "abrir", "abre", "abra", "mostra", "mostrar", "mostre", "exibe", "exibir",
    "leia", "leio", "bota", "botar", "coloca", "colocar", "traz", "traga", "veja", "ver",
    "expandir", "expande", "detalhes", "dossie", "na tela", "no painel",
)
_TASK_ADD = (
    "anota", "anote", "anotar", "adicione", "adicionar", "acrescente",
    "lembre", "lembrar", "cria tarefa", "criar tarefa", "nova tarefa",
    "coloca na lista", "bota na lista", "pra eu fazer", "para eu fazer",
)
_TASK_ADD_STRIP = _TASK_ADD + ("anota ai", "anote ai", "pra eu", "para eu", "fazer")
_TASK_DONE = (
    "conclui", "conclua", "concluir", "marca", "marcar", "check",
    "tarefa feita", "tarefa concluida", "ja fiz", "done",
)
_TASK_DONE_STRIP = _TASK_DONE + ("tarefa", "a tarefa")
_MEDIA = (
    (("pausa", "pause", "pausar", "para a musica", "para a música",
      "tira a musica", "tira a música", "desliga a musica", "silencio"), "pause"),
    (("toca", "tocar", "play", "retoma", "retome", "continua a musica",
      "continua a música", "volta a musica", "volta a música"), "play"),
    (("proxima", "próxima", "proximo", "próximo", "pula", "avanca", "avança"), "next"),
    (("anterior", "volta uma", "volte uma", "musica anterior", "música anterior"), "previous"),
    (("aumenta o volume", "volume mais", "mais alto"), "up"),
    (("diminui o volume", "volume menos", "mais baixo"), "down"),
)
# Ativação da estação: volta à tela inicial e limpa qualquer painel aberto.
# As frases já vêm sem acento porque passam por norm() antes da comparação.
_STATION_START = (
    "ativar estacao", "ativar a estacao", "ativa estacao", "ativa a estacao",
    "ativar severino", "severino ativar", "tela inicial", "modo comando",
    "aba comando", "iniciar estacao", "estacao inicial",
)
_STATION_STOP = ("desativar", "desativa", "desligar", "desliga", "encerrar")
_BRIEFING = (
    "bom dia", "bomdia", "briefing", "resumo matinal", "resumo da manha",
    "resumo da manhã", "cena matinal", "abrir cena", "ligar cena",
)

# Fechar o painel expandido (dez/2026, camada voice-first): "fecha o painel",
# "fecha", "sair do painel", "voltar" — antes do overlay, porque "fecha o
# painel do clima" contém "clima" e cairia no intent errado.
_CLOSE_OVERLAY = (
    "fechar painel", "fecha o painel", "fechar overlay", "fecha o overlay",
    "fechar o painel", "sair do painel", "fecha", "fechar", "voltar",
)
# Rotas no globo (dez/2026, camada sci-fi): "mostra as rotas", "mostra
# os arcos", "liga as rotas" — pinos + arcos animados Petrópolis -> cada
# alvo das notícias, sem mover a câmera (o fly_to continua separado).
_GLOBE_ARCS = (
    "mostra as rotas", "mostrar as rotas", "mostra os arcos",
    "mostrar os arcos", "liga as rotas", "ligar as rotas", "desenha as rotas",
    "rotas no globo", "arcos no globo", "mapa de rotas",
)
# Focar o globo num lugar (dez/2026): "mostra no globo onde fica X",
# "foca no globo na notícia", "globo no clima de Petrópolis".
_GLOBE_FOCUS = (
    "foca no globo", "mostra no globo", "globo na noticia", "globo no clima",
    "globo na notícia", "onde fica", "onde esta", "onde está", "mostra onde",
    "aponta o globo", "globo para",
)
# Painéis da mesa tática por voz (dez/2026): cada um dos 6 widgets tem
# comando de abrir/expandir — "expande o clima", "abre o painel da bolsa".
_PANELS = (
    (("mapa", "globo", "holo globe"), "globo", 0),
    (("clima", "tempo", "chuva", "radar"), "clima", 0),
    (("briefing", "tarefas", "lista"), "clima", 0),
    (("bolsa", "leis", "tradingview", "ibov"), "mercado", 0),
    (("the news", "noticias", "notícias", "manchete"), "mercado", 1),
    (("monitor", "processos", "midia", "mídia", "streaming"), "monitor", 0),
    (("mensagens", "gmail", "proton", "whatsapp"), "mensagens", 0),
)
# "modo comando"/"aba comando" pertencem à ativação da estação (_STATION_START)
# e não aparecem aqui: uma única interpretação por frase.
_MODES = (
    (("para o comando", "vai para comando"), 0),
    (("modo dev", "aba dev", "para o dev", "vai para dev", "modo desenvolvedor"), 1),
    (("modo stealth", "aba stealth", "para o stealth", "modo furtivo", "modo invisivel"), 2),
)
_REFRESH = (
    "atualiza tudo", "atualizar tudo", "recarrega tudo", "recarregar tudo",
    "atualiza os dados", "refresh", "sincroniza tudo",
)


def _strip_prompt(text):
    """Remove o vocativo 'Severino,' e artigos iniciais sem perder a ordem."""
    value = str(text or "").strip()
    value = re.sub(r"^(?:oi|olá|ola|hey)?\s*severino\s*[,:-]?\s*", "", value,
                   flags=re.IGNORECASE)
    return value.strip()


def _extract_after(text, markers):
    """Corta depois do último marcador, não do primeiro (evita 'aí pra eu')."""
    value = norm(text)
    best = -1
    for marker in markers:
        found = value.find(norm(marker))
        if found >= 0:
            best = max(best, found + len(norm(marker)))
    if best < 0:
        return str(text).strip()
    return str(text)[best:].strip(" ,.:;-")


def classify_intent(text):
    """Roteamento flexível; devolve (intent, payload) ou ('llm', {}).

    A ordem importa: intenções de controle do HUD primeiro; qualquer frase que
    não seja comando vai para o assistente conversacional original.
    """
    original = _strip_prompt(text)
    value = norm(original)
    if not value:
        return "llm", {}

    from ..modules.miniapps import match_app

    # "desativar estação" contém "ativar estação" como substring: explicitamente
    # não é ativação. Vem antes dos modos para que "modo comando" também limpe a
    # tela, como pedido para a ativação da estação. O texto cru entra na conta
    # porque _strip_prompt remove o vocativo "severino" (ex.: "severino ativar").
    raw_value = norm(text)
    if (not any(word in raw_value for word in _STATION_STOP)
            and (any(hint in value for hint in _STATION_START)
                 or "severino ativar" in raw_value)):
        return "ativar_estacao", {}

    if any(norm(word) in value for word in _BRIEFING):
        return "briefing", {"subject": " ".join(value.split())}

    if any(norm(word) in value for word in _REFRESH):
        return "refresh", {}

    # Camada voice-first (dez/2026): fechar painel e focar o globo vêm
    # antes dos intents genéricos, porque "fecha o painel do clima"
    # contém "clima" e "mostra no globo a notícia" contém "notícia".
    if any(norm(word) in value for word in _CLOSE_OVERLAY):
        return "close_overlay", {}
    if any(norm(hint) in value for hint in _GLOBE_ARCS):
        return "globe_arcs", {}
    if any(norm(hint) in value for hint in _GLOBE_FOCUS):
        return "globe_focus", {"subject": original}
    # Painéis da mesa tática: "expande o clima", "abre o painel da bolsa".
    if any(norm(verb) in value for verb in _OPEN_VERBS):
        for keys, kind, tab in _PANELS:
            if any(norm(key) in value for key in keys):
                return "overlay", {"kind": kind, "tab": tab}

    for hints, tab in _MODES:
        if any(norm(hint) in value for hint in hints):
            return "mode", {"tab": tab}

    # Tarefas antes de mídia/dock: "anota aí pra eu fazer X".
    if any(norm(verb) in value for verb in _TASK_DONE):
        term = _extract_after(original, _TASK_DONE_STRIP)
        return "task_toggle", {"term": term}
    if any(norm(verb) in value for verb in _TASK_ADD):
        term = _extract_after(original, _TASK_ADD_STRIP)
        if term:
            return "task_add", {"text": term}

    for hints, action in _MEDIA:
        if any(norm(hint) in value for hint in hints):
            return "media", {"action": action}

    app = match_app(original)
    # "mostrar mensagens" é atalho do WhatsApp; gmail/proton continuam
    # explícitos e não são sequestrados por essa regra.
    if (not app and any(norm(word) in value for word in ("mensagem", "mensagens"))
            and not any(norm(word) in value for word in (
                "gmail", "g mail", "proton", "protonmail", "email", "e mail"))):
        app = "whatsapp"
    if app and any(norm(verb) in value for verb in _OPEN_VERBS):
        return "dock_open", {"app": app}

    from ..widgets.holo_overlay import kind_for_voice
    overlay = kind_for_voice(original)
    if overlay:
        return "overlay", {"kind": overlay[0], "tab": overlay[1]}

    if any(word in value for word in (
            "descreva a tela", "descrever tela", "leitura da tela",
            "o que esta na tela", "snapshot", "dump da tela")):
        return "screen", {}

    if any(word in value for word in (
            "clima", "tempo", "temperatura", "previsao", "chuva", "weather")):
        return "weather", {}
    if any(word in value for word in (
            "noticia", "manchete", "leia", "ultima", "jornal", "news")):
        return "news", {}
    if any(word in value for word in (
            "ibov", "bolsa", "cotacao", "dolar", "bitcoin", "mercado")):
        return "market", {}

    return "llm", {}


def _screen_texts(info, limit=6):
    """Achata o snapshot da HUD, inclusive cards/dock aninhados."""
    if isinstance(info, dict):
        if "texts" in info:
            return [str(item) for item in (info.get("texts") or [])][:limit]
        parts = []
        for key, value in info.items():
            nested = _screen_texts(value, limit - len(parts))
            if nested:
                parts.extend(nested)
            elif value not in (None, "", [], {}):
                parts.append("%s: %s" % (key, value))
            if len(parts) >= limit:
                break
        return parts[:limit]
    if isinstance(info, (list, tuple)):
        parts = []
        for item in info:
            if isinstance(item, dict):
                label = item.get("title") or item.get("key") or ""
                detail = item.get("subtitle") or ""
                if not detail and item.get("texts"):
                    detail = item["texts"][0]
                parts.append((" ".join(str(x) for x in (label, detail) if x)).strip())
            else:
                parts.append(str(item))
            if len(parts) >= limit:
                break
        return parts
    return [str(info)] if info not in (None, "") else []


class CommandWorker(QThread):
    """Interpreta a frase, resolve o lugar (com rede) e monta a resposta."""

    ready = Signal(dict)

    def __init__(self, config, text, context, parent=None):
        super().__init__(parent)
        self.config = config
        self.text = str(text or "")
        self.context = dict(context or {})

    def _weather(self, place):
        lat = float(place.get("lat") or self.config.get("weather.latitude", -22.505))
        lon = float(place.get("lon") or self.config.get("weather.longitude", -43.17861))
        try:
            response = requests.get(
                WEATHER_URL,
                params={
                    "latitude": lat, "longitude": lon,
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,precipitation",
                    "timezone": str(self.config.get("weather.timezone", "America/Sao_Paulo")),
                },
                headers={"User-Agent": "SeverinoHUD/3.0"},
                timeout=10,
            )
            if response.status_code == 200:
                current = response.json().get("current", {})
                return (
                    "%s: %s°C, sensação %s°C, umidade %s%% e vento %s km/h."
                    % (place.get("name", "Local"), current.get("temperature_2m", "—"),
                       current.get("apparent_temperature", "—"),
                       current.get("relative_humidity_2m", "—"),
                       current.get("wind_speed_10m", "—"))
                )
        except Exception:
            pass
        cached = self.context.get("weather") or {}
        current = cached.get("current", {})
        if current:
            return ("Sem rede: último clima registrado em %s era %s°C."
                    % (cached.get("city", "Petrópolis"), current.get("temperature_2m", "—")))
        return "Não consegui consultar o clima agora."

    def _news(self, place):
        data = self.context.get("news") or {}
        items = data.get("items", [])
        if not items:
            return "Ainda não recebi manchetes."
        chosen = None
        if place:
            keys = {norm(place.get("name", ""))}
            for item in items:
                title = norm(item.get("title", ""))
                if any(key and key in title for key in keys):
                    chosen = item
                    break
        if chosen is None:
            chosen = items[0]
        title = str(chosen.get("title", ""))
        source = str(chosen.get("source", "THE NEWS"))
        if not place:
            place = geo_resolver.resolve_for_config(title, self.config)
        return "Última manchete (%s): %s" % (source, title)

    def _market(self):
        data = self.context.get("market") or {}
        parts = []
        for item in data.get("items", [])[:4]:
            parts.append("%s %s" % (item.get("label", ""), item.get("price_text", "—")))
        if not parts:
            return "Ainda não recebi cotações."
        return "Bolsa agora: " + ", ".join(parts) + "."

    def _llm(self, text):
        """Conversa livre no roteador :8002, sem TTS duplicado no servidor.

        O texto limpo volta para a HUD e segue para :8001 via `shape_for_speech`
        em `TtsWorker.submit`. Agente/intenção/sinais/didático voltam junto para
        o SystemLogBar, sem virar fala.
        """
        base = str(self.config.get("voice.llm_url", "http://127.0.0.1:8002") or "").rstrip("/")
        if not base:
            return None
        user = {
            "id": "hud-local",
            "name": "Operador",
            "role": "admin",
            "permissions": ["severino.write"],
        }
        try:
            response = requests.post(
                base + "/api/severino",
                json={"message": text, "voice": False, "user": user},
                timeout=float(self.config.get("voice.llm_timeout", 60) or 60),
            )
            if response.status_code == 200:
                data = response.json()
                reply = (data.get("reply") or data.get("response")
                         or data.get("text") or data.get("answer"))
                if reply:
                    agent = data.get("agente") or {}
                    if not isinstance(agent, dict):
                        agent = {"id": str(agent), "label": str(agent)}
                    return {
                        "reply": " ".join(str(reply).split()),
                        "agente": str(agent.get("label") or agent.get("id") or "severino"),
                        "agente_id": str(agent.get("id") or ""),
                        "intencao": str(data.get("intencao") or ""),
                        "sinais": [str(item) for item in (data.get("sinais") or [])],
                        "didatico": bool(data.get("didatico")),
                    }
        except Exception:
            pass
        return None

    def _result(self, intent, narration, title, details=None, quip=None,
                spoken=None, **extra):
        """Monta a resposta: ``text`` mantém o dado exato; ``speak`` leva a tirada.

        A persona nunca mexe no dado: a piada fica só no texto falado, logo
        depois da informação, com no máximo duas ou três frases no total.
        """
        base = str(spoken or narration or "").strip()
        if quip and base and base[-1] not in ".!?;:":
            base += "."
        if quip:
            base = ("%s %s" % (base, str(quip).strip())).strip()
        result = {
            "ok": True, "intent": intent, "text": narration,
            "speak": re.sub(r"\s+", " ", base).strip(),
            "title": title, "details": details or narration,
            "place": None, "level": "info",
            "updated": datetime.now().strftime("%H:%M:%S"),
        }
        result.update(extra)
        return result

    def run(self):
        text = self.text
        value = norm(text)
        try:
            intent, payload = classify_intent(text)

            if intent == "screen":
                screen = self.context.get("screen") or {}
                lines = []
                for section, info in screen.items():
                    texts = _screen_texts(info)
                    lines.append("%s: %s" % (
                        section, "; ".join(str(item) for item in texts[:3])[:140]))
                narration = " | ".join(lines[:6]) or "Snapshot indisponível."
                result = self._result(
                    "screen", narration, "LEITURA DA TELA", narration,
                    spoken="Tela descrita no painel, chefia.", quip=QUIPS["screen"])
            elif intent == "close_overlay":
                result = self._result(
                    "close_overlay", "Painel fechado. Voltando à mesa tática.",
                    "OVERLAY · FECHADO", "HoloOverlay fechado; globo em repouso.",
                    spoken="Painel fechado.", quip=QUIPS["overlay"],
                    overlay={"kind": "", "tab": 0, "close": True})
            elif intent == "globe_arcs":
                # Rotas no globo: até 4 alvos das notícias, com lugar
                # resolvido por título; sem lugar, o globo fica como está.
                targets = []
                for item in (self.context.get("news") or {}).get("items", [])[:6]:
                    if len(targets) >= 4:
                        break
                    place = geo_resolver.resolve_for_config(
                        str(item.get("title", "")), self.config)
                    if place and place.get("lat") is not None:
                        targets.append({
                            "lat": float(place["lat"]),
                            "lng": float(place.get("lon", place.get("lng", 0))),
                            "label": str(place.get("name", item.get("source", "ALVO")))[:40],
                            "level": "info",
                        })
                narration = ("Rotas no globo: %d alvos." % len(targets)
                             if targets else "Sem alvos com lugar para desenhar rotas.")
                result = self._result(
                    "globe_arcs", narration, "GLOBO · ROTAS", narration,
                    spoken=narration, quip=QUIPS["arcs"], arcs=targets)
            elif intent == "globe_focus":
                # Foca o globo no lugar da notícia/clima: o HUD usa
                # ``place`` para fly_to() e ``focus`` para abrir o overlay
                # do globo (ver hud_window.py / holo_globe.py).
                place = geo_resolver.resolve_for_config(text, self.config)
                if not place:
                    place = geo_resolver.resolve_for_config(
                        " ".join(str(item.get("title", "")) for item in
                                 (self.context.get("news") or {}).get("items", [])[:2]),
                        self.config)
                narration = ("Globo focado em %s." % place.get("name", "Petrópolis")
                             if place else "Globo em repouso, em Petrópolis.")
                result = self._result(
                    "globe_focus", narration, "GLOBO · FOCO", narration,
                    spoken=narration, quip=QUIPS["overlay"], place=place,
                    overlay={"kind": "globo", "tab": 0, "title": "HOLO GLOBE 2.5D"},
                    focus=place)
            elif intent == "overlay":
                kind, tab = payload["kind"], payload["tab"]
                titles = {
                    "clima": "RADAR & NUVENS",
                    "mercado": "BOLSA / LEIS · TRADINGVIEW",
                    "monitor": "MONITOR LOCAL · PROCESSOS E REDE",
                    "mensagens": "MENSAGENS · PROTON / GMAIL / WHATSAPP",
                    "globo": "HOLO GLOBE 2.5D",
                }
                title = titles.get(kind, "VISÃO EXPANDIDA")
                narration = "Abrindo %s." % title
                result = self._result(
                    "overlay", narration, title, narration,
                    spoken="Abrindo o painel.", quip=QUIPS["overlay"],
                    place=geo_resolver.resolve_for_config(text, self.config),
                    overlay={"kind": kind, "tab": tab, "title": title})
            elif intent == "dock_open":
                app = payload["app"]
                quip = (QUIPS["dock_open"] if norm(app) in ("github", "git")
                        else "O algoritmo está anotando tudo.")
                result = self._result("dock_open", "Abrindo %s." % app.upper(),
                                      "DOCK · %s" % app.upper(), "Mini janela aberta no MODO COMANDO.",
                                      quip=quip, app=app)
            elif intent == "task_add":
                task = payload["text"].strip()
                result = self._result("task_add", "Anotado: %s" % task, "TAREFA · NOVA", task,
                                      quip=QUIPS["task_add"], task=task)
            elif intent == "task_toggle":
                term = payload["term"].strip()
                result = self._result("task_toggle", "Tarefa concluída." if not term
                                      else "Concluindo: %s" % term, "TAREFA · CONCLUÍDA", term,
                                      quip=QUIPS["task_toggle"], term=term)
            elif intent == "media":
                action = payload["action"]
                labels = {"pause": "Música pausada.", "play": "Música tocando.",
                          "next": "Próxima faixa.", "previous": "Faixa anterior.",
                          "up": "Volume aumentado.", "down": "Volume diminuído."}
                narration = labels.get(action, "Mídia controlada.")
                result = self._result("media", narration, "MÍDIA · %s" % action.upper(), narration,
                                      quip=QUIPS["media"], action=action)
            elif intent == "briefing":
                resumo, fonte = fetch_summary(self.context, self.config, timeout=5)
                focus = focus_node(self.context, self.config, payload.get("subject", ""))
                narration = "Bom dia. " + resumo
                result = self._result(
                    "briefing", narration, "CENA · BRIEFING",
                    "Resumo %s · globo no assunto da manchete." % fonte,
                    spoken=narration, quip=QUIPS["briefing"], level="ok",
                    focus=focus, briefing_source=fonte)
            elif intent == "ativar_estacao":
                result = self._result(
                    "ativar_estacao", "Estação ativada. Tela inicial pronta.",
                    "ESTAÇÃO · INICIAL",
                    "MODO COMANDO restaurado; painel e globo em repouso.",
                    quip=QUIPS["station"], level="ok", tab=0)
            elif intent == "mode":
                tab = payload["tab"]
                names = ("MODO COMANDO", "MODO DEV", "MODO STEALTH")
                narration = "%s ativado." % names[tab]
                result = self._result("mode", narration, names[tab], narration,
                                      quip=_MODE_QUIPS[tab], tab=tab)
            elif intent == "refresh":
                result = self._result("refresh", "Atualizando todos os dados.",
                                      "SINCRONIZAÇÃO", "Polling reiniciado.",
                                      quip=QUIPS["refresh"], level="ok")
            elif intent == "weather":
                place = geo_resolver.resolve_for_config(text, self.config)
                if not place:
                    place = {
                        "name": str(self.config.get("weather.city", "Petrópolis")),
                        "lat": float(self.config.get("weather.latitude", -22.505)),
                        "lon": float(self.config.get("weather.longitude", -43.17861)),
                        "source": "config",
                    }
                narration = self._weather(place)
                rainy = ("chuva" in norm(narration) or "precipitacao" in norm(narration)
                         or "chuva" in value)
                title = "CLIMA · %s" % str(place.get("name", "LOCAL")).upper()
                result = self._result("weather", narration, title, narration,
                                      quip=QUIPS["weather"] if rainy else QUIPS["weather_clear"],
                                      place=place,
                                      level="warn" if "chuva" in value else "info")
            elif intent == "news":
                place = geo_resolver.resolve_for_config(text, self.config)
                if not place:
                    place = geo_resolver.resolve_for_config(
                        " ".join(str(item.get("title", "")) for item in
                                 (self.context.get("news") or {}).get("items", [])[:2]),
                        self.config)
                narration = self._news(place)
                headline = narration.split("): ", 1)[-1].rstrip(".")
                title = "NOTÍCIA · %s" % (str(place.get("name", "MUNDO")).upper() if place else "MUNDO")
                result = self._result(
                    "news", narration, title, narration,
                    spoken="Última manchete: %s." % headline,
                    quip=QUIPS["news"], place=place)
            elif intent == "market":
                narration = self._market()
                result = self._result("market", narration, "MERCADO · AO VIVO", narration,
                                      quip=QUIPS["market"],
                                      place=geo_resolver.resolve_for_config("Brasília", self.config),
                                      level="ok")
            else:
                quip = None
                metadata = {}
                answer = self._llm(text)
                if answer:
                    # O roteador já entrega dado + tirada do mesmo assunto.
                    narration = answer["reply"]
                    metadata = {
                        "agente": answer["agente"],
                        "agente_id": answer["agente_id"],
                        "intencao": answer["intencao"],
                        "sinais": answer["sinais"],
                        "didatico": answer["didatico"],
                    }
                else:
                    # Nunca devolver "comando não reconhecido": o assistente
                    # original é a porta para conversa livre.
                    narration = "Entendi, chefia."
                    quip = QUIPS["chat"]
                result = self._result("chat", narration, "SEVERINO · CONVERSA", narration,
                                      quip=quip, level="ok", **metadata)
        except Exception as exc:
            result = {
                "ok": False, "intent": "error", "text": "Falha ao processar o comando.",
                "speak": "Não consegui processar agora, chefia. " + QUIPS["error"],
                "details": type(exc).__name__, "level": "crit", "place": None,
                "updated": datetime.now().strftime("%H:%M:%S"),
            }
        self.ready.emit(result)


# ---------------------------------------------------------------------------
# Síntese: uma única voz — XTTS v2 em POST /speak (:8001)
# ---------------------------------------------------------------------------

class TtsWorker(QThread):
    """Thread única de voz: XTTS v2, cache em disco, fala por frase."""

    audio_ready = Signal(str, bool)
    failed = Signal(str)
    engine_ready = Signal(str)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self._mutex = QMutex()
        self._wake = QWaitCondition()
        self._queue = []
        self._active = True

    # -- API pública (chamada da thread da UI) ---------------------------
    def submit(self, text):
        # Única sanitização de todo o caminho; o restante consome texto limpo.
        clean = shape_for_speech(text)
        if not clean:
            return
        self._mutex.lock()
        self._queue.append(clean)
        self._wake.wakeAll()
        self._mutex.unlock()

    def stop(self):
        self._mutex.lock()
        self._active = False
        self._wake.wakeAll()
        self._mutex.unlock()
        self.requestInterruption()
        if self.isRunning():
            self.wait(4000)

    # -- Único motor -----------------------------------------------------
    def _synth(self, phrase, path):
        """POST /speak no severino-voice: a mesma voz clonada, sempre.

        Fallback (dez/2026): se o XTTS falhar no servidor, o severino-voice
        responde com Kokoro-82M (voz pronta pt-BR, Apache-2.0) quando
        ``SEVERINO_TTS_FALLBACK=kokoro`` — o header
        ``X-Severino-Tts-Engine`` diz qual motor falou. A HUD não troca
        de voz por conta própria.
        """
        base = str(self.config.get("voice.tts_url", "http://127.0.0.1:8001") or "").rstrip("/")
        if not base:
            raise RuntimeError("voice.tts_url vazio")
        response = requests.post(
            base + "/speak", json={"text": phrase},
            timeout=float(self.config.get("voice.tts_timeout", 60) or 60),
        )
        if response.status_code != 200 or len(response.content) <= 44:
            raise RuntimeError("XTTS v2 indisponível (%s)" % response.status_code)
        with open(path, "wb") as handle:
            handle.write(response.content)
        return path

    def _prune_cache(self):
        try:
            files = sorted(
                (item for item in voice_cache_dir().glob("*.wav") if item.is_file()),
                key=lambda item: item.stat().st_mtime,
            )
            limit = int(self.config.get("voice.cache_max", 240) or 240)
            for old in files[:-limit]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    def _synthesize(self, phrase):
        """Devolve (caminho, veio_do_cache). Sem fallback de voz: só XTTS v2."""
        use_cache = bool(self.config.get("voice.cache_enabled", True))
        if use_cache:
            target = voice_cache_dir() / ("%s.wav" % cache_key_for(phrase, self.config))
            if target.is_file() and target.stat().st_size > 44:
                return str(target), True
        else:
            target = voice_cache_dir() / ("tmp-%d.wav" % int(time.time() * 1000))
        try:
            self._synth(phrase, str(target))
        except Exception as exc:
            # Falha silenciosa para o usuário: nunca troca por outra voz.
            self.failed.emit("Voz XTTS v2 indisponível (%s)" % type(exc).__name__)
            return None, False
        if not target.is_file() or target.stat().st_size <= 44:
            return None, False
        if use_cache:
            self._prune_cache()
        return str(target), use_cache

    # -- Loop da thread --------------------------------------------------
    def run(self):
        self.engine_ready.emit("xtts_v2")
        while True:
            self._mutex.lock()
            while not self._queue and self._active:
                self._wake.wait(self._mutex)
            active = self._active
            batch = list(self._queue)
            self._queue = []
            self._mutex.unlock()
            if not active or self.isInterruptionRequested():
                break
            for text in batch:
                for phrase in speech_phrases(text, int(self.config.get("voice.phrase_chars", 170) or 170)):
                    if self.isInterruptionRequested():
                        return
                    audio, from_cache = self._synthesize(phrase)
                    if audio:
                        self.audio_ready.emit(audio, from_cache)


# ---------------------------------------------------------------------------
# Fachada usada pela HUD
# ---------------------------------------------------------------------------

class VoiceAssistant(QObject):
    """Fachada: voz, texto, interpretação, narração em fila e cache."""

    heard = Signal(str)
    answered = Signal(dict)
    error = Signal(str)
    listening = Signal(bool)
    engine = Signal(str)

    def __init__(self, config, bus=None, parent=None):
        super().__init__(parent)
        self.config = config
        self.bus = bus
        self.enabled = bool(config.get("voice.enabled", True))
        self.text_mode = False
        self.last = {}
        self._listener = None
        self.screen_provider = None
        self._player = None
        self._audio = None
        self._audio_queue = []
        self._current_audio = ""
        self._cache_files = set()
        self._temp_files = set()
        self._tts = TtsWorker(config, self)
        self._workers = []
        self._tts.audio_ready.connect(self._audio_ready)
        self._tts.failed.connect(self._on_error)
        self._tts.engine_ready.connect(self.engine.emit)

    def start(self):
        if not self.enabled:
            self._post("VOZ", "desativada em config.json", "warn")
            return
        try:
            self._listener = VoiceListener(self.config, self)
            self._listener.heard.connect(self.heard)
            self._listener.failed.connect(self._on_listener_error)
            self._listener.state.connect(self._on_listener_state)
            self._listener.start()
            self.text_mode = False
            self._post("VOZ", "comando por voz ativo (🎙 ou Ctrl+Shift+V)", "ok")
        except Exception as exc:
            self.text_mode = True
            self._on_error("voz indisponível (%s) — modo texto ativo" % type(exc).__name__)
        # Warm-up silencioso: nada de inferência na thread da interface.
        self._tts.start()

    def trigger(self):
        if self._listener is not None and self._listener.isRunning() and not self.text_mode:
            self._listener.trigger()
        else:
            self._post("VOZ", "microfone indisponível · use o campo de texto", "warn")

    def submit(self, text):
        value = str(text or "").strip()
        if not value:
            return None
        if not self.enabled:
            self._post("VOZ", "voz desativada em config.json", "warn")
            return None
        self._post("VOZ", "ouvido: %s" % value[:80], "info")
        context = self.config.voice_context() if hasattr(self.config, "voice_context") else {}
        if callable(self.screen_provider):
            try:
                context["screen"] = self.screen_provider()
            except Exception:
                pass
        worker = CommandWorker(self.config, value, context, self)
        self._workers.append(worker)
        worker.ready.connect(self._on_answer)
        worker.finished.connect(lambda w=worker: self._forget(w))
        worker.start()
        return value

    def _forget(self, worker):
        if worker in self._workers:
            self._workers.remove(worker)

    def _on_answer(self, result):
        self.last = result
        self.answered.emit(result)
        self._post("VOZ", "%s · %s" % (result.get("title", "?"), result.get("text", "")[:90]),
                   "ok" if result.get("ok") else "warn")
        if result.get("agente") or result.get("intencao"):
            # SEVERINO não está em overlay.popup_keys: entra no log sem toast.
            sinais = ", ".join(result.get("sinais") or []) or "—"
            self._post("SEVERINO", "%s · intenção %s · sinais %s · didático %s" % (
                result.get("agente", "severino"), result.get("intencao", "—"),
                sinais[:120], "sim" if result.get("didatico") else "não"), "info")
        if self.enabled:
            # Texto falado canônico: shape_for_speech roda uma vez em TtsWorker.submit.
            self._tts.submit(result.get("speak") or result.get("text", ""))

    # -- Fila de reprodução ----------------------------------------------
    def _ensure_player(self):
        if QMediaPlayer is None or self._player is not None:
            return self._player is not None
        self._audio = QAudioOutput(self)
        self._audio.setVolume(0.9)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        return True

    def _play_next(self):
        if not self._audio_queue:
            self._current_audio = ""
            return
        if not self._ensure_player():
            self._audio_queue.clear()
            return
        path = self._audio_queue.pop(0)
        self._current_audio = path
        try:
            self._player.setSource(QUrl.fromLocalFile(path))
            self._player.play()
        except Exception as exc:
            self._on_error("áudio indisponível (%s)" % type(exc).__name__)

    def _audio_ready(self, path, from_cache):
        """Enfileira o WAV: cache toca em milissegundos, sem recriar o player."""
        if not path:
            return
        (self._cache_files if from_cache else self._temp_files).add(path)
        self._audio_queue.append(path)
        idle = (self._player is None or
                self._player.playbackState() != getattr(QMediaPlayer, "PlayingState", 1))
        if idle:
            self._play_next()
        self.answered.emit({"kind": "audio", "path": path, "cache": bool(from_cache)})

    def _on_media_status(self, status):
        if QMediaPlayer is None or status != QMediaPlayer.EndOfMedia:
            return
        if self._current_audio:
            QTimer.singleShot(80, self._play_next)

    def _cleanup_audio(self):
        self._audio_queue = []
        current = self._current_audio
        self._current_audio = ""
        for path in list(self._temp_files):
            if path == current:
                continue
            self._temp_files.discard(path)
            try:
                if is_local_path(path):
                    os.remove(path)
            except OSError:
                pass
        # Cache permanece em disco; os arquivos temporários do edge são os
        # únicos que podem ser removidos com segurança.
        if current in self._temp_files:
            try:
                if is_local_path(current):
                    os.remove(current)
            except OSError:
                pass
            self._temp_files.discard(current)

    # -- Eventos ---------------------------------------------------------
    def _on_listener_state(self, state):
        self.listening.emit(state == "ESCUCHANDO")

    def _on_listener_error(self, message):
        if not message:
            return
        self.text_mode = True
        self._on_error(message)

    def _on_error(self, message):
        if not message:
            return
        self.error.emit(message)
        self._post("VOZ", message, "warn")

    def _post(self, key, message, level):
        if self.bus is not None:
            self.bus.post(key, message, level)

    def describe(self):
        profile = voice_profile_dir()
        ref = profile / str(self.config.get("voice.ref_wav", "severino_ref.wav"))
        base = str(self.config.get("voice.tts_url", "http://127.0.0.1:8001") or "").rstrip("/")
        return [
            "VOZ: %s · XTTS v2 único em %s · perfil %s" % (
                "ATIVO" if self.enabled else "OFF", base,
                "PRONTO" if ref.is_file() else "AGUARDANDO WAV"),
            "CACHE: %d frases em %s" % (len(self._cache_files), voice_cache_dir().name),
            "MODO TEXTO %s · FILA %d" % ("ON" if self.text_mode else "OFF", len(self._audio_queue)),
        ]

    def stop(self):
        if self._listener is not None:
            self._listener.stop()
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        self._cleanup_audio()
        self._tts.stop()
        for worker in list(self._workers):
            if worker.isRunning():
                worker.wait(2000)
