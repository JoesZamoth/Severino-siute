"""Uma única ponte de fala para wake word, cena e briefing."""

from pathlib import Path

from wake_word import briefing, cli, scene, speak


class _Response:
    status_code = 200
    content = b"RIFFfake-wave"


class _Client:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json, timeout))
        return _Response()


def test_ponte_unica_aponta_para_o_servico_canonical(monkeypatch):
    client = _Client()
    monkeypatch.delenv("SEVERINO_VOICE_URL", raising=False)
    assert speak.fetch("Bom dia, chefia.", client=client) == _Response.content
    assert client.calls[0][0] == "http://127.0.0.1:8001/speak"
    assert client.calls[0][1] == {"text": "Bom dia, chefia."}

    monkeypatch.setenv("SEVERINO_VOICE_URL", "http://127.0.0.1:9999/")
    speak.fetch("Outra frase", client=client)
    assert client.calls[1][0] == "http://127.0.0.1:9999/speak"


def test_sem_sintetizadores_duplicados_nos_chamadores():
    for module in (cli, scene, briefing):
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert "sd.play(" not in source, module.__name__
        assert "/api/speak" not in source, module.__name__
    source = Path(speak.__file__).read_text(encoding="utf-8")
    assert source.count("sd.play(") == 1
    assert "{voice_url()}/speak" in source
