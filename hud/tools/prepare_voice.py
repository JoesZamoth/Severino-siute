#!/usr/bin/env python3
"""Prepara a referência vocal isolada do S.E.V.E.R.I.N.O.

Converte qualquer áudio de entrada para WAV mono 24 kHz, normaliza o pico para
-3 dBFS e recorta os primeiros 9,5 segundos (evita ruído de fundo no final).
O resultado e a transcrição oficial ficam em ``state/voice_profile``.

Uso:
    py -3 tools/prepare_voice.py "C:\\caminho\\minha_voz.wav"
    py -3 tools/prepare_voice.py            # reprocessa o WAV já existente

Requer ffmpeg no PATH ou, como alternativa, librosa + soundfile + numpy.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "state" / "voice_profile"
TARGET = PROFILE / "severino_ref.wav"
TRANSCRIPT_FILE = PROFILE / "severino_ref.txt"

TRANSCRIPT = (
    "Atleta de salto com vara. É o famoso pula-catraca. Mas na minha catraca "
    "ninguém vai pular minha catraca não, muito menos com vara."
)

SAMPLE_RATE = 24000
DURATION_SECONDS = 9.5
PEAK_DBFS = -3.0
FALLBACK_INPUT = Path(r"C:\empresa\03-SERVICOS\assets\severino_ref.wav")


def decode_with_ffmpeg(source):
    """Decodifica, recorta e redimensiona via ffmpeg; devolve float32 mono."""
    executable = shutil.which("ffmpeg")
    if not executable:
        return None
    command = [
        executable, "-v", "error", "-y", "-i", str(source),
        "-t", "%.2f" % DURATION_SECONDS, "-ac", "1", "-ar", str(SAMPLE_RATE),
        "-f", "f32le", "pipe:1",
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    process = subprocess.run(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=flags, check=False,
    )
    if process.returncode != 0 or not process.stdout:
        detail = process.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError("ffmpeg falhou: %s" % (detail or "sem áudio decodificado"))
    import numpy as np

    return np.frombuffer(process.stdout, dtype="<f4").astype("float32").copy()


def decode_with_librosa(source):
    """Fallback puro Python quando o ffmpeg não está no PATH."""
    try:
        import librosa
    except ImportError as exc:
        raise RuntimeError("instale ffmpeg ou 'pip install librosa soundfile numpy'") from exc
    samples, _samplerate = librosa.load(
        str(source), sr=SAMPLE_RATE, mono=True, duration=DURATION_SECONDS)
    return samples.astype("float32")


def normalize_peak(samples):
    import numpy as np

    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    if peak <= 0.0:
        raise RuntimeError("áudio silencioso: não há o que normalizar")
    gain = (10.0 ** (PEAK_DBFS / 20.0)) / peak
    return np.clip(samples * gain, -1.0, 1.0)


def prepare(source):
    PROFILE.mkdir(parents=True, exist_ok=True)
    source = Path(source).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError("áudio de entrada não encontrado: %s" % source)

    try:
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError("soundfile é necessário para salvar o WAV") from exc

    samples = decode_with_ffmpeg(source)
    used = "ffmpeg"
    if samples is None:
        samples = decode_with_librosa(source)
        used = "librosa"
    samples = normalize_peak(samples)
    sf.write(str(TARGET), samples, SAMPLE_RATE, subtype="PCM_16")
    TRANSCRIPT_FILE.write_text(TRANSCRIPT + "\n", encoding="utf-8")
    seconds = len(samples) / float(SAMPLE_RATE)
    print("Perfil vocal pronto:")
    print("  WAV: %s" % TARGET)
    print("  Mono %d Hz · %.2f s · pico %.1f dBFS · via %s" % (
        SAMPLE_RATE, seconds, PEAK_DBFS, used))
    print("  Transcrição: %s" % TRANSCRIPT_FILE)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default="",
                        help="áudio de origem (padrão: o WAV atual ou o da instalação original)")
    parser.add_argument("--force", action="store_true",
                        help="reprocessa mesmo que o destino já exista")
    args = parser.parse_args(argv)

    source = Path(args.input).expanduser() if args.input else (
        TARGET if TARGET.is_file() else FALLBACK_INPUT)
    if source.resolve() == TARGET.resolve() and not args.force and TARGET.is_file():
        # Reescreve só a transcrição; o áudio já está no formato correto.
        PROFILE.mkdir(parents=True, exist_ok=True)
        TRANSCRIPT_FILE.write_text(TRANSCRIPT + "\n", encoding="utf-8")
        print("Transcrição oficial atualizada: %s" % TRANSCRIPT_FILE)
        return 0
    try:
        return prepare(source)
    except Exception as exc:
        print("Falha: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
