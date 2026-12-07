# S.E.V.E.R.I.N.O. — Central de Comando HUD (Fases 1–3 + HoloOverlay/Voz)

HUD nativa para Windows em **Python + PySide6**: janela sem bordas, tela cheia,
três workspaces, **mesa tática com exatamente 6 widgets**, Dock de mini janelas
interativas (Chromium embutido), núcleo temporal com anéis contra-rotativos,
telemetria persistente com osciloscópio, radar de chuva, system log ao vivo,
clima de Petrópolis, bolsa intraday, RSS de leis, The News, trânsito BR-040,
tarefas, mídia SMTC, streamings TMDB, OpenCode, processos e autostart.

> **Sobreposição dinâmica unificada:** um único `HoloOverlay` modal (~82% da
> tela) atende clique em qualquer card e comando de voz. Ele contém o globo
> holográfico 2.5D, Windy/Nullschool/Blitzortung, TradingView + leitor de
> matérias, árvore de processos/portas/grafo de rede e ProtonMail/Gmail/WhatsApp.
> O globo antigo (`GlobeOverlay`) foi removido — não há dois modais competindo.

> **Voz e narração:** `🎙 VOZ`, `Ctrl+Shift+V` ou campo de texto na barra superior.
> A voz é única: XTTS v2 clonada no `../voice` (severino-voice) (`:8001/speak`), a mesma no
> PC e no celular; o texto é sanitizado uma vez, dividido em frases e cacheado
> em `state/voice_cache`. Conversa livre vai para o assistente original em `:8002`.
> A persona é o **Severino Conspiracionista Bem-Humorado**: dado exato primeiro,
> tirada curta e do mesmo assunto depois (chuva = manipulação climática, dólar =
> distração nos bastidores, BR-040 = portal dimensional, Dock = algoritmo anotando
> tudo). Nada de números inventados, listas, emojis ou markdown na fala.
> SpeechRecognition, Nominatim, LLM e síntese rodam só em `QThread`.

> **Mobile Companion:** PWA Android servida pela própria HUD em `http://IP:8765/`.
> O botão `📱` na barra mostra o IP e o QR Code; as abas do celular usam os mesmos
> dados dos cards, e o comando de voz usa a Web Speech API do Chrome.

Tudo é gratuito e local: **sem chaves de API pagas, sem assinaturas, sem `.exe`
novo e sem tocar em rotas/tabelas do ERP**. Acessos externos apenas a APIs/RSS
públicas (Open-Meteo, Yahoo Finance, Senado, G1, InfoMoney, Nominatim e sites
carregados no WebEngine).

## Estrutura

