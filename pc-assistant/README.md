# S.E.V.E.R.I.N.O. — modo operador (PC)

Assistente geral **exclusivo do PC**, separado do suporte público do site.

- Site `/` → FAQ, produtos e planos. **Nenhuma ferramenta de PC.**
- PC `http://127.0.0.1:8003/` → memória, apps, arquivos, tela, comandos e integrações.

## Por que é um serviço separado

O canal público roda no cascade (`:8080`). Este roda em `:8003`, loopback, sem
CORS. O site não consegue ler a página nem chamar a API: todas as rotas `/api/*`
exigem o cabeçalho `X-Severino-Token`, gerado na memória a cada inicialização e
embutido somente na página servida por aqui.

## Subir

```powershell
cd C:\empresa\03-SERVICOS\severino-suite\pc-assistant
py -3 -m uvicorn app.main:app --host 127.0.0.1 --port 8003
```

Atalhos globais (a primeira combinação livre de cada lista é registrada):

```powershell
py -3 hotkey.py
```

| Ação | Padrão | Alternativas | Configuração |
| --- | --- | --- | --- |
| Abrir/focar a estação PC | `Ctrl+Shift+Alt+S` | `Ctrl+Alt+P`, `Win+Alt+S`, `Ctrl+Alt+S` | `SEVERINO_PC_HOTKEY` |
| Ditado offline | `Ctrl+Alt+D` | `Ctrl+Alt+P`, `Win+Alt+S`, `Ctrl+Shift+Alt+D` | `SEVERINO_DICTATE_HOTKEY` |
| Briefing matinal falado | `Ctrl+Alt+E` | `Ctrl+Shift+Alt+E`, `Ctrl+Alt+B`, `Win+Alt+B` | `SEVERINO_BRIEFING_HOTKEY` |

`Ctrl+Alt+S` era usado antes, mas está reservado por outro app nesta máquina — por isso virou última opção. O ditado grava até silêncio, transcreve com o Vosk local e cola o texto na janela ativa (`Ctrl+V`); use `py -3 -m wake_word.dictate --no-paste` em `../voice/` para apenas deixar na área de transferência. O log fica em `cascade/logs/dictate.log`.

## Ferramentas

| Camada | Ferramentas | Liberação |
| --- | --- | --- |
| Observação | `status_pc`, `listar_processos`, `janelas_abertas`, `ler_clipboard`, `listar_arquivos`, `ler_arquivo`, `memoria`, `capacidades_pc` | sempre |
| Ação | `abrir`, `definir_volume`, `integracao` | cartão “Pode fazer, chefia?” |
| Avançado | `automatizar_tela`, `executar_comando` | frase “Modo operador, chefia” + confirmação |

`/api/capabilities` também devolve `mcp`: um manifesto no estilo MCP (nome, descrição, `inputSchema` e anotações de leitura/escrita/confirmação) montado a partir dessas mesmas ferramentas. Não há servidor MCP novo, nem rota ou tabela nova.

`POST /api/chat` aceita `didatico` (ou reconhece "me explica", "passo a passo", "como funciona") e responde em camadas: contexto, analogia, até 4 passos e conclusão. Ações que mudam algo continuam exigindo confirmação.

`GET /api/briefing` devolve o briefing matinal sem chamar modelo nenhum: tarefas, lembretes, confirmações pendentes, integrações conectadas e CPU/memória do PC, lidos da memória local e dos adaptadores `status_pc`/`capacidades_pc`. Exige o mesmo `X-Severino-Token`; nada é gravado ou enviado para fora da máquina. O atalho `Ctrl+Alt+E` e a frase "bom dia"/"briefing" na wake word consomem esse endpoint e falam com a voz local.

Executar comando usa allowlist inicial (`dir`, `Get-ChildItem`, `Get-Process`,
`ipconfig`, `ping`, `hostname`, `whoami`…). Fora dela, o comando é recusado.

## Dados

SQLite e auditoria ficam em `%LOCALAPPDATA%\Severino\`:

- `severino.db` — fatos, notas, tarefas, lembretes e ações pendentes;
- `audit.log` — toda ferramenta chamada, com decisão e argumentos sem segredos.

Nada é gravado em `C:\empresa`. Gravações em `01-APLICATIVOS`, `base44`,
`99-QUARENTENA`, `node_modules` e `.git` são bloqueadas pelo guard.

## Integrações

Gmail, Agenda e WhatsApp são consultados apenas quanto à presença de
configuração no ambiente local; esta versão não envia mensagens nem cria
eventos. O painel informa “não está conectada” quando as variáveis do
`.env.example` não estão definidas. Nenhum token é lido para a resposta.

> XTTS v2 é CPML (não comercial). Uso comercial da Thrive exige modelo/licença adequada.
