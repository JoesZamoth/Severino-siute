# Cascade — ponto único de entrada

Reúne site, S.E.V.E.R.I.N.O., voz, wake word, estação PC, Ollama e OpenCode em
**uma única página de entrada**, sem alterar `01-APLICATIVOS/**`, `base44/**` nem
o config global do OpenCode.

O site continua sendo a página principal. No canto inferior esquerdo, o botão
**Painel Thrive** abre um drawer com três abas: **Suporte**, **Voz** e **Sistema**.

Há dois canais distintos:

| Canal | Endereço | Permissão |
| --- | --- | --- |
| Site (público) | `http://127.0.0.1:8080/` (PC) · `http://192.168.0.116:8080/` (LAN) | FAQ, produtos e planos. Sem ferramentas de PC. |
| PC (exclusivo) | `http://127.0.0.1:8003/` | Memória, apps, arquivos, tela, comandos e integrações. |

O cascade **bloqueia** `/api/personal/*`, `/api/pc/*` e `/api/operador/*` no
proxy público. A estação PC roda em outra porta, sem CORS, com token de sessão.

## Subir

```powershell
cd C:\empresa\03-SERVICOS
py -3 -m uvicorn cascade.main:app --host 0.0.0.0 --port 8080
```

Abra <http://127.0.0.1:8080/> no PC ou <http://192.168.0.116:8080/> no celular.
O bind `0.0.0.0` é somente do cascade: `/pc` responde `307` no PC e `403` na LAN,
e a estação em `:8003` continua em `127.0.0.1`.

Dependências: `py -3 -m pip install -r cascade\requirements.txt`.

## Como funciona

| Rota em :8080 | Serviço acordado sob demanda |
| --- | --- |
| `/`, `/assets/*` | site estático (`00-site-oficial/dist`) + assistente (para o widget) |
| `/support`, `/widget/*`, `/api/severino/*` | S.E.V.E.R.I.N.O. (que por sua vez exige Ollama) |
| `/voice/*` | microserviço XTTS (carrega ~1,9 GB na GPU na primeira chamada) |
| `/ollama/*` | Ollama |
| `/console/*` | CSS/JS do drawer único |
| `/pc` | redireciona para a estação exclusiva em `:8003` |
| `/cascade/opencode` | abre o OpenCode local com `OPENCODE_DB` isolado |
| `/cascade/wake/start` | cena de entrada: “Ô Severino” ou duas palmas (Vosk + bip + gravação) → modo PC/briefing |
| `/cascade/vram` | mede folga de VRAM (gate do plantão) |

Serviços que já respondem são **adotados** e nunca encerrados. Serviços iniciados
pelo cascade são desligados após `CASCADE_IDLE_SECONDS` (padrão: 900 s) sem uso.
Variáveis: `CASCADE_IDLE_SECONDS`, `CASCADE_CHECK_SECONDS`, `OPENCODE_DB`,
`CASCADE_LOG_LEVEL`.

## Plantão sempre ativo

```powershell
.\start_always_on.cmd
```

Com `CASCADE_ALWAYS_ON=1`, o cascade acorda no startup `ollama`, `assistant`,
`voice`, `pc`, `wake` e `hotkey` e **nunca** os encerra por ociosidade. O XTTS
fica quente, então “Ô Severino” não paga o startup do modelo. O token do painel
PC é gerado no startup e compartilhado só com os processos `pc`, `wake` e
`hotkey` por variável de ambiente — nada em arquivo, URL ou log. O hotkey usa
esse token apenas no subprocesso local que busca e fala o briefing.

Gate de VRAM: `GET /cascade/vram` reporta uso total. Antes de fixar o plantão,
medimos **3247 / 6144 MiB** (folga de 2897 MiB) com Ollama e XTTS residentes.

Atalhos globais: **Ctrl+Shift+Alt+S** abre/foca `http://127.0.0.1:8003/`,
**Ctrl+Alt+D** faz ditado offline, **Ctrl+Alt+E** dispara a cena de entrada
(saudação via `:8001/speak` + apps de `SEVERINO_SCENE_APPS`) e **Ctrl+Alt+B**
fala o briefing matinal. `Ctrl+Alt+S` ficou como alternativa porque outro app o
reserva nesta máquina.

Inicialização automática no logon do Windows (usuário atual, sem SYSTEM):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\empresa\03-SERVICOS\cascade\install_autostart.ps1
# para desativar:
powershell -NoProfile -ExecutionPolicy Bypass -File C:\empresa\03-SERVICOS\cascade\uninstall_autostart.ps1
```

A tarefa foi registrada no logon do usuário atual (`DESKTOP-2EOSDD7\Thomaz`),
com `RunLevel Limited` — sem SYSTEM e sem administrador. O `ExecutionPolicy
Bypass` é necessário porque a política deste PC bloqueia `.ps1`.

## Status e controle

```powershell
# estado de todos os serviços
curl http://127.0.0.1:8080/cascade/status

# forçar partida (normalmente desnecessário: as rotas já fazem isso)
curl -X POST http://127.0.0.1:8080/cascade/start/voice

# encerrar apenas serviços que o cascade iniciou
curl -X POST http://127.0.0.1:8080/cascade/stop/voice
```

Logs em `cascade/logs/<servico>.log`.

## Widget

`src/config/productsConfig.js` usa `endpoint: ''` e `supportUrl: '/support'`.
Assim o widget carrega `GET /widget/severino-chat.js` e posta em
`/api/severino/support` no mesmo host, sem CORS e sem expor portas internas.
Para voltar ao modo antigo, basta preencher a URL absoluta nesse arquivo.

O `index.html` do site carrega `/console/console.css` e `/console/console.js`
diretamente do cascade, sem passar pelo build do React. A aba **Voz** usa
`/voice/speak` em fp32 (o XTTS 0.22 é instável em fp16 nesta GPU).

> O OpenCode é uma TUI: `/cascade/opencode` dispara o processo com o banco
> isolado, mas a interface interativa precisa de um terminal. As chaves globais
> em `~/.config/opencode/opencode.jsonc` não são lidas nem alteradas.