```
C:\empresa\03-SERVICOS\severino-suite\hud\
├── main.py                       # ponto de entrada
├── config.json                   # preferências (cidade, símbolos, feeds, layout)
├── requirements.txt              # só bibliotecas gratuitas
├── README.md
├── app\
│   ├── config.py                 # config.json + state.json + deep merge
│   ├── theme.py                  # paleta, fontes, QSS
│   ├── logbus.py                 # barramento + SystemLogBar
│   ├── poller.py                 # QThread base (poll assíncrono)
│   ├── hotkey.py                 # Alt+Space global via user32
│   ├── modules\
│   │   ├── clock_weather.py      # relógio, B3/NYSE, Open-Meteo
│   │   ├── market.py             # Yahoo Finance intraday (IBOV, USD, BTC, S&P)
│   │   ├── feeds.py              # RSS de leis + The News (RSS canônico)
│   │   ├── beehiiv_news.py       # RSS canônico do The News
│   │   ├── breaking_news.py      # manchetes URGENTE (≤60 min)
│   │   ├── traffic.py            # BR-040 / eventos de trânsito
│   │   ├── tasks.py              # To-Do local (state/tasks.json)
│   │   ├── spotify_smtc.py       # mídia via Windows.Media.Control
│   │   ├── tmdb.py               # Top 5 streamings (TMDB ou RSS)
│   │   ├── system_metrics.py     # CPU/RAM/rede a cada 2 s
│   │   ├── opencode_monitor.py   # processo, sessão, contexto, último arquivo
│   │   ├── processes.py          # top RAM/CPU, rede, encerramento
│   │   ├── startup.py            # winreg + shell:startup
│   │   ├── gmail.py              # IMAP Gmail (segredos via env)
│   │   ├── agenda.py             # .ics privado (URL/caminho via env)
│   │   └── miniapps.py           # launchers locais (browser/console)
│   ├── services\
│   │   ├── geo_resolver.py       # dicionário + Nominatim + geo_cache.json
│   │   ├── voice_assistant.py    # STT, intenções e TTS em QThread
│   │   └── mobile_server.py      # FastAPI/uvicorn local + REST/WebSocket + QR
│   ├── web\
│   │   ├── holo_globe.html       # Globe.gl local + fly_to/tooltip
│   │   ├── mobile_hud.html       # PWA mobile-first (4 abas + voz central)
│   │   ├── tradingview.html      # IBOV + USDBRL dark
│   │   ├── network_graph.html    # grafo interativo de conexões
│   │   ├── mobile\               # manifest.json, sw.js, ícones 192/512
│   │   └── assets\               # globe.gl, topojson, countries-110m
│   └── widgets\
│       ├── cards.py              # card chanfrado, glow nos containers e decodificação
│       ├── effects.py            # QGraphicsDropShadowEffect reutilizável
│       ├── gauges.py             # medidores circulares
│       ├── mosaic.py             # mesa tática + debounce de 40 ms no resize
│       ├── tactical_map.py       # mapa SVG + nós clicáveis
│       ├── tactical_core.py      # relógio central + anéis contra-rotativos
│       ├── pulse_graph.py        # osciloscópio CPU/rede
│       ├── telemetry_bar.py      # rodapé persistente CPU/RAM/rede + pulso
│       ├── weather_radar.py      # varredura circular no card do clima
│       ├── holo_globe.py         # globo 2.5D com WebEngine adiado (1200 ms)
│       ├── holo_overlay.py       # único overlay modal + abas + popups
│       ├── mini_windows.py       # Dock, mini janelas Chromium e lifecycle
│       ├── six\                  # os 6 widgets do MODO COMANDO
│       ├── pages.py              # COMANDO / DEV / STEALTH
│       └── hud_window.py         # janela frameless + orquestração
├── state\
│   ├── voice_profile\            # severino_ref.wav + transcrição oficial
│   ├── voice_cache\              # frases já sintetizadas (hash do texto)
│   └── webprofile\               # cookies/perfil isolado do Chromium
├── assets\fonts\README.md
├── tools\
│   ├── prepare_voice.py          # WAV mono 24 kHz, -3 dBFS, 9,5 s
│   ├── fetch_fonts.py            # download das fontes do Google Fonts
│   └── configure_secrets.ps1     # credenciais da Fase 3 no escopo do usuario
```

## Instalação (Windows, passo a passo)

Abra um **Prompt de Comando** ou **PowerShell** na pasta do projeto:

```cmd
cd /d C:\empresa\03-SERVICOS\severino-suite\hud
py -3 -m pip install -r requirements.txt
py -3 tools\fetch_fonts.py
py -3 tools\prepare_voice.py "C:\caminho\severino.wav"
py -3 main.py
```

No PowerShell, o primeiro comando é:

```powershell
Set-Location 'C:\empresa\03-SERVICOS\severino-suite\hud'
py -3 -m pip install -r requirements.txt
py -3 tools\fetch_fonts.py
py -3 tools\prepare_voice.py "C:\caminho\severino.wav"
py -3 main.py
```

Requisitos: **Python 3.9+** (validado em 3.9.13). `PySide6==6.10.3`,
`PySide6-WebEngine==6.10.3`, `feedparser`, `psutil`, `requests`, `tzdata`,
`SpeechRecognition`, `PyAudio`, `comtypes`, `pypiwin32`, `fastapi`, `uvicorn`,
`qrcode[pil]`, `cryptography`, `librosa` e `soundfile` — todos gratuitos.
Não usei `yfinance`: as cotações vêm do endpoint JSON público do Yahoo
(intraday `5m`/`1d`, com fallback diário), sem conflito com
`gradio`/`websockets`. `main.py` define `QTWEBENGINE_CHROMIUM_FLAGS` para GPU
antes do `QApplication`.

