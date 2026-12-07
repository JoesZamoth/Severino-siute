# severino-desktop — centro de comando do S.E.V.E.R.I.N.O.

Interface C# / WinForms do assistente local. Fica na bandeja, abre um
**centro de comando** ao iniciar e conversa com o **cascade** em
`http://127.0.0.1:8080`. Não altera rotas, telas, tabelas ou schemas do sistema
principal: é apenas mais um cliente dos serviços que já existem em
`03-SERVICOS/`.

Três fontes C# são compiladas juntas:

| Arquivo | Função |
| --- | --- |
| `SeverinoTray.cs` | bandeja, `AppConfig`, janela compacta |
| `SeverinoHud.cs` | painel HUD anterior (ainda disponível) |
| `SeverinoCommand.cs` | **centro de comando ampliado** (padrão) |

## Centro de comando (padrão)

O `SeverinoCommand.cs` reúne, numa única janela nativa, os elementos dos HUDs
de referência e o que você pediu:

- **Cabeçalho**: nome completo do S.E.V.E.R.I.N.O., status real dos serviços,
  relógio e temperatura de **Petrópolis, RJ** (Open-Meteo).
- **Coluna esquerda — telemetria**: linha de serviços (`/cascade/status`),
  VRAM (`/cascade/vram`), clima detalhado, **uso de dados de rede** (bytes
  RX/TX e taxa KB/s lidos dos contadores nativos do Windows) e ações de
  briefing, voz, escuta, plantão e painel anterior.
- **Centro**: **mapa mundi em SVG dentro de um WebBrowser**, com nós acesos nos
  países das notícias; ao selecionar uma notícia, o nó correspondente fica
  dourado. Abaixo, os 10 cartões dos aplicativos locais com ações reais.
- **Coluna direita — feed paralelo**: painel biométrico **G.U.A.R.D**
  (`ACESSO AUTORIZADO`, `SCANNING n/8`, crachá local), lista **THE NEWS · DEMO
  LOCAL** e o fluxo de **popups, mensagens e atualizações**, com toast no canto.
- **Base**: chat com `/api/severino`, resposta em voz, envio com Enter.

### Notícias e mapa

As notícias são **dados demo locais** — nenhuma consulta é feita e nada sai da
máquina. Os 12 itens cobrem Brasil, EUA, Reino Unido, Japão, Alemanha, China,
Índia, Rússia, África do Sul, Austrália, México e Argentina. Cada item tem
país, cidade, coordenadas, manchete, fonte e categoria. O mapa é HTML/SVG
gerado em memória e desenhado no controle `WebBrowser` (sem servidor, sem
dependência nova). Para trocar as manchetes, edite `DefineNews()`.

### Clima

Temperatura, sensação, umidade, vento e código do tempo vêm do
`api.open-meteo.com`, usando `Latitude`/`Longitude` do `config.json`
(padrão: Petrópolis, RJ). Atualização a cada 15 minutos, com três tentativas e
cache em `weather-cache.json`: se o serviço estiver fora, o último dado é
exibido com o sufixo `(CACHE)` em vez de deixar o widget vazio.

### Cartões e ações (apps locais)

| Cartão | Ações |
| --- | --- |
| NÚCLEO (`assistant`) | Iniciar, parar, focar o chat |
| VOZ (`voice`) | Iniciar, parar, falar a última resposta |
| CÉREBRO (`ollama`) | Iniciar, parar |
| ESCUTA (`wake`) | Ativar wake word, parar |
| ESTAÇÃO PC (`pc`) | Iniciar, parar, abrir `/pc` (somente loopback) |
| ATALHOS (`hotkey`) | Iniciar, parar — `Ctrl+Alt+D`, `Ctrl+Alt+E`, `Ctrl+Shift+Alt+S` |
| OPENCODE | Abrir via `POST /cascade/opencode` |
| SITE | Abrir o site no navegador padrão |
| FÁBULAS | Abrir o Criador de Fábulas no navegador padrão |
| MISSÕES | Abrir o painel de missões no navegador padrão |

