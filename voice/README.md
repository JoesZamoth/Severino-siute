# severino-voice

Microserviço isolado de voz do **S.E.V.E.R.I.N.O.** — o cérebro conversacional da Thrive Business Holder LTDA.

Este serviço **apenas sintetiza fala**. Ele não altera telas, rotas, tabelas, schemas, `@base44/sdk` nem qualquer arquivo do ERP. Não há integração direta com banco de dados.

## Arquitetura

| Item | Valor |
|---|---|
| Framework | FastAPI |
| Modelo | `tts_models/multilingual/multi-dataset/xtts_v2` (Coqui TTS) |
| Idioma | `pt` (português) |
| Clonagem de voz | `../assets/severino_ref.wav` |
| Dispositivo | CUDA quando `torch.cuda.is_available()` |
| Precisão | **fp32** — fp16 quebra o condicionamento do XTTS 0.22 nesta GPU |
| Rota | `POST /speak` → `audio/wav` |

## Pré-requisitos

- Python 3.9 – 3.11
- NVIDIA com CUDA instalado (projetado para GPU de 6 GB, convivendo com Ollama)
- Áudio de referência da voz do S.E.V.E.R.I.N.O. em:

```
C:\empresa\03-SERVICOS\assets\severino_ref.wav
```

> ✅ O arquivo já está no acervo: WAV estéreo, 48 kHz, 16 bits, 12,2 s. O XTTS faz resample automaticamente. Sem ele, o serviço sobe, mas `/speak` responde `503`.

## Instalação

### 1. Ambiente virtual

```powershell
cd C:\empresa\03-SERVICOS\severino-suite\voice
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

### 2. PyTorch com CUDA

Nesta máquina (GTX 1060 6 GB) use **CUDA 11.8**:

```powershell
pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu118
```

Para CUDA 12.1 troque por `cu121`. O `requirements.txt` já fixa `spacy==3.7.5`/`thinc==8.2.5`, necessários porque o spaCy 3.8 não tem wheel para Python 3.9. Se `torch.cuda.is_available()` retornar `False`, o serviço cai para CPU (mais lento).

### 3. Dependências

```powershell
pip install -r requirements.txt
```

As versões ficaram fixadas em `transformers==4.44.2`/`tokenizers==0.19.1` porque o Coqui TTS 0.22 importa `BeamSearchScorer`, removido em versões novas do Transformers. O pacote `bitsandbytes` foi removido deste ambiente: a versão anterior quebrava a importação do GPT2 com CUDA 11.8 na GTX 1060; o XTTS não precisa dele.

Depois do `pip install`, aplique o ajuste de compatibilidade do `bangla` no Python 3.9 (o TTS o importa mesmo usando apenas `pt`):

```powershell
py -3 scripts\patch_bangla_py39.py
```

Na primeira execução o Coqui TTS baixa o modelo XTTS v2 (~1,9 GB) para o cache do usuário. O serviço define `COQUI_TOS_AGREED=1` para aceitar os termos de forma não interativa — o XTTS v2 é distribuído sob **CPML (uso não comercial)**; para uso comercial da Thrive, troque por um modelo com licença comercial antes de publicar.

## Execução

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Para expor a outros serviços na rede local, troque `--host` por `0.0.0.0` (e proteja o acesso com firewall/proxy).

## API

### `POST /speak`

Request:

```json
{ "text": "Bom dia. Diagnóstico concluído: três gargalos críticos e um plano de ação em seis etapas." }
```

Response: `200 OK` · `Content-Type: audio/wav` · corpo binário do áudio.

Exemplo com PowerShell:

```powershell
$body = @{ text = "Bom dia. Diagnóstico concluído." } | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8001/speak -Method Post `
  -Body $body -ContentType "application/json" `
  -OutFile severino.wav
```

Exemplo com curl:

```bash
curl -X POST http://127.0.0.1:8001/speak \
  -H "Content-Type: application/json" \
  -d '{"text":"Bom dia. Diagnóstico concluído."}' \
  --output severino.wav