**Uma única voz:** XTTS v2 clonada no `../voice` (severino-voice), sempre por
`POST http://127.0.0.1:8001/speak`. Não há F5-TTS, edge-tts, pyttsx3 nem voz do
navegador — PC, celular, wake word, cena e briefing usam o mesmo WAV. Se o
serviço estiver fora, a fala permanece em silêncio e o texto continua no painel.
O perfil fica em `state/voice_profile` e o cache em `state/voice_cache` — nada
é gravado no ERP ou em outra instalação.

Para rodar em segundo plano sem abrir o console:

```powershell
Start-Process -FilePath py -ArgumentList '-3','main.py' `
  -WorkingDirectory 'C:\empresa\03-SERVICOS\severino-suite\hud' -WindowStyle Hidden
```

## O que testar

1. **Janela sem bordas**: arraste pela barra superior; redimensione pelas
   bordas/cantos; use `─`, `□`, `×` no topo. Duplo clique na barra maximiza.
2. **Atalho global**: `Alt+Space` mostra/recolhe. Se o Windows tiver reservado
   esse atalho, o código registra `Ctrl+Alt+Space` e avisa no system log.
3. **Workspaces**: abas `MODO COMANDO`, `MODO DEV`, `MODO STEALTH`.
4. **Seis widgets no MODO COMANDO**: `01 · MAPA + HOLO GLOBE`, `02 · CLIMA +
   URGENTE`, `03 · BRIEFING + TAREFAS`, `04 · BOLSA INTRADAY + LEIS`,
   `05 · THE NEWS`, `06 · MONITOR + MÍDIA + STREAMINGS`. Sem duplicata na mesma
   aba; a distribuição é pseudoaleatória, determinística e não sobrepõe cards.
   Clique em `⟳ REEMBARALHAR` para outro desenho; o `seed` fica em `state.json`.
   Mapa e globo não são um 7º card: `EXPANDIR`/`🌐` leva ao `HoloOverlay`.
5. **Relógio**: hora com segundos, data por extenso e status B3/NYSE
   (fuso correto + feriados 2026).
6. **Clima**: temperatura, sensação, umidade, vento, chuva 6 h e previsão 5
   dias. Em falha, usa `weather_cache.json` e marca `(CACHE)`.
7. **Bolsa intraday**: IBOV (`^BVSP`), USD/BRL, BTC e S&P500 via Yahoo Finance
   (`5m`/`1d`), com variação percentual, sparkline e cache em `market_cache.json`.
   Manchetes `URGENTE` (≤60 min) entram pelo `breaking_news.py`.
8. **Leis**: manchetes do Senado, G1 Política e InfoMoney via RSS público,
   com cache em `feeds_cache.json`.
9. **The News**: por padrão usa a RSS real do G1 Mundo (`news.mode: "rss"`),
   com 12 manchetes e nós geográficos inferidos para o mapa. Se a rede falhar,
   usa `news_cache.json`; para voltar aos 12 nós demo, troque para `"demo"`.
10. **OpenCode**: em `MODO DEV`, PIDs, sessão, CPU/RAM somadas, contexto
    **estimado** e último arquivo.
11. **Top 5 processos**: ordenável por RAM/CPU, com botão `X` e confirmação.
12. **Medidores**: anéis de CPU, RAM e rede nos modos COMANDO e DEV.
13. **Startup**: HKCU Run, HKLM Run (leitura) e `shell:startup`, com
    ativar/desativar e confirmação.
14. **System Log**: linha contínua no rodapé e botão `LOG ▾` com histórico.
15. **Tela cheia**: botão `⛶` ou `F11`; `Esc` volta à janela. Por padrão a HUD
    já abre em tela cheia (`window.start_fullscreen`).
16. **Autostart**: marque `Iniciar S.E.V.E.R.I.N.O. com o Windows` em `MODO DEV`;
    o registro `HKCU\Run` usa `pythonw.exe`, sem `.exe` novo.
17. **Visual Sci-Fi**: relógio central com anéis girando em sentidos opostos,
    glow neon nos títulos/temperatura/anéis, grade discreta e scanline animada.
18. **Telemetria e pulso**: rodapé visível nos 3 modos (compacto no Stealth) com
    anéis de CPU/RAM/rede e gráfico ao vivo; o radar de chuva fica no card CLIMA.
19. **Decodificação**: ao trocar de aba, os títulos dos cards convergem em ~315 ms.
20. **Leitura da tela**: `describe_screen()` / `dump_screen()` exportam o texto
    de todos os workspaces, cards, núcleo, telemetria, overlay, voz, globo,
    isolamento e log. Use `Ctrl+Shift+D` ou diga “descreva a tela”.
21. **Clique nos cards**: qualquer card abre o `HoloOverlay` com abas temáticas.
    `CLIMA` → Windy/Nullschool/Blitzortung; `BOLSA / LEIS` → TradingView e
    leitor de matérias; `MONITOR LOCAL` → processos, portas e grafo;
    `MENSAGENS` → ProtonMail/Gmail/WhatsApp Web. `Esc` ou `[ESC / FECHAR]` sai.
22. **Mapa + globo unificados**: clicar num nó do mapa move o globo com
    `fly_to()`, atualiza o dossiê geográfico e (com `globe.auto_expand`) abre a
    aba `GLOBO + MAPA TÁTICO`. O botão `EXPANDIR` do card é o caminho confiável;
    o duplo clique continua como atalho complementar. `globe.focus_on_news`
    aponta o globo para a principal manchete. O WebEngine só é criado 1200 ms
    após o boot e pausa em DEV/STEALTH ou em abas sem globe.
23. **Dock de mini janelas**: a faixa limpa na base abre GitHub, WhatsApp,
    ProtonMail, Gmail, Spotify, Gemini, ChatGPT, TradingView, Terminal e Git.
    Só uma instância por app (clicar de novo foca), com `RECARREGAR · FOCO ·
    MINIMIZAR · FECHAR`, arraste, canto de redimensionamento e indicador `▫` no
    Dock quando minimizada. Chromium usa perfil isolado em `state/webprofile`;
    `createWindow()` abre popups como novas mini janelas e as páginas viram
    `Frozen` (oculta), `Discarded` (Stealth) ou `Active` (restaurada).
24. **Comando de voz**: `🎙 VOZ` ou `Ctrl+Shift+V`; sem microfone use o campo de
    texto na barra. Frases flexíveis: “abre o github”, “bota o github na tela”,
    “mostra o git”, “pausa o som”, “tira a música”, “anota aí pra eu fazer X”,
    “modo stealth”, “atualiza tudo”, “abrir radar de chuva”. O que não é comando
    do HUD vai para o assistente original (`qwen2.5:3b`) — nunca dá erro de
    comando não reconhecido. A narração usa somente a voz clonada XTTS v2,
    limpa markdown/URLs/símbolos uma única vez, preserva acentos e expande
    números/siglas para leitura correta, fala frase por frase e reaproveita o
    cache em disco. `voice.enabled: false` desliga botão, campo, microfone e
    narração.
25. **Boot instantâneo**: `weather_cache.json`, `market_cache.json`,
    `feeds_cache.json` e `news_cache.json` são exibidos antes da primeira rede.
    O cache de notícias também reconstrói os nós do mapa e o alvo do globo.
26. **Popups**: atualizações de `VOZ`, `GLOBO`, `MAPA`, `ALERT`, `BOLSA`, `NEWS`,
    `LEIS` e `CONFIG` aparecem como toast discreto no canto superior direito.
27. **Isolamento local**: trava própria `.severino-hud-local.lock`, nome de
    autostart `SeverinoHUD-Local`, perfis/cookies/caches dentro da raiz, e
    proteção contra alteração de qualquer outra instalação do S.E.V.E.R.I.N.O.
28. **Mobile Companion**: clique em `📱` na barra superior, leia o IP e aponte o
    Chrome do Android para `https://IP:8765/` (ou leia o QR Code com token). Use
    `Adicionar à tela inicial` para instalar a PWA. As abas inferiores trazem
    Status/Clima, Trânsito/Tarefas, Mídia/Spotify, Globo e PC/OpenCode; o botão
    central `🎙 COMANDO` usa o reconhecimento de voz nativo do navegador.

