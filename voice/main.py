"""Atalho para subir o serviço com: uvicorn main:app --host 0.0.0.0 --port 8001.

A implementação real está em app/main.py. Este arquivo apenas reexporta a app,
sem alterar rotas, modelos ou lógica.
"""

from app.main import app

__all__ = ["app"]