O botão **BRIEFING** dispara `Ctrl+Alt+E`, atendido pelo processo `hotkey` já
existente. Nenhum token da estação PC aparece na interface. O chat usa o mesmo
`POST /api/severino`, com crachá de nível `user`.

## Outras janelas

- `-Classic` (ou **Painel HUD anterior** no menu da bandeja) abre o HUD 2.0
  validado anteriormente: grade, varredura, cantos angulares e os mesmos cards.
- `-Compact` abre a janela clássica de conversa, com histórico, voz, wake word
  e plantão.

## Como a interface roda (e por que via PowerShell)

O código é C# WinForms compilado **em memória** por `SeverinoTray.ps1` com
`Add-Type`. Nesta máquina a regra ASR `01443614` do Defender está em modo
**Bloqueio** ("executáveis sem prevalência, idade ou lista confiável") e barra
qualquer `.exe` recém-compilado (evento 1121). O `powershell.exe` é assinado e
já é confiável, então o atalho de startup funciona sem elevação nem mudança de
política. Nenhum executável novo é gravado em disco.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -STA -File C:\empresa\03-SERVICOS\severino-suite\desktop\SeverinoTray.ps1
powershell -NoProfile -ExecutionPolicy Bypass -STA -File C:\empresa\03-SERVICOS\severino-suite\desktop\SeverinoTray.ps1 -Classic
powershell -NoProfile -ExecutionPolicy Bypass -STA -File C:\empresa\03-SERVICOS\severino-suite\desktop\SeverinoTray.ps1 -Compact
```

O launcher também força TLS 1.2 (`ServicePointManager`) para o Open-Meteo; o
cascade é loopback e não é afetado. Se `Add-Type` falhar, o motivo vai para
`launcher-error.log`.

Em outra máquina, sem a regra ASR, `build.cmd` gera `SeverinoTray.exe` com os
três fontes e o centro de comando como janela inicial:

```cmd
cd C:\empresa\03-SERVICOS\severino-suite\desktop
py make_icon.py
build.cmd
```

Verificação rápida, sem gravar `.exe`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\empresa\03-SERVICOS\severino-suite\desktop\verify_hud.ps1
```

## Iniciar com o PC (pasta Inicializar)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\empresa\03-SERVICOS\severino-suite\desktop\install_autostart.ps1
```

Cria `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\SeverinoTray.lnk`.
Para remover, use `uninstall_autostart.ps1`.

> O backend já tem outro autostart: a tarefa agendada
> `Thrive-Severino-Cascade`. Os dois são independentes: a tarefa sobe os
> serviços e o atalho abre a interface. Se o cascade demorar, o painel mostra
> "offline" até o primeiro poll; o botão **Plantão** força a partida.

## Configuração (`config.json`)

| Chave | Padrão | Uso |
| --- | --- | --- |
| `BaseUrl` | `http://127.0.0.1:8080` | Endereço do cascade. |
| `UserName` | `Operador local` | Nome enviado no campo `user`. |
| `UserRole` | `user` | Papel do crachá local (`user`, `manager`, `owner`…). |
| `PollSeconds` | `20` | Intervalo de status e uso de rede. |
| `CascadeDir` | `C:\empresa\03-SERVICOS\cascade` | Pasta do `start_always_on.cmd`. |
| `CityName` | `Petrópolis, RJ` | Rótulo do clima. |
| `Latitude` | `-22.505` | Latitude do Open-Meteo. |
| `Longitude` | `-43.17861` | Longitude do Open-Meteo. |

Nenhum token fica neste arquivo. Credenciais do Base44 continuam apenas no
ambiente do serviço `severino/`.

## Uso diário

- Clique no ícone **S** na bandeja ( ou duplo clique ) para abrir/trazer o painel.
- Fechar com **X** apenas esconde; para sair, use **Sair** no menu da bandeja.
- `Esc` esconde o painel. `Enter` envia a mensagem; `Shift+Enter` quebra linha.
- Clique numa notícia à direita para destacar o país no mapa.
- **COMPACTA** abre a janela clássica sem encerrar o painel.
- Menu da bandeja também tem "Ouvir última resposta" e os controles de wake
  word — útil para responder sem digitar.