## Mobile Companion (Android / PWA)

O servidor `app/services/mobile_server.py` roda FastAPI + uvicorn em uma thread
própria, na porta `8765` por padrão, e publica somente os dados já coletados
pela HUD: clima de Petrópolis, IBOV/USD/BTC/S&P500 intraday, manchetes RSS e
`URGENTE`, trânsito BR-040, tarefas, mídia SMTC, streamings, status do OpenCode,
CPU/RAM/rede e o alvo atual do globo. Os endpoints são:

| Rota | Uso |
| --- | --- |
| `GET /` | PWA mobile-first (`app/web/mobile_hud.html`) |
| `GET /api/status` | snapshot completo (mesmo payload do WebSocket) |
| `GET /api/clima`, `/api/mercado`, `/api/noticias`, `/api/opencode`, `/api/telemetria`, `/api/globo` | fatias do snapshot |
| `GET /api/transito`, `/api/tarefas`, `/api/midia` | trânsito, To-Do e player |
| `POST /api/tarefas` | `{"action":"add","text":"..."}` ou `{"action":"toggle","text":"..."}` |
| `POST /api/midia` | `{"action":"play|pause|next|previous"}` |
| `POST /api/comando` | comando de voz/texto: `{"text": "Severino, abrir radar de chuva"}` |
| `WS /ws` | snapshot + `command`, `task_add`, `task_toggle`, `media` |
| `GET /manifest.json`, `/sw.js`, `/mobile-assets/*` | PWA, service worker, ícones |
| `GET /globo` | globo local reescrito para servir os assets de `app/web/assets` |

