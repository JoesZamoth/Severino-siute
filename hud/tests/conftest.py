"""Configuração de testes PySide6: nunca abrir janela real na CI."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