```

### `GET /health`

Retorna `device`, `fp16`, idioma, caminho e assinatura do áudio de referência, `speed`, estado do cache (`cache_entries`/`cache_max`), retrato de hardware (`hardware`: CUDA, VRAM livre/total e aviso de folga) e eventuais erros de carregamento.

### `GET /`

Identificação do serviço.

## VRAM e convivência com Ollama

- O XTTS v2 roda em **fp32** por padrão. Tentativas de `.half()` em CUDA 11.8 + GTX 1060 geram `mixed dtype` no condicionamento do XTTS 0.22, então `SEVERINO_FP16=1` é ignorado com aviso no log.
- Isso usa mais VRAM do que fp16, mas o cascade mantém a voz **desligada até uma chamada `/voice/*`**, liberando a placa para o Ollama no resto do tempo.
- O modelo é carregado **uma única vez** no startup e protegido por `threading.Lock` (o XTTS não é thread-safe).
- `torch.cuda.empty_cache()` é chamado antes da síntese e no desligamento.

## Variáveis de ambiente

Copie `.env.example` para `.env`.

| Variável | Padrão | Finalidade |
|---|---|---|
| `SEVERINO_TTS_MODEL` | `tts_models/multilingual/multi-dataset/xtts_v2` | Modelo Coqui |
| `SEVERINO_LANGUAGE` | `pt` | Idioma da síntese |
| `SEVERINO_DEVICE` | `auto` | `auto`, `cuda` ou `cpu` |
| `SEVERINO_FP16` | `0` | Legado; `1` é ignorado com aviso (XTTS instável em fp16) |
| `SEVERINO_TTS_SPEED` | `1.05` | Velocidade da fala (0.5–2.0; 1.10+ come a dicção) |
| `SEVERINO_TTS_CACHE_MAX` | `64` | Máximo de áudios em cache na memória |
| `SEVERINO_SPEAKER_WAV` | `../assets/severino_ref.wav` | Voz de referência |
| `SEVERINO_MAX_CHARS` | `1200` | Limite por requisição |
| `SEVERINO_KEEP_OUTPUT` | `0` | Salvar cópia em `output/` |
| `SEVERINO_OUTPUT_DIR` | `./output` | Pasta das cópias |
| `SEVERINO_LOG_LEVEL` | `INFO` | Nível de log |

## Velocidade, cache e referência de voz

O gargalo da resposta falada é a síntese (XTTS), não o modelo de texto. Três ajustes atuam sobre ele:

1. **Referência normalizada** — o WAV em `../assets/severino_ref.wav` passou por `highpass=f=80,loudnorm=I=-19:TP=-3:LRA=11` (de -35 dB para -22 dB médios), sem `afftdn`: o denoise deixava a fala apressada e perdia palavras. Cópia do original em `%TEMP%\opencode\backup-severino-2026-11-25\severino_ref.wav`.
2. **`SEVERINO_TTS_SPEED=1.05`** — passado como `speed=` ao `tts_to_file`, com validade observável em `GET /health` e no header `X-Severino-Speed`.
3. **Cache em memória** — áudios já gerados são reaproveitados por texto, modelo, idioma, velocidade e assinatura do WAV (`tamanho:mtime`). Falas canônicas como "Sim, senhor." ficam instantâneas após o primeiro uso. O header `X-Severino-Cache` informa `hit` ou `miss`, e `/health` mostra `cache_entries`/`cache_max`.

O núcleo complementa isso com `MODO FALA` no prompt quando `voice=true`: no máximo 2 frases curtas, sem listas ou markdown.

> O XTTS gera o WAV inteiro antes de responder, e o cliente desktop usa `SoundPlayer` (não aceita stream). Por isso não há streaming de áudio de verdade nesta versão; o cache é o caminho rápido para falas repetidas.

## Erros comuns

| Status | Causa | Ação |
|---|---|---|
| `503` | `Modelo TTS ainda não foi carregado` | Verificar `GET /health` e logs do startup |
| `503` | `Áudio de referência ausente` | Colocar `severino_ref.wav` em `C:\empresa\03-SERVICOS\assets\` |
| `422` | Texto vazio ou acima de `MAX_CHARS` | Ajustar a requisição |
| `500` | Falha na síntese | Verificar VRAM livre e logs em `cascade/logs/voice.log` |

## Wake word — “Ô Severino”

Detector em português com **Vosk** (`vosk-model-small-pt-0.3`, ~40 MB), baixado automaticamente para `voice/models/` na primeira execução.

Frases de chamada (configuráveis em `SEVERINO_WAKE_PHRASES`, separadas por `|`):

```
ativar estação | ô severino | o severino | severino | cadê o severino | cade o severino
```

A frase principal é **“ativar estação”**. Ela acorda o plantão e abre o ditado,
como as demais; o reconhecedor também aceita “ativa estação” e a forma com
artigo (“ativar a estação”). Para usar somente essa frase, defina
`SEVERINO_WAKE_PHRASES=ativar estação`. Manter “severino” preserva os comandos
explícitos de cena, como “Severino, iniciar cena”.

No disparo, o wake notifica a **HUD nativa** pela rota local já existente
`POST https://127.0.0.1:8765/api/comando` com `{"text":"ativar estação","speak":false}`.
Isso mostra a tela inicial limpa (MODO COMANDO, sem overlay e com o globo em
repouso) antes mesmo do ditado. Se a HUD estiver fechada, o ditado local segue
normal. Ajustes: `SEVERINO_MOBILE_URL`, `SEVERINO_MOBILE_TOKEN` (mesmo valor usado
pela HUD) e `SEVERINO_HUD_TIMEOUT` (padrão `2 s`).

A frase de chamada abre o ditado. A **cena de entrada** só abre por atalho global
`Ctrl+Alt+E` ou comando explícito — **“Severino, iniciar cena”** ou **“modo
trabalho”**. Palmas e picos de áudio estão **desligados por padrão**
(`SEVERINO_CLAP_ENABLED=false`); era essa a origem do disparo falso contínuo.
Se quiser o gesto de volta, configure `SEVERINO_CLAP_ENABLED=true`: aí o portão
passa a exigir linha de base silenciosa, dois impulsos curtos separados por
**250–900 ms** com silêncio entre eles. Mesmo assim, o cooldown mínimo da cena é
de **30 s**, válido também entre processos, e o motivo do disparo vai para o log.
A frase de chamada continua com armado de 1,5 s e suspensão durante gravação e
resposta.

Ao reconhecer uma das frases:

1. **bip discreto imediato** (880 Hz, 110 ms, gerado em memória) — toca em thread própria, antes da gravação;
2. grava o comando seguinte até silêncio (máx. 10 s, VAD por RMS);
3. transcreve e envia `POST /api/severino` ao núcleo na porta 8002;
4. fala a resposta via `POST /speak` quando o TTS estiver disponível.

Ao reconhecer o atalho ou o comando de voz, `wake_word/scene.py` envia a saudação
a `POST http://127.0.0.1:8001/speak` e abre somente os apps permitidos. Sem
`SEVERINO_SCENE_APPS` (ou com valor `none`), abre **nenhum app**: só a saudação.
O atalho global vive em `../../pc-assistant/hotkey.py` e roda em processo separado;
nenhum caminho arbitrário é aceito e a denylist de ferramentas críticas vence.

Dizer **“bom dia”** ou **“briefing”** não chama o modelo: a wake word lê
`GET /api/briefing` na estação PC (token local) e fala o resumo da memória e do
estado da máquina. O mesmo resumo pode ser disparado por `Ctrl+Alt+B`.

Se quiser a frase pré-gravada “Tô na área, chefia! Cara e crachá...” no lugar do bip, configure `SEVERINO_WAKE_FEEDBACK_WAV` com o caminho do WAV.

```powershell
cd C:\empresa\03-SERVICOS\severino-suite\voice
py -3 -m wake_word.cli
```

Variáveis da cena: `SEVERINO_SCENE_APPS` (padrão vazio: nenhum app; ex.:
`notepad;calc`; `none` também desativa), `SEVERINO_CLAP_ENABLED=false`,
`SEVERINO_SCENE_GREETING`, `SEVERINO_SCENE_COOLDOWN=30` (mínimo de 30 s),
`SEVERINO_SCENE_STATE_FILE` (timestamp do último disparo, padrão
`state/scene_last_trigger.txt`), `SEVERINO_SCENE_MIN_GAP=0.25`,
`SEVERINO_SCENE_MAX_GAP=0.9`, `SEVERINO_SCENE_ARM_SECONDS`,
`SEVERINO_WAKE_COOLDOWN`, `SEVERINO_ENTRY_COOLDOWN`,
`SEVERINO_ENTRY_ARM_SECONDS=1.5`, `SEVERINO_ENTRY_BUSY_SECONDS=12`,
`SEVERINO_CLAP_THRESHOLD=0.05`, `SEVERINO_CLAP_CREST=2.0`,
`SEVERINO_CLAP_MIN_GAP=0.25` e `SEVERINO_CLAP_MAX_GAP=0.9`.

### Ditado offline (Ctrl+Alt+D)

O mesmo Vosk e o gravador VAD também servem para ditado sem dizer a wake word:

```powershell
py -3 -m wake_word.dictate                       # grava, transcreve e cola (Ctrl+V)
py -3 -m wake_word.dictate --no-paste            # só na área de transferência
py -3 -m wake_word.dictate --file audio.wav --no-paste
```

O atalho é registrado por `../../pc-assistant/hotkey.py` (`Ctrl+Alt+D`, configurável por `SEVERINO_DICTATE_HOTKEY`) e o log fica em `cascade/logs/dictate.log`. Limites padrão: 30 s de gravação e 1,5 s de silêncio (`SEVERINO_DICTATE_MAX_SECONDS` / `SEVERINO_DICTATE_SILENCE_TIMEOUT`). Nada é enviado para a nuvem.

## Camada voice-first (dez/2026) — melhores ferramentas, opt-in

Tudo aqui é opt-in por flags no `.env`; sem elas, o comportamento é o
antigo (Vosk + XTTS). Nada foi instalado nem testado — instale e teste
no PC (GTX 1060, 6 GB, CUDA 11.8) seguindo os passos do resumo em
`~/workspace/severino-melhorias-2026-12-07.md` (fora do repo).

| Camada | Escolha | Por quê | Flag |
|---|---|---|---|
| STT (ditado/conversa) | faster-whisper `small` | MIT, até 4x mais rápido que o Whisper de referência, mesma precisão, menos VRAM (SYSTRAN). Vosk continua para comandos curtos. | `SEVERINO_STT_ENGINE=faster-whisper`, `SEVERINO_STT_MODEL=small` |
| Wake word always-on | openWakeWord (ONNX) | Apache-2.0, ~1,3 MB, ~2-3 ms/frame em CPU, <0,5 falsos/hora. **Exige modelo `.onnx` treinado para "ô severino" — não existe pré-treinado pt-BR.** | `SEVERINO_WAKE_ENGINE=openwakeword`, `SEVERINO_WAKE_MODEL=...` |
| VAD (fim de fala) | Silero VAD | MIT, ~2 MB, <1 ms/chunk em CPU; corta no fim real da frase. | `SEVERINO_VAD_ENGINE=silero` |
| TTS fallback | Kokoro-82M (`pf_dora`) | Apache-2.0, 82M, pt-BR, rápido em CPU/GPU. Voz pronta — NÃO clona a voz do Severino. | `SEVERINO_TTS_ENGINE=xtts` (padrão), `SEVERINO_TTS_FALLBACK=kokoro` |
| TTS clonado (comercial) | Qwen3-TTS (futuro) | Apache-2.0, clonagem com 3 s de áudio, streaming. Não implementado aqui — exigiria outro modelo ~1,7 GB. | — |

**CUDA 11.8 (GTX 1060):** fixe `ctranslate2==3.24.0` e
`faster-whisper<1.2` — o ctranslate2 4.x exige CUDA 12. Em CPU, use
`SEVERINO_STT_DEVICE=cpu` + `compute int8`. O modelo `small` usa ~2 GB
de VRAM; com Ollama + XTTS residentes, prefira `tiny`/`base` se a VRAM
apertar. **Kokoro no Windows precisa do `espeak-ng` instalado** para o
G2P de pt-BR. **XTTS v2 é CPML (não comercial):** para uso comercial,
troque o padrão para Kokoro (`SEVERINO_TTS_ENGINE=kokoro`) ou licencie
outro modelo — trocar só o fallback não resolve.

## Isolamento (regra do AGENTS.md)

O código do serviço fica em `voice/` e não grava fora dele em tempo de execução. O diretório `../../assets/` é consumido como origem da voz de referência; o WAV normalizado foi substituído ali de forma pontual na Fase 1, com o original preservado em backup (ver seção acima). Nenhuma rota, tela ou tabela do ERP foi alterada.