O comando remoto é entregue à thread da interface por `MobileBridge` e executado
pelo mesmo `CommandWorker` da voz local — sem `QWebChannel`, sem TTS duplicado no
PC e sem expor microfone/segredos. `voice.enabled: false` não bloqueia o celular,
pois o STT acontece no navegador Android; `mobile.allow_commands: false` bloqueia
somente os comandos remotos.

O wake word do `../voice` (severino-voice) usa essa mesma rota (`POST /api/comando` com
`speak:false`) para ativar a estação: a frase “ativar estação” (ou “modo comando”,
“tela inicial”) volta ao MODO COMANDO, fecha o overlay e devolve o globo a
Petrópolis-RJ com rotação padrão. O aviso entra no `SystemLogBar` como `VIEW`, sem
toast. A validação offscreen está em `tools/validate_station.py`.

**HTTPS local (padrão):** Chrome Android exige contexto seguro para
`SpeechRecognition` e para `Adicionar à tela inicial`. O módulo
`app/services/mobile_tls.py` gera, na primeira execução, uma CA e um certificado
com SAN para o IP da LAN em `state/mobile_tls/`. No menu `📱`, use
`COPIAR CA PARA O ANDROID`, envie o `.pem` para o celular e instale em
`Configurações › Segurança › Instalar a partir do armazenamento`. Depois abra a
URL `https://...` do QR Code. O PWA também oferece o botão `CA` para baixar o
mesmo arquivo. Se `cryptography` faltar, o servidor cai para HTTP e o campo de
texto continua funcionando.

Sem token, o servidor aceita conexões da própria rede local. Para exigir token,
defina `SEVERINO_MOBILE_TOKEN` no ambiente do usuário (nunca no `config.json`):
o QR Code já sai com `?token=...`, e as requisições usam o header
`X-Severino-Token`. O IP exibido na HUD permanece sem token.

## Configuração

Edite `config.json`: valores ausentes caem para os padrões de `app/config.py`.

