"""Ditado offline: grava (ou lê um WAV), transcreve com Vosk e cola no app ativo.

Uso:
    py -3 -m wake_word.dictate                 # grava até silêncio e cola
    py -3 -m wake_word.dictate --no-paste      # só deixa na área de transferência
    py -3 -m wake_word.dictate --file audio.wav --no-paste

Nenhuma nuvem, nenhuma chave e nenhuma rota nova: reusa o modelo Vosk do wake
word e o gravador VAD já existentes. O atalho que dispara isto fica em
`pc-assistant/hotkey.py` (padrão Ctrl+Alt+D, confirmado como livre nesta máquina).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word.detector import SAMPLE_RATE, model_path  # noqa: E402
from wake_word.feedback import play_feedback  # noqa: E402
from wake_word.recorder import record_command  # noqa: E402

LOGGER = logging.getLogger("severino.dictate")
SAMPLE_WIDTH = 2  # PCM16 mono


def pcm_from_wav(path: Path) -> bytes:
    """Converte qualquer WAV para PCM16 mono 16 kHz usando ffmpeg."""
    if not Path(path).is_file():
        raise FileNotFoundError(f"WAV não encontrado: {path}")
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(path),
        "-ar", str(SAMPLE_RATE), "-ac", "1", "-f", "s16le", "-",
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return result.stdout


def transcribe_pcm(pcm: bytes) -> str:
    """Transcreve PCM16 mono 16 kHz com o modelo Vosk local, em blocos.

    Rota nova (dez/2026): se ``SEVERINO_STT_ENGINE=faster-whisper``,
    tenta primeiro o faster-whisper (``wake_word.stt``) e cai para o
    Vosk abaixo quando ele falha ou devolve vazio. O padrão continua
    sendo Vosk — nada muda sem a flag.
    """
    if os.getenv("SEVERINO_STT_ENGINE", "vosk").strip().lower() == "faster-whisper":
        try:
            from wake_word.stt import transcribe_pcm_routed

            text = transcribe_pcm_routed(pcm)
            if text:
                return text
        except Exception as exc:  # noqa: BLE001 - fallback deliberado
            LOGGER.warning("STT faster-whisper falhou (%s); usando Vosk.", exc)
    from vosk import KaldiRecognizer, Model

    recognizer = KaldiRecognizer(Model(str(model_path())), SAMPLE_RATE)
    recognizer.SetWords(False)
    block = SAMPLE_RATE * SAMPLE_WIDTH  # 1 segundo
    parts: list[str] = []
    for offset in range(0, len(pcm), block):
        chunk = pcm[offset:offset + block]
        if not chunk:
            continue
        if recognizer.AcceptWaveform(chunk):
            text = json.loads(recognizer.Result()).get("text", "")
            if text.strip():
                parts.append(text.strip())
    tail = json.loads(recognizer.FinalResult()).get("text", "").strip()
    if tail:
        parts.append(tail)
    return " ".join(parts).strip()


def transcribe_wav(path: Path) -> str:
    return transcribe_pcm(pcm_from_wav(path))


def set_clipboard(text: str) -> None:
    """Area de transferência sem dependências extras (Tkinter embutido)."""
    import tkinter as tk

    root = tk.Tk()
    try:
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
    finally:
        root.destroy()


def paste_text() -> None:
    """Ctrl+V na janela ativa (Windows). Chamado só após confirmação do atalho."""
    if sys.platform != "win32":
        LOGGER.info("Paste automático disponível apenas no Windows.")
        return
    import ctypes

    vk_control, vk_v, keyup = 0x11, 0x56, 0x0002
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_control, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_v, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_v, 0, keyup, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_control, 0, keyup, 0)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Ditado offline S.E.V.E.R.I.N.O.")
    parser.add_argument("--file", type=Path, help="Transcreve um WAV em vez de gravar.")
    parser.add_argument("--no-paste", action="store_true", help="Não cola na janela ativa.")
    parser.add_argument("--no-beep", action="store_true", help="Não toca o bip de início.")
    parser.add_argument("--max-seconds", type=float,
                        default=float(os.getenv("SEVERINO_DICTATE_MAX_SECONDS", "30")))
    parser.add_argument("--silence-timeout", type=float,
                        default=float(os.getenv("SEVERINO_DICTATE_SILENCE_TIMEOUT", "1.5")))
    return parser.parse_args(argv)


def main(argv=None) -> int:
    logging.basicConfig(level=os.getenv("SEVERINO_LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    args = parse_args(argv)

    if not args.no_beep and args.file is None:
        play_feedback()

    if args.file is not None:
        pcm = pcm_from_wav(args.file)
    else:
        pcm = record_command(
            max_seconds=args.max_seconds,
            silence_timeout=args.silence_timeout,
        ).audio

    text = transcribe_pcm(pcm)
    if not text:
        print("Nada entendido, chefia. Tente de novo.", flush=True)
        return 1

    set_clipboard(text)
    if not args.no_paste:
        paste_text()
    print(text, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
