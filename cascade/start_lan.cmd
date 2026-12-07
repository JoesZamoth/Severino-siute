@echo off
setlocal
cd /d C:\empresa\03-SERVICOS
set CASCADE_ALWAYS_ON=1
set CASCADE_IDLE_SECONDS=900
set PYTHONIOENCODING=utf-8
echo Site e suporte na rede local. Estacao PC permanece apenas neste PC.
py -3 -m uvicorn cascade.main:app --host 0.0.0.0 --port 8080