| Chave | O que controla |
| --- | --- |
| `layout.seed` / `gap` / `jitter` | desenho inicial da mesa tática |
| `weather.latitude` / `longitude` | local do Open-Meteo (padrão: `-22.505`, `-43.17861`) |
| `weather.update_minutes` | intervalo do clima |
| `market.symbols` | símbolos do Yahoo Finance exibidos |
| `market.update_minutes` | intervalo das cotações |
| `feeds.sources` | RSS de leis/política |
| `feeds.max_per_source` | manchetes por fonte |
| `news.mode` / `news.rss_url` | `rss` (padrão: G1 Mundo) ou `demo` local |
| `gmail.enabled` / `gmail.limit` | IMAP do Gmail e quantidade de manchetes |
| `agenda.enabled` / `agenda.days_ahead` | `.ics` privado e horizonte de eventos |
| `miniapps.*_url` | URLs dos mini-apps abertos no navegador local |
| `opencode.storage_dir` | onde ler logs/arquivos de sessão do OpenCode |
| `monitor.refresh_seconds` | intervalo de processos, CPU/RAM/rede e OpenCode |
| `startup.scan_hklm` | incluir chave da máquina (leitura; padrão: `false`) |
| `startup.confirm_before_toggle` | exigir confirmação ao alterar o autostart local |
| `hotkey.primary` / `fallback` / `voice` / `snapshot` | chords globais reais (ex.: `Ctrl+Shift+D`) |
| `window.always_on_top` | manter a HUD acima de outras janelas |
| `window.ui_scale` | escala das fontes da interface |
| `window.start_fullscreen` | abrir em tela cheia sem bordas (padrão: `true`) |
| `weather.rain_alert_mm` | limiar de chuva atual para alerta |
| `layout.focus_seconds` | intervalo do destaque verde que percorre os cards |
| `layout.auto_shuffle_minutes` | reembaralho automático (`0` desligado) |
| `globe.enabled` / `globe.weight` | liga o globo no card 01 e reforça o peso do card unificado |
| `globe.focus_on_news` / `auto_expand` | foco no topo da RSS e abertura automática ao clicar no mapa |
| `globe.init_delay_ms` | atraso do WebEngine (`1200` por padrão) |
| `overlay.enabled` | liga/desliga overlay e toasts |
| `overlay.open_ratio` / `animation_ms` | tamanho (~82%) e suavidade da abertura |
| `overlay.popup_keys` / `popup_ms` | quais eventos viram toast e por quanto tempo |
| `sci_fi.enabled` / `globe_arcs` | liga a camada sci-fi e os arcos do globo |
| `sci_fi.overlay_easing` | curva da abertura do painel (`OutCubic`, `InOutCubic`, `OutBack`, `OutQuad`, `Linear`) |
| `sci_fi.ticker_enabled` / `ticker_seconds` | ticker de status no rodapé e intervalo |
| `sci_fi.sound_cues` | tabela de bips (Hz/ms) — só referência, não toca áudio sozinha |
| `voice.enabled` / `voice.language` | liga toda a voz e define idioma do STT (`pt-BR`) |
| `voice.tts_url` / `tts_timeout` | endereço do ÚNICO serviço de voz (`:8001/speak`) e seu timeout |
| `voice.continuous` / `device_index` | escuta contínua e índice do microfone |
| `geo.enabled` / `geo.allow_network` / `cache_file` | geocodificação local, Nominatim e cache isolado |
| `mobile.enabled` | liga o servidor da PWA e o botão `📱` |
| `mobile.host` / `mobile.port` | bind e porta do servidor local (`0.0.0.0:8765`) |
| `mobile.https` | gera CA/certificado local e serve `https://` (`true` por padrão) |
| `mobile.allow_commands` | permite voz/texto remoto do celular |

Nenhum token, senha ou credencial fica nesse arquivo. Gmail e Agenda leem
segredos só das variáveis de ambiente do usuário (`SEVERINO_GMAIL_USER`,
`SEVERINO_GMAIL_APP_PASSWORD`, `SEVERINO_ICS_URL` ou `SEVERINO_ICS_PATH`).
Configure sem digitar nada no `config.json`:

```powershell
powershell -ExecutionPolicy Bypass -File tools\configure_secrets.ps1
```

Sem essas variáveis, os cards mostram a instrução de configuração em vez de
um placeholder, e a HUD continua funcionando normalmente.

## Arquitetura e robustez

- Cada fonte roda em `Poller(QThread)` com `QMutex`/`QWaitCondition`; sinais
  chegam na thread principal — a janela nunca bloqueia.
- Geocodificação (Nominatim), SpeechRecognition e interpretação também
  rodam em `QThread` (`app/services/`); nenhuma chamada de rede dessas services
  acontece na thread da interface.
- Todo módulo tem `try/except`: falha vira entrada no log/toast, não fecha a HUD.
- O mapa tático continua em `QSvgRenderer` (QtSvg), sem WebEngine; o WebEngine
  fica só no globo e nas abas do `HoloOverlay`.
- A mesa tática usa colunas proporcionais ao peso + jitter com `random.Random`
  semeado: 203 seeds testados, zero sobreposições. O `resizeEvent` tem debounce
  de 40 ms e glow não fica mais em labels atualizados a cada segundo.
- `QGraphicsDropShadowEffect` foi removido de `title_label`, temperatura, radar,
  gauges de atualização contínua e `OPENCODE`; permanece nos containers.
- `HoloOverlay` cria os `QWebEngineView` ao abrir, carrega a aba ativa sob
  demanda, destrói com `deleteLater()` ao fechar e mantém cookies persistentes
  em `state/webprofile` (perfil nomeado `severino-hud-local`, nunca o padrão).
- Configuração, caches, snapshot, áudio TTS e autostart ficam na raiz local;
  `StartupManager` só altera a entrada `SeverinoHUD-Local` e preserva qualquer
  outra instalação/versão empresarial.
- O `MobileServer` publica snapshots por `asyncio.run_coroutine_threadsafe`; os
  comandos do celular entram por `Signal` e voltam por `Event`, nunca chamando
  widgets de fora da thread da interface. `resolve_local()` também bloqueia
  caminhos relativos que apontem para a área empresarial.
- Encerramento de processo roda em `QRunnable` no `QThreadPool` global.
- Fechar a janela para os pollers, voz, globo, overlay, servidor mobile e workers
  remotos, e libera o hotkey global.

## Relação com a HUD WinForms anterior

Este projeto é **independente** e convive com `C:\empresa\03-SERVICOS\severino-suite\desktop`.
O painel WinForms continua abrindo com `SeverinoTray.ps1`; esta HUD PySide6 não
altera fontes, registros, autostart, tabelas, rotas ou segredos da versão
empresarial. O nome de inicialização (`SeverinoHUD-Local`), a trava de instância,
o perfil WebEngine e todos os caches são próprios; entradas de inicialização de
outras cópias do S.E.V.E.R.I.N.O. são preservadas. As coordenadas do mapa são
dados geográficos públicos reaproveitados do `SeverinoCommand.cs`, sem acoplar
código ou estado da versão anterior.

## Camada voice-first (dez/2026) — tudo por voz, opt-in

Nada foi instalado nem testado — instale e teste no PC (ver resumo em
`~/workspace/severino-melhorias-2026-12-07.md`, fora do repo). As flags
vivem em `hud/config.json` → `voice.*` (padrões em `app/config.py`).

**Toda ação da HUD tem comando de voz.** Exemplos que agora existem em
`app/services/voice_assistant.py` (`classify_intent`):

| Fale | Acontece |
|---|---|
| “expande o clima”, “abre o painel da bolsa”, “mostra as notícias” | HoloOverlay abre em ~82% no painel certo |
| “mostra no globo a notícia”, “foca no globo no clima” | Globo voa (`fly_to`) até o lugar da notícia/clima |
| “fecha o painel”, “voltar” | Overlay fecha, volta à mesa tática |
| “mostra o clima”, “mostra a notícia”, “mostra a bolsa” | Lê clima/notícia/mercado e fala |
| “bom dia” / “briefing” | Resumo falado + globo no assunto da manchete |
| “anota aí pra eu fazer X”, “conclui a tarefa X” | Tarefas |
| “aumenta o volume”, “pausa a música” | Mídia |
| “modo dev”, “modo stealth”, “atualiza tudo” | Modos / refresh |

**Motores (mesmos do severino-voice, flags em `voice.*`):** STT
`vosk` (padrão) ou `faster-whisper` (`stt_model: small`, ~2 GB VRAM —
em CUDA 11.8 fixe `ctranslate2==3.24.0`); wake `vosk` ou `openwakeword`
(exige modelo `.onnx` treinado); VAD `rms` ou `silero`; TTS sempre via
`:8001/speak` — XTTS clonado por padrão, Kokoro-82M como fallback no
servidor (`tts_fallback: kokoro`, voz `pf_dora`, Apache-2.0). O header
`X-Severino-Tts-Engine` diz qual motor falou.

## Camada sci-fi top (dez/2026) — visual Jarvis, sem dependência nova

Nada foi instalado nem testado — instale e teste no PC, um efeito por vez.
Tudo é reversível por flags em `hud/config.json` → `sci_fi.*` (padrões em
`app/config.py`); `sci_fi.enabled: false` volta ao visual anterior.

| Efeito | Onde | Como funciona |
|---|---|---|
| Arcos animados no globo | `app/web/holo_globe.html` + `holo_globe.py` | Camada `arcs` do Globe.gl (já empacotado): arco ciano→laranja de Petrópolis até o alvo, com dash animado (4 s). Todo `fly_to` desenha o arco; `show_targets()` desenha até 6 alvos sem mover a câmera. Se a versão do Globe.gl não tiver a camada, só os arcos somem — o globo não quebra. |
| Múltiplos alvos | `severinoTargets()` no JS | Pinos + anéis para vários lugares de uma vez (ex.: notícias do dia). |
| Anel de escuta | `severinoListen()` no JS + `hud_window.py` | Anel laranja pulsante no globo + “● ESCUTANDO…” enquanto o microfone escuta; desliga sozinho ao fim do comando. |
| Boot do globo | `holo_globe.html` | Linha de status gira “NÚCLEO ONLINE → GLOBE.GL LOCAL → AGUARDANDO COMANDO”. |
| Abertura do painel estilo Jarvis | `holo_overlay.py` | Animação começa em 88% do tamanho e desacelera até o fim (`QEasingCurve.OutCubic`, Qt — sem lib nova), com brilho de foco no título. Curva configurável em `sci_fi.overlay_easing`. |
| Paleta laranja Jarvis | `theme.py` | `ORANGE = #FF6A00` como segundo acento (foco/alerta); o ciano continua sendo a cor principal. `jarvis_extra_stylesheet()` é o QSS extra, usado só pelo overlay. |
| Ticker de status | `telemetry_bar.py` | Mensagens curtas girando no rodapé a cada `sci_fi.ticker_seconds` (4 s): sistemas online, voz pronta, globo, cache local. `set_status()` trava uma mensagem (ex.: “ESCUTANDO…”). |
| Bips futuristas | `config.json` → `sci_fi.sound_cues` | Só tabela de frequências/durações (Hz/ms) — referência para o gerador de bip; nenhum áudio novo é tocado por essas chaves sozinhas. O bip atual do wake (880 Hz / 110 ms) continua onde está. |

**Novos comandos de voz:** “mostra as rotas”, “mostra os arcos”, “liga as
rotas” — desenha as rotas das notícias no globo. O resto continua igual:
“mostra no globo a notícia” voa até o lugar; “expande o clima” abre o painel.

## Fase 3 ativa e próximos passos

Já estão nos cards centrais: **Gmail IMAP** (não lidos + remetente/assunto),
**Agenda `.ics` privada** (eventos do período) e **mini-apps** (Terminal, Git,
GitHub, WhatsApp, ProtonMail, Spotify e IA em um clique, no navegador/console local).

**Entregue nesta revisão:** HoloOverlay (clique/voz), mapa + globo 2.5D
bidirecionais, TTS/STT com reprodução de áudio, geocodificação configurável,
popups, GPU flags, boot por cache, pausa de WebGL por aba, otimizações de
glow/resize e isolamento completo da instalação local. Flags antes decorativas
(`focus_on_news`, `auto_expand`, `overlay.enabled`, `geo.*`, `ui_scale`,
`rain_alert_mm`, `confirm_before_toggle`, hotkeys, `news.cache_file`, URLs dos
mini-apps) agora são lidas em runtime. ProtonMail, Gmail e WhatsApp abrem
embutidos no overlay — os segredos do Gmail continuam somente via variáveis de
ambiente. Notificações nativas do Windows e widget bíblico seguem como acréscimos
futuros; nada substitui a HUD atual.
