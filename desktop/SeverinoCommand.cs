// S.E.V.E.R.I.N.O. — painel de comando ampliado (mescla dos HUDs de referência).
//
// Compilado junto com SeverinoTray.cs e SeverinoHud.cs pelo SeverinoTray.ps1
// (Add-Type em memória). Não cria rotas, tabelas, schemas, serviços nem .exe
// novo. Notícias são DADOS DEMO LOCAIS; o mapa é SVG em WebBrowser; clima vem
// do Open-Meteo; uso de dados dos contadores nativos de rede do Windows.

namespace SeverinoDesktop
{
    using System;
    using System.Collections.Generic;
    using System.Diagnostics;
    using System.Drawing;
    using System.Drawing.Drawing2D;
    using System.Globalization;
    using System.IO;
    using System.Media;
    using System.Net.Http;
    using System.Net.NetworkInformation;
    using System.Text;
    using System.Threading.Tasks;
    using System.Web.Script.Serialization;
    using System.Windows.Forms;

    // ---------------------------------------------------------------------
    // Contexto da aplicação (bandeja + janela principal)
    // ---------------------------------------------------------------------

    public sealed class CommandContext : ApplicationContext
    {
        private readonly AppConfig _config;
        private readonly NotifyIcon _tray;
        private readonly CommandForm _main;

        public CommandContext()
        {
            _config = AppConfig.Load();
            _main = new CommandForm(_config, SetTrayText);

            _tray = new NotifyIcon
            {
                Icon = LoadIcon(),
                Visible = true,
                Text = "S.E.V.E.R.I.N.O. — painel de comando"
            };
            _tray.DoubleClick += (sender, args) => ShowMain();

            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("Abrir painel de comando", null, (sender, args) => ShowMain());
            menu.Items.Add("Painel HUD anterior", null, (sender, args) => ShowClassicHud());
            menu.Items.Add("Janela compacta", null, (sender, args) => ShowCompact());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Ouvir última resposta", null, async (sender, args) => await _main.SpeakLastAsync());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Escutar “Ô Severino”", null, async (sender, args) => await _main.SetWakeAsync(true));
            menu.Items.Add("Parar escuta", null, async (sender, args) => await _main.SetWakeAsync(false));
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Sair", null, (sender, args) => ExitApp());
            _tray.ContextMenuStrip = menu;

            ShowMain();
        }

        private void SetTrayText(string status)
        {
            _tray.Text = "S.E.V.E.R.I.N.O. — " + status;
        }

        private void ShowMain()
        {
            _main.Show();
            _main.WindowState = FormWindowState.Normal;
            _main.BringToFront();
            _main.Activate();
        }

        private void ShowClassicHud()
        {
            SeverinoHudForm hud = new SeverinoHudForm(_config, SetTrayText);
            hud.AllowClose = true;
            hud.Show();
            hud.BringToFront();
            hud.Activate();
        }

        private void ShowCompact()
        {
            SeverinoForm compact = new SeverinoForm(_config, SetTrayText);
            compact.AllowClose = true;
            compact.Show();
            compact.BringToFront();
            compact.Activate();
        }

        private void ExitApp()
        {
            _main.AllowClose = true;
            _main.Close();
            _tray.Visible = false;
            ExitThread();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && _tray != null)
            {
                _tray.Dispose();
            }
            base.Dispose(disposing);
        }

        private static Icon LoadIcon()
        {
            try
            {
                string path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "severino.ico");
                if (File.Exists(path))
                {
                    return new Icon(path);
                }
            }
            catch (Exception)
            {
                // Sem ícone, usa o padrão do Windows.
            }
            return SystemIcons.Application;
        }
    }

    // ---------------------------------------------------------------------
    // Notícia demo (nenhum dado sai da máquina)
    // ---------------------------------------------------------------------

    internal sealed class DemoNews
    {
        internal string Country;
        internal string Code;
        internal string City;
        internal double Lat;
        internal double Lon;
        internal string Title;
        internal string Source;
        internal string Time;
        internal string Category;

        internal DemoNews(string code, string country, string city, double lat, double lon,
                          string title, string source, string time, string category)
        {
            Code = code;
            Country = country;
            City = city;
            Lat = lat;
            Lon = lon;
            Title = title;
            Source = source;
            Time = time;
            Category = category;
        }

        public override string ToString()
        {
            return Code + " · " + City + " — " + Title;
        }
    }

    internal sealed class CommandNotice
    {
        internal string Kind;
        internal string Text;
        internal DateTime At;

        internal CommandNotice(string kind, string text)
        {
            Kind = kind;
            Text = text;
            At = DateTime.Now;
        }
    }

    // ---------------------------------------------------------------------
    // Formulário principal
    // ---------------------------------------------------------------------

    public sealed class CommandForm : Form
    {
        private readonly AppConfig _config;
        private readonly Action<string> _statusSink;
        private readonly HttpClient _http;
        private readonly HttpClient _weatherHttp;
        private readonly JavaScriptSerializer _ser = new JavaScriptSerializer();
        private readonly List<ChatMessage> _history = new List<ChatMessage>();
        private readonly List<HudApp> _apps = new List<HudApp>();
        private readonly Dictionary<string, HudCard> _cards = new Dictionary<string, HudCard>();
        private readonly List<DemoNews> _news = new List<DemoNews>();
        private readonly List<CommandNotice> _notices = new List<CommandNotice>();

        private readonly CommandStage _stage;
        private readonly CommandRail _rail;
        private readonly CommandFeed _feed;
        private readonly CommandGuard _guard;
        private readonly ListBox _newsList;
        private readonly RichTextBox _noticeText;
        private readonly RichTextBox _chat;
        private readonly TextBox _input;
        private readonly CheckBox _voice;
        private readonly Label _headerStatus;
        private readonly Label _clock;
        private readonly Label _weatherTop;
        private readonly Label _weatherDetail;
        private readonly Label _networkDetail;
        private readonly Label _vram;
        private readonly Panel _services;
        private readonly WebBrowser _map;
        private readonly Panel _toast;
        private readonly Label _toastText;
        private readonly Timer _poll;
        private readonly Timer _pulse;
        private readonly Timer _weatherTimer;
        private readonly Timer _noticeTimer;
        private readonly Timer _toastTimer;

        private string _conversationId = Guid.NewGuid().ToString("N");
        private string _lastReply = "";
        private string _baseStatus = "INICIANDO…";
        private string _statusToken = "iniciando";
        private bool _busy;
        private bool _cascadeUp;
        private int _phase;
        private int _selectedNews;
        private long _lastRx;
        private long _lastTx;
        private bool _netReady;
        private long _sessionRx;
        private long _sessionTx;

        public bool AllowClose { get; set; }

        public CommandForm(AppConfig config, Action<string> statusSink)
        {
            _config = config;
            _statusSink = statusSink;
            _http = new HttpClient { Timeout = TimeSpan.FromSeconds(180) };
            _weatherHttp = new HttpClient { Timeout = TimeSpan.FromSeconds(12) };

            Text = "S.E.V.E.R.I.N.O. — centro de comando";
            Size = new Size(1780, 1000);
            MinimumSize = new Size(1360, 820);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = HudTheme.Bg;
            ForeColor = HudTheme.Text;
            Font = HudTheme.Body;
            KeyPreview = true;
            DoubleBuffered = true;

            try
            {
                string iconPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "severino.ico");
                if (File.Exists(iconPath))
                {
                    Icon = new Icon(iconPath);
                }
            }
            catch (Exception)
            {
                // Ícone ausente é aceitável.
            }

            DefineApps();
            DefineNews();

            TableLayoutPanel root = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 3,
                RowCount = 3,
                BackColor = HudTheme.Bg,
                Padding = new Padding(14, 12, 14, 12)
            };
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 86f));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 148f));
            root.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 286f));
            root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            root.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 330f));
            Controls.Add(root);

            // ---------------- Cabeçalho ----------------
            Panel header = new HudHeader
            {
                Dock = DockStyle.Top,
                Height = 80,
                BackColor = HudTheme.PanelA
            };
            Label title = new Label
            {
                Text = "S.E.V.E.R.I.N.O.",
                Location = new Point(22, 8),
                Size = new Size(420, 38),
                Font = new Font("Segoe UI", 23f, FontStyle.Bold),
                ForeColor = HudTheme.Cyan,
                BackColor = Color.Transparent
            };
            Label subtitle = new Label
            {
                Text = "SISTEMA · EMPRESARIAL · VIRTUAL · ESTRATÉGICO · ROTEIRIZADO · INTELIGENTE · NEGOCIAL · OPERACIONAL",
                Location = new Point(24, 46),
                Size = new Size(900, 16),
                Font = new Font("Consolas", 7.5f),
                ForeColor = HudTheme.Muted,
                BackColor = Color.Transparent
            };
            _weatherTop = new Label
            {
                Text = "CLIMA …",
                Location = new Point(0, 8),
                Size = new Size(300, 26),
                Font = HudTheme.Mono,
                ForeColor = HudTheme.Gold,
                BackColor = Color.Transparent,
                TextAlign = ContentAlignment.MiddleRight,
                Anchor = AnchorStyles.Top | AnchorStyles.Right
            };
            _headerStatus = new Label
            {
                Text = _baseStatus,
                Location = new Point(0, 34),
                Size = new Size(300, 22),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Cyan,
                BackColor = Color.Transparent,
                TextAlign = ContentAlignment.MiddleRight,
                Anchor = AnchorStyles.Top | AnchorStyles.Right
            };
            _clock = new Label
            {
                Text = DateTime.Now.ToString("dd/MM  HH:mm:ss"),
                Location = new Point(0, 56),
                Size = new Size(300, 18),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Muted,
                BackColor = Color.Transparent,
                TextAlign = ContentAlignment.MiddleRight,
                Anchor = AnchorStyles.Top | AnchorStyles.Right
            };
            header.Controls.Add(title);
            header.Controls.Add(subtitle);
            header.Controls.Add(_weatherTop);
            header.Controls.Add(_headerStatus);
            header.Controls.Add(_clock);
            root.Controls.Add(header, 0, 0);
            root.SetColumnSpan(header, 3);

            // ---------------- Coluna esquerda ----------------
            _rail = new CommandRail
            {
                Dock = DockStyle.Fill,
                BackColor = HudTheme.PanelA,
                Padding = new Padding(12, 10, 12, 10)
            };
            root.Controls.Add(_rail, 0, 1);

            Label railTitle = new Label
            {
                Text = "TELEMETRIA / SISTEMA",
                Location = new Point(12, 10),
                Size = new Size(262, 20),
                Font = HudTheme.Mono,
                ForeColor = HudTheme.Cyan,
                BackColor = Color.Transparent
            };
            _services = new Panel
            {
                Location = new Point(12, 38),
                Size = new Size(262, 210),
                BackColor = Color.Transparent
            };
            _vram = new Label
            {
                Location = new Point(12, 250),
                Size = new Size(262, 34),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Muted,
                BackColor = Color.Transparent
            };
            _weatherDetail = new Label
            {
                Location = new Point(12, 288),
                Size = new Size(262, 58),
                Font = new Font("Consolas", 8f),
                ForeColor = HudTheme.Text,
                BackColor = Color.Transparent
            };
            _networkDetail = new Label
            {
                Location = new Point(12, 350),
                Size = new Size(262, 54),
                Font = new Font("Consolas", 8f),
                ForeColor = HudTheme.Text,
                BackColor = Color.Transparent
            };
            _rail.Controls.Add(railTitle);
            _rail.Controls.Add(_services);
            _rail.Controls.Add(_vram);
            _rail.Controls.Add(_weatherDetail);
            _rail.Controls.Add(_networkDetail);

            Button briefing = MakeAction("BRIEFING  Ctrl+Alt+E", 12, 412, 262);
            Button hear = MakeAction("OUvir última resposta", 12, 446, 262);
            Button wake = MakeAction("Escutar “Ô Severino”", 12, 480, 262);
            Button plantao = MakeAction("PLANTÃO  iniciar serviços", 12, 514, 262);
            Button classic = MakeAction("PAINEL HUD ANTERIOR", 12, 548, 262);
            briefing.Click += (sender, args) => SendBriefingHotkey();
            hear.Click += async (sender, args) => await SpeakLastAsync();
            wake.Click += async (sender, args) => await SetWakeAsync(true);
            plantao.Click += async (sender, args) => await StartPlantaoAsync();
            classic.Click += (sender, args) => OpenClassicHud();
            _rail.Controls.Add(briefing);
            _rail.Controls.Add(hear);
            _rail.Controls.Add(wake);
            _rail.Controls.Add(plantao);
            _rail.Controls.Add(classic);

            // ---------------- Centro: mapa + cartões ----------------
            _stage = new CommandStage
            {
                Dock = DockStyle.Fill,
                BackColor = Color.Transparent
            };
            _stage.Paint += StagePaint;
            root.Controls.Add(_stage, 1, 1);

            Panel mapShell = new Panel
            {
                Location = new Point(14, 12),
                Size = new Size(700, 330),
                BackColor = HudTheme.PanelA
            };
            _map = new WebBrowser
            {
                Dock = DockStyle.Fill,
                ScriptErrorsSuppressed = true,
                IsWebBrowserContextMenuEnabled = false,
                AllowNavigation = false,
                BackColor = HudTheme.Bg
            };
            mapShell.Controls.Add(_map);
            Label mapCaption = new Label
            {
                Text = "MAPA MUNDI / NÓS DE NOTÍCIA (DEMO)",
                Location = new Point(8, 6),
                Size = new Size(360, 18),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Gold,
                BackColor = Color.Transparent
            };
            _stage.Controls.Add(mapShell);

            _stage.Resize += (sender, args) =>
            {
                int mapWidth = Math.Max(360, (int)(_stage.ClientSize.Width * 0.56));
                int mapHeight = Math.Max(220, (int)(_stage.ClientSize.Height * 0.48));
                mapShell.Size = new Size(mapWidth, mapHeight);
                LayoutCards(mapShell);
            };
            _stage.Controls.Add(mapCaption);
            mapCaption.BringToFront();

            // ---------------- Coluna direita ----------------
            _feed = new CommandFeed
            {
                Dock = DockStyle.Fill,
                BackColor = HudTheme.PanelA,
                Padding = new Padding(10, 8, 10, 8)
            };
            root.Controls.Add(_feed, 2, 1);

            Label feedTitle = new Label
            {
                Text = "INTELIGÊNCIA / FEED PARALELO",
                Location = new Point(10, 8),
                Size = new Size(310, 20),
                Font = HudTheme.Mono,
                ForeColor = HudTheme.Cyan,
                BackColor = Color.Transparent
            };
            _guard = new CommandGuard
            {
                Location = new Point(10, 34),
                Size = new Size(310, 154),
                BackColor = HudTheme.Bg
            };
            Label newsTitle = new Label
            {
                Text = "THE NEWS · DEMO LOCAL",
                Location = new Point(10, 196),
                Size = new Size(310, 20),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Gold,
                BackColor = Color.Transparent
            };
            _newsList = new ListBox
            {
                Location = new Point(10, 218),
                Size = new Size(310, 166),
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Text,
                BorderStyle = BorderStyle.FixedSingle,
                Font = new Font("Consolas", 8f),
                DrawMode = DrawMode.OwnerDrawFixed,
                ItemHeight = 22
            };
            _newsList.DrawItem += NewsDrawItem;
            _newsList.SelectedIndexChanged += (sender, args) =>
            {
                if (_newsList.SelectedIndex >= 0)
                {
                    _selectedNews = _newsList.SelectedIndex;
                    RenderMap();
                }
            };
            Label noticeTitle = new Label
            {
                Text = "POPUPS · MENSAGENS · ATUALIZAÇÕES",
                Location = new Point(10, 392),
                Size = new Size(310, 20),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Gold,
                BackColor = Color.Transparent
            };
            _noticeText = new RichTextBox
            {
                Location = new Point(10, 414),
                Size = new Size(310, 190),
                ReadOnly = true,
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Text,
                BorderStyle = BorderStyle.FixedSingle,
                Font = new Font("Consolas", 8f),
                ScrollBars = RichTextBoxScrollBars.Vertical
            };
            _feed.Controls.Add(feedTitle);
            _feed.Controls.Add(_guard);
            _feed.Controls.Add(newsTitle);
            _feed.Controls.Add(_newsList);
            _feed.Controls.Add(noticeTitle);
            _feed.Controls.Add(_noticeText);

            // ---------------- Rodapé: chat ----------------
            Panel footer = new HudFooter
            {
                Dock = DockStyle.Fill,
                BackColor = HudTheme.PanelA
            };
            root.Controls.Add(footer, 0, 2);
            root.SetColumnSpan(footer, 3);

            _chat = new RichTextBox
            {
                Location = new Point(16, 10),
                Size = new Size(1200, 60),
                ReadOnly = true,
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Text,
                BorderStyle = BorderStyle.None,
                Font = new Font("Segoe UI", 9f),
                Padding = new Padding(6, 6, 6, 6)
            };
            _input = new TextBox
            {
                Location = new Point(16, 76),
                Size = new Size(1180, 50),
                Multiline = true,
                AcceptsReturn = true,
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Text,
                BorderStyle = BorderStyle.FixedSingle,
                Font = HudTheme.Body
            };
            _input.KeyDown += InputKeyDown;
            _voice = new CheckBox
            {
                Text = "VOZ",
                Location = new Point(1206, 84),
                Size = new Size(70, 26),
                ForeColor = HudTheme.Gold,
                Checked = true
            };
            Button send = MakeAction("ENVIAR", 1280, 80, 110);
            Button clear = MakeAction("LIMPAR", 1400, 80, 100);
            Button compact = MakeAction("COMPACTA", 1510, 80, 120);
            send.Click += async (sender, args) => await SendAsync();
            clear.Click += (sender, args) => ClearChat();
            compact.Click += (sender, args) => OpenCompact();
            footer.Controls.Add(_chat);
            footer.Controls.Add(_input);
            footer.Controls.Add(_voice);
            footer.Controls.Add(send);
            footer.Controls.Add(clear);
            footer.Controls.Add(compact);

            // ---------------- Toast ----------------
            _toast = new Panel
            {
                Size = new Size(420, 74),
                BackColor = HudTheme.PanelB,
                Visible = false
            };
            _toastText = new Label
            {
                Location = new Point(14, 10),
                Size = new Size(392, 54),
                Font = new Font("Consolas", 9f),
                ForeColor = HudTheme.Gold,
                BackColor = Color.Transparent
            };
            _toast.Controls.Add(_toastText);
            Controls.Add(_toast);

            foreach (DemoNews item in _news)
            {
                _newsList.Items.Add(item);
            }
            if (_news.Count > 0)
            {
                _newsList.SelectedIndex = 0;
            }

            // ---------------- Timers ----------------
            _poll = new Timer { Interval = Math.Max(5, config.PollSeconds) * 1000 };
            _poll.Tick += async (sender, args) =>
            {
                await RefreshStatusAsync();
                ReadNetwork();
            };
            _pulse = new Timer { Interval = 140 };
            _pulse.Tick += (sender, args) =>
            {
                _phase++;
                _clock.Text = DateTime.Now.ToString("dd/MM  HH:mm:ss");
                _headerStatus.ForeColor = _phase % 10 < 5 ? HudTheme.Cyan : HudTheme.Gold;
                _guard.Phase = _phase;
                _stage.Invalidate();
                _guard.Invalidate();
            };
            _weatherTimer = new Timer { Interval = 15 * 60 * 1000 };
            _weatherTimer.Tick += async (sender, args) => await RefreshWeatherAsync();
            _noticeTimer = new Timer { Interval = 9000 };
            _noticeTimer.Tick += (sender, args) => RotateNotice();
            _toastTimer = new Timer { Interval = 4200 };
            _toastTimer.Tick += (sender, args) => _toast.Visible = false;

            Resize += (sender, args) => PositionToast();
            Shown += async (sender, args) =>
            {
                Append("SISTEMA", "Centro de comando online. Notícias em modo DEMO local.", HudTheme.Muted);
                LayoutCards(mapShell);
                RenderMap();
                ReadNetwork();
                AddNotice("SIS", "Painel de comando inicializado.");
                await RefreshStatusAsync();
                await RefreshWeatherAsync();
                _poll.Start();
                _pulse.Start();
                _weatherTimer.Start();
                _noticeTimer.Start();
                _toastTimer.Start();
            };
        }

        // -------------------------------------------------------------
        // Dados
        // -------------------------------------------------------------

        private void DefineApps()
        {
            _apps.Add(new HudApp("assistant", "assistant", "NÚCLEO", "agentes · crachá · didático", "◈", HudTheme.Cyan));
            _apps.Add(new HudApp("voice", "voice", "VOZ", "XTTS v2 · clonagem local", "♫", HudTheme.Gold));
            _apps.Add(new HudApp("ollama", "ollama", "CÉREBRO", "modelo local · :11434", "◇", HudTheme.Cyan));
            _apps.Add(new HudApp("wake", "wake", "ESCUTA", "wake word + duas palmas", "◎", HudTheme.Green));
            _apps.Add(new HudApp("pc", "pc", "ESTAÇÃO PC", "loopback · operador", "▣", HudTheme.Gold));
            _apps.Add(new HudApp("hotkey", "hotkey", "ATALHOS", "Ctrl+Alt+D/E · Shift+Alt+S", "⌘", HudTheme.Cyan));
            _apps.Add(new HudApp("opencode", "", "OPENCODE", "terminal de código local", "⌁", HudTheme.Gold));
            _apps.Add(new HudApp("site", "site", "SITE", "institucional · Thrive", "△", HudTheme.Cyan));
            _apps.Add(new HudApp("studio", "", "FÁBULAS", "Criador de Fábulas", "✦", HudTheme.Gold));
            _apps.Add(new HudApp("missions", "", "MISSÕES", "painel dos universos", "⬡", HudTheme.Green));
        }

        private void DefineNews()
        {
            _news.Add(new DemoNews("BR", "Brasil", "Brasília", -15.79, -47.88,
                "Congresso discute nova regra para o Orçamento", "DEMO · Nacional", "agora", "POL"));
            _news.Add(new DemoNews("US", "Estados Unidos", "Washington", 38.91, -77.04,
                "Federal Reserve mantém juros e sinaliza cortes", "DEMO · Mundo", "12 min", "ECO"));
            _news.Add(new DemoNews("GB", "Reino Unido", "Londres", 51.51, -0.13,
                "Banco da Inglaterra revisa previsão de inflação", "DEMO · Mundo", "24 min", "ECO"));
            _news.Add(new DemoNews("JP", "Japão", "Tóquio", 35.68, 139.69,
                "Bolsa de Tóquio fecha em alta após dados de exportação", "DEMO · Ásia", "31 min", "ECO"));
            _news.Add(new DemoNews("DE", "Alemanha", "Berlim", 52.52, 13.40,
                "Indústria alemã anuncia investimento em energia", "DEMO · Europa", "45 min", "TEC"));
            _news.Add(new DemoNews("CN", "China", "Pequim", 39.90, 116.41,
                "Exportações chinesas crescem no trimestre", "DEMO · Ásia", "1 h", "ECO"));
            _news.Add(new DemoNews("IN", "Índia", "Nova Délhi", 28.61, 77.21,
                "Chuvas afetam safra e elevam preços locais", "DEMO · Ásia", "1 h", "CLR"));
            _news.Add(new DemoNews("RU", "Rússia", "Moscou", 55.76, 37.62,
                "Mercado energético acompanha novas sanções", "DEMO · Europa", "2 h", "ECO"));
            _news.Add(new DemoNews("ZA", "África do Sul", "Cidade do Cabo", -33.92, 18.42,
                "Porto amplia capacidade de cargas", "DEMO · África", "2 h", "ECO"));
            _news.Add(new DemoNews("AU", "Austrália", "Sydney", -33.87, 151.21,
                "Operadora anuncia nova rede de dados", "DEMO · Oceania", "3 h", "TEC"));
            _news.Add(new DemoNews("MX", "México", "Cidade do México", 19.43, -99.13,
                "Câmbio fecha estável após decisão do banco central", "DEMO · Américas", "3 h", "ECO"));
            _news.Add(new DemoNews("AR", "Argentina", "Buenos Aires", -34.60, -58.38,
                "Bolsa local opera com volatilidade", "DEMO · Américas", "4 h", "ECO"));
        }

        // -------------------------------------------------------------
        // Mapa SVG (HTML no WebBrowser)
        // -------------------------------------------------------------

        private static readonly double[,] NorthAmerica =
        {
            { -168,65 }, { -160,70 }, { -140,70 }, { -128,70 }, { -120,72 }, { -110,68 },
            { -100,70 }, { -90,72 }, { -80,73 }, { -70,70 }, { -60,60 }, { -55,52 },
            { -65,45 }, { -70,42 }, { -75,35 }, { -81,25 }, { -84,22 }, { -90,21 },
            { -97,18 }, { -105,20 }, { -110,24 }, { -115,30 }, { -120,34 }, { -125,42 },
            { -130,50 }, { -140,58 }, { -150,60 }, { -160,60 }, { -168,65 }
        };

        private static readonly double[,] SouthAmerica =
        {
            { -81,8 }, { -75,10 }, { -70,12 }, { -62,10 }, { -52,5 }, { -50,0 },
            { -44,-2 }, { -38,-6 }, { -35,-10 }, { -39,-16 }, { -45,-24 }, { -48,-28 },
            { -52,-34 }, { -58,-38 }, { -62,-42 }, { -65,-48 }, { -68,-55 }, { -73,-52 },
            { -75,-45 }, { -73,-38 }, { -71,-30 }, { -70,-20 }, { -75,-14 }, { -79,-6 },
            { -81,0 }, { -81,8 }
        };

        private static readonly double[,] Europe =
        {
            { -10,36 }, { -9,43 }, { -5,44 }, { -2,48 }, { 2,51 }, { 4,53 }, { 8,54 },
            { 12,55 }, { 18,55 }, { 24,57 }, { 30,60 }, { 30,66 }, { 25,70 }, { 20,70 },
            { 15,68 }, { 10,63 }, { 5,60 }, { 0,58 }, { -5,58 }, { -10,60 }, { -10,55 },
            { -6,50 }, { -9,45 }, { -10,36 }
        };

        private static readonly double[,] Africa =
        {
            { -17,15 }, { -16,21 }, { -10,27 }, { -5,32 }, { 0,36 }, { 10,37 },
            { 20,32 }, { 30,31 }, { 33,28 }, { 35,24 }, { 37,18 }, { 43,11 }, { 51,11 },
            { 50,4 }, { 43,-2 }, { 40,-10 }, { 35,-18 }, { 32,-25 }, { 28,-32 },
            { 20,-35 }, { 15,-35 }, { 12,-28 }, { 10,-18 }, { 5,-5 }, { 0,4 },
            { -8,5 }, { -13,9 }, { -17,15 }
        };

        private static readonly double[,] Asia =
        {
            { 30,66 }, { 40,68 }, { 55,70 }, { 70,72 }, { 90,75 }, { 110,74 }, { 130,72 },
            { 150,70 }, { 160,66 }, { 170,62 }, { 180,65 }, { 180,55 }, { 160,55 },
            { 150,50 }, { 143,45 }, { 135,40 }, { 130,35 }, { 125,30 }, { 122,22 },
            { 115,20 }, { 110,10 }, { 105,5 }, { 100,5 }, { 98,12 }, { 95,16 },
            { 90,22 }, { 85,20 }, { 80,10 }, { 75,8 }, { 72,20 }, { 68,24 }, { 62,25 },
            { 57,25 }, { 50,28 }, { 45,35 }, { 40,40 }, { 35,42 }, { 30,45 },
            { 28,50 }, { 30,55 }, { 30,66 }
        };

        private static readonly double[,] Oceania =
        {
            { 113,-22 }, { 115,-30 }, { 120,-34 }, { 130,-32 }, { 138,-35 }, { 145,-38 },
            { 150,-35 }, { 153,-28 }, { 150,-22 }, { 145,-16 }, { 140,-12 }, { 132,-11 },
            { 125,-14 }, { 118,-20 }, { 113,-22 }
        };

        private static string Polygon(double[,] points)
        {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < points.GetLength(0); i++)
            {
                double x = (points[i, 0] + 180.0) * 1000.0 / 360.0;
                double y = (90.0 - points[i, 1]) * 500.0 / 180.0;
                if (i > 0)
                {
                    sb.Append(' ');
                }
                sb.Append(x.ToString("0.0", CultureInfo.InvariantCulture));
                sb.Append(',');
                sb.Append(y.ToString("0.0", CultureInfo.InvariantCulture));
            }
            return sb.ToString();
        }

        private static double PctX(double lon)
        {
            return (lon + 180.0) * 100.0 / 360.0;
        }

        private static double PctY(double lat)
        {
            return (90.0 - lat) * 100.0 / 180.0;
        }

        private void RenderMap()
        {
            try
            {
                StringBuilder html = new StringBuilder();
                html.Append("<!doctype html><html><head><meta charset=\"utf-8\">");
                html.Append("<meta http-equiv=\"X-UA-Compatible\" content=\"IE=edge\">");
                html.Append("<style>");
                html.Append("html,body{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:#050a12;font-family:Consolas,monospace}");
                html.Append("#w{position:relative;width:100%;height:100%}");
                html.Append("svg{position:absolute;left:0;top:0;width:100%;height:100%}");
                html.Append(".pin{position:absolute;width:9px;height:9px;border-radius:50%;background:#39d5ff;box-shadow:0 0 8px #39d5ff;transform:translate(-50%,-50%);cursor:help}");
                html.Append(".pin i{position:absolute;left:-7px;top:-7px;width:23px;height:23px;border:1px solid rgba(57,213,255,.35);border-radius:50%}");
                html.Append(".pin.s{background:#e8be72;box-shadow:0 0 16px #e8be72;width:15px;height:15px}");
                html.Append(".pin.s i{left:-11px;top:-11px;width:37px;height:37px;border-color:rgba(232,190,114,.65)}");
                html.Append(".lab{position:absolute;color:#7fa8bf;font-size:9px;transform:translate(9px,-50%);white-space:nowrap}");
                html.Append(".lab.s{color:#e8be72;font-weight:bold}");
                html.Append(".tag{position:absolute;left:10px;top:8px;color:#39d5ff;font-size:10px;letter-spacing:2px}");
                html.Append(".tag2{position:absolute;right:10px;bottom:8px;color:#e8be72;font-size:9px}");
                html.Append("</style></head><body><div id=\"w\">");
                html.Append("<svg viewBox=\"0 0 1000 500\" preserveAspectRatio=\"none\">");
                html.Append("<defs><pattern id=\"g\" width=\"25\" height=\"25\" patternUnits=\"userSpaceOnUse\">");
                html.Append("<path d=\"M25 0 H0 V25\" fill=\"none\" stroke=\"#0d2231\" stroke-width=\"1\"/></pattern></defs>");
                html.Append("<rect width=\"1000\" height=\"500\" fill=\"url(#g)\"/>");
                html.Append("<polygon points=\"" + Polygon(NorthAmerica) + "\" fill=\"#0b2434\" stroke=\"#1d5c78\" stroke-width=\"1.2\"/>");
                html.Append("<polygon points=\"" + Polygon(SouthAmerica) + "\" fill=\"#0b2434\" stroke=\"#1d5c78\" stroke-width=\"1.2\"/>");
                html.Append("<polygon points=\"" + Polygon(Europe) + "\" fill=\"#0b2434\" stroke=\"#1d5c78\" stroke-width=\"1.2\"/>");
                html.Append("<polygon points=\"" + Polygon(Africa) + "\" fill=\"#0b2434\" stroke=\"#1d5c78\" stroke-width=\"1.2\"/>");
                html.Append("<polygon points=\"" + Polygon(Asia) + "\" fill=\"#0b2434\" stroke=\"#1d5c78\" stroke-width=\"1.2\"/>");
                html.Append("<polygon points=\"" + Polygon(Oceania) + "\" fill=\"#0b2434\" stroke=\"#1d5c78\" stroke-width=\"1.2\"/>");
                html.Append("<line x1=\"0\" y1=\"250\" x2=\"1000\" y2=\"250\" stroke=\"#123044\" stroke-width=\"1\"/>");
                html.Append("<line x1=\"500\" y1=\"0\" x2=\"500\" y2=\"500\" stroke=\"#123044\" stroke-width=\"1\"/>");
                html.Append("<rect x=\"1\" y=\"1\" width=\"998\" height=\"498\" fill=\"none\" stroke=\"#1d5c78\" stroke-width=\"2\"/>");
                html.Append("</svg>");
                html.Append("<div class=\"tag\">MAPA MUNDI // 12 NÓS</div>");
                html.Append("<div class=\"tag2\">DADOS DEMO · SEM REDE</div>");

                for (int i = 0; i < _news.Count; i++)
                {
                    DemoNews n = _news[i];
                    string cls = i == _selectedNews ? " pin s" : " pin";
                    string labCls = i == _selectedNews ? "lab s" : "lab";
                    string tip = HtmlEscape(n.Country + " · " + n.City + " — " + n.Title);
                    html.Append("<div class=\"" + cls.Trim() + "\" style=\"left:");
                    html.Append(PctX(n.Lon).ToString("0.00", CultureInfo.InvariantCulture));
                    html.Append("%;top:");
                    html.Append(PctY(n.Lat).ToString("0.00", CultureInfo.InvariantCulture));
                    html.Append("%\" title=\"" + tip + "\"><i></i></div>");
                    html.Append("<div class=\"" + labCls + "\" style=\"left:");
                    html.Append(PctX(n.Lon).ToString("0.00", CultureInfo.InvariantCulture));
                    html.Append("%;top:");
                    html.Append(PctY(n.Lat).ToString("0.00", CultureInfo.InvariantCulture));
                    html.Append("%\">" + HtmlEscape(n.Code) + "</div>");
                }

                html.Append("</div></body></html>");
                _map.DocumentText = html.ToString();
            }
            catch (Exception)
            {
                // WebBrowser indisponível não derruba o painel.
            }
        }

        private static string HtmlEscape(string text)
        {
            if (string.IsNullOrEmpty(text))
            {
                return "";
            }
            return text.Replace("&", "&amp;").Replace("<", "&lt;").Replace(">", "&gt;").Replace("\"", "&quot;");
        }

        private void NewsDrawItem(object sender, DrawItemEventArgs e)
        {
            if (e.Index < 0 || e.Index >= _news.Count)
            {
                return;
            }
            e.DrawBackground();
            DemoNews n = _news[e.Index];
            bool selected = e.Index == _selectedNews;
            Color color = selected ? HudTheme.Gold :
                (n.Category == "ECO" ? HudTheme.Green :
                 n.Category == "TEC" ? HudTheme.Cyan : HudTheme.Text);
            using (SolidBrush brush = new SolidBrush(color))
            {
                e.Graphics.DrawString(n.Code + "  " + n.Title, e.Font, brush, e.Bounds.X + 4, e.Bounds.Y + 3);
            }
            if (selected)
            {
                using (Pen pen = new Pen(HudTheme.Gold))
                {
                    e.Graphics.DrawRectangle(pen, new Rectangle(e.Bounds.X, e.Bounds.Y, e.Bounds.Width - 1, e.Bounds.Height - 1));
                }
            }
        }

        // -------------------------------------------------------------
        // Cartões dos aplicativos
        // -------------------------------------------------------------

        private void LayoutCards(Panel mapShell)
        {
            Panel host = _stage;
            for (int i = host.Controls.Count - 1; i >= 0; i--)
            {
                Control c = host.Controls[i];
                if (c is HudCard)
                {
                    host.Controls.RemoveAt(i);
                }
            }
            _cards.Clear();

            int left = mapShell.Right + 14;
            int top = 12;
            int width = Math.Max(180, _stage.ClientSize.Width - left - 14);
            int height = Math.Max(120, _stage.ClientSize.Height - top - 12);
            int cols = width >= 620 ? 3 : (width >= 400 ? 2 : 1);
            int rows = (int)Math.Ceiling((double)_apps.Count / cols);
            int gap = 10;
            int cardWidth = Math.Max(170, (width - gap * (cols - 1)) / cols);
            int cardHeight = Math.Max(92, (height - gap * (rows - 1)) / rows);

            for (int i = 0; i < _apps.Count; i++)
            {
                HudApp app = _apps[i];
                HudCard card = new HudCard
                {
                    CardTitle = app.Title,
                    CardSubtitle = app.Subtitle,
                    CardGlyph = app.Glyph,
                    CardAccent = app.Accent,
                    Location = new Point(left + (i % cols) * (cardWidth + gap),
                                         top + (i / cols) * (cardHeight + gap)),
                    Size = new Size(cardWidth, cardHeight),
                    Anchor = AnchorStyles.Top | AnchorStyles.Left
                };
                AddCardActions(card, app);
                host.Controls.Add(card);
                _cards[app.Id] = card;
            }
        }

        private void AddCardActions(HudCard card, HudApp app)
        {
            if (app.Id == "site")
            {
                AddMini(card, "ABRIR", 0, () => OpenBrowser("/"));
                return;
            }
            if (app.Id == "studio")
            {
                AddMini(card, "ABRIR", 0, () => OpenBrowser("/criador-de-fabulas"));
                return;
            }
            if (app.Id == "missions")
            {
                AddMini(card, "ABRIR", 0, () => OpenBrowser("/missoes"));
                return;
            }
            if (app.Id == "opencode")
            {
                AddMini(card, "ABRIR", 0, async () => await LaunchOpencodeAsync());
                return;
            }

            AddMini(card, "INICIAR", 0, async () => await StartServiceAsync(app.ServiceKey));
            if (app.Id == "assistant")
            {
                AddMini(card, "CHAT", 1, () => _input.Focus());
            }
            else if (app.Id == "voice")
            {
                AddMini(card, "FALAR", 1, async () => await SpeakLastAsync());
            }
            else if (app.Id == "pc")
            {
                AddMini(card, "ABRIR", 1, () => OpenBrowser("/pc"));
            }
            AddMini(card, "PARAR", 2, async () => await StopServiceAsync(app.ServiceKey));
        }

        private void AddMini(HudCard card, string label, int index, Action action)
        {
            Button button = new Button
            {
                Text = label,
                Location = new Point(12 + index * 78, card.Height - 32),
                Size = new Size(72, 22),
                FlatStyle = FlatStyle.Flat,
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Cyan,
                Font = new Font("Consolas", 8f, FontStyle.Bold),
                Cursor = Cursors.Hand,
                Anchor = AnchorStyles.Bottom | AnchorStyles.Left
            };
            button.FlatAppearance.BorderColor = HudTheme.CyanDim;
            button.Click += (sender, args) => action();
            card.Controls.Add(button);
        }

        private Button MakeAction(string text, int x, int y, int width)
        {
            Button button = new Button
            {
                Text = text,
                Location = new Point(x, y),
                Size = new Size(width, 28),
                FlatStyle = FlatStyle.Flat,
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Gold,
                Font = new Font("Consolas", 8f, FontStyle.Bold),
                Cursor = Cursors.Hand
            };
            button.FlatAppearance.BorderColor = HudTheme.CyanDim;
            return button;
        }

        private void StagePaint(object sender, PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            Rectangle r = _stage.ClientRectangle;
            using (Pen grid = new Pen(Color.FromArgb(18, 40, 58)))
            {
                for (int x = 0; x < r.Width; x += 40)
                {
                    g.DrawLine(grid, x, 0, x, r.Height);
                }
                for (int y = 0; y < r.Height; y += 40)
                {
                    g.DrawLine(grid, 0, y, r.Width, y);
                }
            }
            int scan = (_phase * 3) % Math.Max(1, r.Height);
            using (Pen scanPen = new Pen(Color.FromArgb(28, HudTheme.Cyan)))
            {
                g.DrawLine(scanPen, 0, scan, r.Width, scan);
            }
        }

        // -------------------------------------------------------------
        // Status, clima e rede
        // -------------------------------------------------------------

        private async Task RefreshStatusAsync()
        {
            try
            {
                string json = await _http.GetStringAsync(_config.BaseUrl + "/cascade/status");
                Dictionary<string, object> root = _ser.Deserialize<Dictionary<string, object>>(json);
                Dictionary<string, object> services = null;
                if (root != null && root.ContainsKey("services"))
                {
                    services = root["services"] as Dictionary<string, object>;
                }
                _cascadeUp = true;

                foreach (HudApp app in _apps)
                {
                    HudCard card;
                    if (!_cards.TryGetValue(app.Id, out card))
                    {
                        continue;
                    }
                    if (string.IsNullOrEmpty(app.ServiceKey))
                    {
                        card.SetStatus("DISPONÍVEL", true, false);
                        continue;
                    }
                    if (app.Id == "site")
                    {
                        card.SetStatus("ONLINE", true, false);
                        continue;
                    }
                    Dictionary<string, object> service = GetService(services, app.ServiceKey);
                    if (service == null)
                    {
                        card.SetStatus("AUSENTE", false, false);
                        continue;
                    }
                    bool healthy = IsTrue(GetValue(service, "healthy"));
                    string mode = Convert.ToString(GetValue(service, "mode"));
                    bool owned = mode == "own" || mode == "adopted";
                    card.SetStatus(healthy ? (owned ? "ATIVO · " + mode.ToUpperInvariant() : "ATIVO") : "OFFLINE",
                                   healthy, owned);
                }

                bool assistant = IsHealthy(services, "assistant");
                bool ollama = IsHealthy(services, "ollama");
                bool voice = IsHealthy(services, "voice");
                bool wake = IsRunning(services, "wake");

                if (!assistant)
                {
                    _baseStatus = "CASCADE ONLINE · NÚCLEO FORA DO AR";
                    _statusToken = "parcial";
                }
                else if (!ollama)
                {
                    _baseStatus = "PRONTO · OLLAMA NÃO RESPONDE";
                    _statusToken = "parcial";
                }
                else if (!voice)
                {
                    _baseStatus = "PRONTO · VOZ CARREGANDO";
                    _statusToken = "sem-voz";
                }
                else
                {
                    _baseStatus = "TODOS OS SISTEMAS OPERACIONAIS" + (wake ? " · ESCUTANDO" : "");
                    _statusToken = "pronto";
                }
                _headerStatus.Text = _baseStatus;
                _statusSink(_statusToken);
                BuildServiceRows(services);
                await RefreshVramAsync();
            }
            catch (Exception)
            {
                _cascadeUp = false;
                _baseStatus = "CASCADE OFFLINE — use PLANTÃO";
                _statusToken = "offline";
                _headerStatus.Text = _baseStatus;
                _statusSink("offline");
                foreach (HudCard card in _cards.Values)
                {
                    card.SetStatus("INACESSÍVEL", false, false);
                }
            }
        }

        private async Task RefreshVramAsync()
        {
            try
            {
                string json = await _http.GetStringAsync(_config.BaseUrl + "/cascade/vram");
                Dictionary<string, object> vram = _ser.Deserialize<Dictionary<string, object>>(json);
                object gpu;
                if (vram != null && vram.TryGetValue("gpu", out gpu) && gpu != null)
                {
                    object free;
                    object total;
                    vram.TryGetValue("free_mib", out free);
                    vram.TryGetValue("total_mib", out total);
                    _vram.Text = string.Format("VRAM  {0}\n{1} MB livres / {2} MB", gpu, free, total);
                }
                else
                {
                    _vram.Text = "VRAM indisponível neste hardware.";
                }
            }
            catch (Exception)
            {
                _vram.Text = "VRAM não consultada.";
            }
        }

        private async Task RefreshWeatherAsync()
        {
            string lat = _config.Latitude.ToString("0.####", CultureInfo.InvariantCulture);
            string lon = _config.Longitude.ToString("0.#####", CultureInfo.InvariantCulture);
            string url = "https://api.open-meteo.com/v1/forecast?latitude=" + lat +
                         "&longitude=" + lon +
                         "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code" +
                         "&timezone=America%2FSao_Paulo";
            string cachePath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "weather-cache.json");
            string json = null;
            for (int attempt = 0; attempt < 3 && json == null; attempt++)
            {
                bool failed = false;
                try
                {
                    json = await _weatherHttp.GetStringAsync(url);
                }
                catch (Exception)
                {
                    json = null;
                    failed = true;
                }
                if (failed && attempt < 2)
                {
                    await Task.Delay(600);
                }
            }

            bool cached = false;
            if (string.IsNullOrEmpty(json))
            {
                try
                {
                    if (File.Exists(cachePath))
                    {
                        json = File.ReadAllText(cachePath, Encoding.UTF8);
                        cached = true;
                    }
                }
                catch (Exception)
                {
                    // Cache ilegível também é aceitável.
                }
            }
            else
            {
                try
                {
                    File.WriteAllText(cachePath, json, Encoding.UTF8);
                }
                catch (Exception)
                {
                    // Falha ao gravar cache não impede o uso do dado atual.
                }
            }

            if (string.IsNullOrEmpty(json))
            {
                _weatherTop.Text = "CLIMA INDISPONÍVEL";
                _weatherDetail.Text = "Não foi possível consultar o Open-Meteo.\nTentativa automática em 15 min.";
                return;
            }

            try
            {
                Dictionary<string, object> root = _ser.Deserialize<Dictionary<string, object>>(json);
                Dictionary<string, object> current = null;
                if (root != null && root.ContainsKey("current"))
                {
                    current = root["current"] as Dictionary<string, object>;
                }
                if (current == null)
                {
                    throw new Exception("resposta sem current");
                }
                double temp = ToDouble(GetValue(current, "temperature_2m"));
                double feels = ToDouble(GetValue(current, "apparent_temperature"));
                double humidity = ToDouble(GetValue(current, "relative_humidity_2m"));
                double wind = ToDouble(GetValue(current, "wind_speed_10m"));
                int code = (int)ToDouble(GetValue(current, "weather_code"));

                _weatherTop.Text = _config.CityName.ToUpperInvariant() + "  " +
                                   temp.ToString("0", CultureInfo.InvariantCulture) + "°C  " + WeatherText(code) +
                                   (cached ? " (CACHE)" : "");
                _weatherDetail.Text = _config.CityName.ToUpperInvariant() + " · " + WeatherText(code) + "\n" +
                                      "SENSAÇÃO " + feels.ToString("0", CultureInfo.InvariantCulture) + "°C" +
                                      "   UMIDADE " + humidity.ToString("0", CultureInfo.InvariantCulture) + "%\n" +
                                      "VENTO " + wind.ToString("0.0", CultureInfo.InvariantCulture) + " km/h  ·  Open-Meteo" +
                                      (cached ? "\nÚltimo dado salvo em disco." : "");
                AddNotice("CLR", (cached ? "Clima em cache: " : "Clima atualizado: ") +
                                 temp.ToString("0", CultureInfo.InvariantCulture) + "°C em " + _config.CityName + ".");
            }
            catch (Exception)
            {
                _weatherTop.Text = "CLIMA INDISPONÍVEL";
                _weatherDetail.Text = "Resposta do Open-Meteo inválida.\nTentativa automática em 15 min.";
            }
        }

        private static string WeatherText(int code)
        {
            if (code == 0) { return "CEU LIMPO"; }
            if (code == 1 || code == 2) { return "PARCIALMENTE NUBLADO"; }
            if (code == 3) { return "NUBLADO"; }
            if (code >= 45 && code <= 48) { return "NEVOEIRO"; }
            if (code >= 51 && code <= 57) { return "GAROA"; }
            if (code >= 61 && code <= 67) { return "CHUVA"; }
            if (code >= 71 && code <= 77) { return "NEVE"; }
            if (code >= 80 && code <= 82) { return "PANCADAS"; }
            if (code >= 95) { return "TROVOADA"; }
            return "TEMPO INSTÁVEL";
        }

        private void ReadNetwork()
        {
            try
            {
                long rx = 0;
                long tx = 0;
                foreach (NetworkInterface nic in NetworkInterface.GetAllNetworkInterfaces())
                {
                    if (nic.NetworkInterfaceType == NetworkInterfaceType.Loopback ||
                        nic.OperationalStatus != OperationalStatus.Up)
                    {
                        continue;
                    }
                    IPv4InterfaceStatistics stats = nic.GetIPv4Statistics();
                    rx += stats.BytesReceived;
                    tx += stats.BytesSent;
                }
                if (!_netReady)
                {
                    _lastRx = rx;
                    _lastTx = tx;
                    _sessionRx = rx;
                    _sessionTx = tx;
                    _netReady = true;
                }
                else
                {
                    _sessionRx = rx;
                    _sessionTx = tx;
                }
                double seconds = Math.Max(1.0, _poll.Interval / 1000.0);
                double rxRate = Math.Max(0, rx - _lastRx) / seconds / 1024.0;
                double txRate = Math.Max(0, tx - _lastTx) / seconds / 1024.0;
                _lastRx = rx;
                _lastTx = tx;
                _networkDetail.Text =
                    "DADOS / REDE\n" +
                    "RX " + FormatBytes(_sessionRx) + "  TX " + FormatBytes(_sessionTx) + "\n" +
                    "↓ " + rxRate.ToString("0.0", CultureInfo.InvariantCulture) + " KB/s" +
                    "   ↑ " + txRate.ToString("0.0", CultureInfo.InvariantCulture) + " KB/s";
            }
            catch (Exception)
            {
                _networkDetail.Text = "DADOS / REDE\ncontadores indisponíveis";
            }
        }

        private static string FormatBytes(long bytes)
        {
            if (bytes < 1024) { return bytes + " B"; }
            if (bytes < 1024L * 1024L) { return (bytes / 1024.0).ToString("0.0", CultureInfo.InvariantCulture) + " KB"; }
            if (bytes < 1024L * 1024L * 1024L) { return (bytes / (1024.0 * 1024.0)).ToString("0.00", CultureInfo.InvariantCulture) + " MB"; }
            return (bytes / (1024.0 * 1024.0 * 1024.0)).ToString("0.00", CultureInfo.InvariantCulture) + " GB";
        }

        private void BuildServiceRows(Dictionary<string, object> services)
        {
            if (_services.InvokeRequired)
            {
                _services.BeginInvoke(new Action(() => BuildServiceRows(services)));
                return;
            }
            _services.Controls.Clear();
            string[] names = { "assistant", "ollama", "voice", "wake", "pc", "hotkey", "cascade" };
            for (int i = 0; i < names.Length; i++)
            {
                string name = names[i];
                bool ok = name == "cascade" ? _cascadeUp : IsHealthy(services, name);
                bool running = name == "cascade" ? _cascadeUp : IsRunning(services, name);
                Color color = ok ? (running ? HudTheme.Gold : HudTheme.Green) : HudTheme.Red;
                Label row = new Label
                {
                    Text = (ok ? "● " : "○ ") + name.ToUpperInvariant() +
                           (running ? "  EM USO" : ok ? "  OK" : "  OFF"),
                    Location = new Point(0, i * 28),
                    Size = new Size(262, 22),
                    Font = HudTheme.MonoSmall,
                    ForeColor = color,
                    BackColor = Color.Transparent
                };
                _services.Controls.Add(row);
            }
        }

        private static Dictionary<string, object> GetService(Dictionary<string, object> services, string name)
        {
            if (services == null || !services.ContainsKey(name))
            {
                return null;
            }
            return services[name] as Dictionary<string, object>;
        }

        private static object GetValue(Dictionary<string, object> dict, string key)
        {
            object value;
            return dict != null && dict.TryGetValue(key, out value) ? value : null;
        }

        private static bool IsHealthy(Dictionary<string, object> services, string name)
        {
            return IsTrue(GetValue(GetService(services, name), "healthy"));
        }

        private static bool IsRunning(Dictionary<string, object> services, string name)
        {
            Dictionary<string, object> service = GetService(services, name);
            string mode = Convert.ToString(GetValue(service, "mode"));
            return mode == "own" || mode == "adopted";
        }

        private static bool IsTrue(object value)
        {
            if (value == null) { return false; }
            if (value is bool) { return (bool)value; }
            string text = Convert.ToString(value).Trim().ToLowerInvariant();
            return text == "true" || text == "1";
        }

        private static double ToDouble(object value)
        {
            try
            {
                return Convert.ToDouble(value, CultureInfo.InvariantCulture);
            }
            catch (Exception)
            {
                return 0;
            }
        }

        // -------------------------------------------------------------
        // Feed de notificações e toast
        // -------------------------------------------------------------

        private readonly string[] _noticeScript =
        {
            "APP  Núcleo respondeu em 0,4 s.",
            "MSG  Briefing diário disponível (Ctrl+Alt+E).",
            "UPD  Voz XTTS v2 pronta para clonagem local.",
            "SEC  Guarada verificou o crachá do operador.",
            "APP  OpenCode pronto na estação local.",
            "MSG  Missões sincronizadas com o acervo.",
            "NEWS " + "Brasília — Congresso discute nova regra para o Orçamento.",
            "UPD  Cache de fala 0/64 · CUDA ativo.",
            "SEC  Estação PC restrita a loopback.",
            "NEWS Tóquio — Bolsa fecha em alta após exportações."
        };
        private int _noticeIndex;

        private void AddNotice(string kind, string text)
        {
            CommandNotice notice = new CommandNotice(kind, text);
            _notices.Add(notice);
            while (_notices.Count > 9)
            {
                _notices.RemoveAt(0);
            }
            RepaintNotices();
            if (kind == "SEC" || kind == "UPD" || kind == "APP")
            {
                ShowToast(kind + "  " + text);
            }
        }

        private void RotateNotice()
        {
            if (_noticeIndex >= _noticeScript.Length)
            {
                _noticeIndex = 0;
            }
            string line = _noticeScript[_noticeIndex++];
            int split = line.IndexOf(' ');
            string kind = split > 0 ? line.Substring(0, split) : "SIS";
            string text = split > 0 ? line.Substring(split + 1) : line;
            AddNotice(kind, text);
        }

        private void RepaintNotices()
        {
            if (_noticeText.InvokeRequired)
            {
                _noticeText.BeginInvoke(new Action(RepaintNotices));
                return;
            }
            _noticeText.Clear();
            foreach (CommandNotice notice in _notices)
            {
                _noticeText.SelectionStart = _noticeText.TextLength;
                _noticeText.SelectionColor = HudTheme.Gold;
                _noticeText.AppendText(notice.At.ToString("HH:mm") + " [" + notice.Kind + "] ");
                _noticeText.SelectionColor = notice.Kind == "SEC" ? HudTheme.Red :
                                             notice.Kind == "NEWS" ? HudTheme.Cyan : HudTheme.Text;
                _noticeText.AppendText(notice.Text + Environment.NewLine);
            }
            _noticeText.SelectionStart = _noticeText.TextLength;
            _noticeText.ScrollToCaret();
        }

        private void ShowToast(string text)
        {
            _toastText.Text = text;
            PositionToast();
            _toast.Visible = true;
            _toast.BringToFront();
            _toastTimer.Stop();
            _toastTimer.Start();
        }

        private void PositionToast()
        {
            _toast.Location = new Point(Math.Max(10, ClientSize.Width - _toast.Width - 22),
                                        Math.Max(10, ClientSize.Height - 300));
        }

        // -------------------------------------------------------------
        // Ações dos serviços (reaproveita endpoints existentes)
        // -------------------------------------------------------------

        private async Task StartServiceAsync(string name)
        {
            if (string.IsNullOrEmpty(name)) { return; }
            await PostAsync("/cascade/start/" + name, "Serviço " + name + " iniciado pelo cascade.",
                            "Falha ao iniciar " + name + ": ");
        }

        private async Task StopServiceAsync(string name)
        {
            if (string.IsNullOrEmpty(name)) { return; }
            await PostAsync("/cascade/stop/" + name, "Serviço " + name + " encerrado (se gerenciado).",
                            "Falha ao parar " + name + ": ");
        }

        private async Task PostAsync(string path, string okMessage, string errorMessage)
        {
            try
            {
                StringContent content = new StringContent("", Encoding.UTF8, "application/json");
                HttpResponseMessage response = await _http.PostAsync(_config.BaseUrl + path, content);
                if (!response.IsSuccessStatusCode)
                {
                    throw new Exception("HTTP " + (int)response.StatusCode);
                }
                Append("SISTEMA", okMessage, HudTheme.Green);
                AddNotice("APP", okMessage);
                await RefreshStatusAsync();
            }
            catch (Exception ex)
            {
                Append("SISTEMA", errorMessage + ex.Message, HudTheme.Red);
            }
        }

        public async Task SetWakeAsync(bool start)
        {
            string path = start ? "/cascade/wake/start" : "/cascade/stop/wake";
            await PostAsync(path,
                start ? "Escuta ativada: diga “Ô Severino”." : "Escuta desligada.",
                "Falha na escuta: ");
        }

        private async Task LaunchOpencodeAsync()
        {
            try
            {
                StringContent content = new StringContent("", Encoding.UTF8, "application/json");
                HttpResponseMessage response = await _http.PostAsync(_config.BaseUrl + "/cascade/opencode", content);
                string json = await response.Content.ReadAsStringAsync();
                if (!response.IsSuccessStatusCode)
                {
                    throw new Exception(ExtractDetail(json));
                }
                Dictionary<string, object> data = _ser.Deserialize<Dictionary<string, object>>(json);
                string pid = data != null && data.ContainsKey("pid") ? Convert.ToString(data["pid"]) : "?";
                Append("SISTEMA", "OpenCode aberto · pid " + pid, HudTheme.Green);
            }
            catch (Exception ex)
            {
                Append("SISTEMA", "Falha ao abrir OpenCode: " + ex.Message, HudTheme.Red);
            }
        }

        private async Task StartPlantaoAsync()
        {
            try
            {
                StringContent empty = new StringContent("", Encoding.UTF8, "application/json");
                foreach (string name in new[] { "ollama", "assistant", "voice", "pc" })
                {
                    HttpResponseMessage response = await _http.PostAsync(
                        _config.BaseUrl + "/cascade/start/" + name, empty);
                    if (!response.IsSuccessStatusCode)
                    {
                        throw new Exception("cascade/start/" + name + " → " + (int)response.StatusCode);
                    }
                }
                Append("SISTEMA", "Plantão ativado pelo cascade. Aguardando a voz…", HudTheme.Green);
                await RefreshStatusAsync();
                return;
            }
            catch (Exception)
            {
                // Cascade fora do ar: última opção é disparar o start_always_on.cmd.
            }
            string command = Path.Combine(_config.CascadeDir, "start_always_on.cmd");
            if (!File.Exists(command))
            {
                Append("SISTEMA", "Não encontrei " + command, HudTheme.Red);
                return;
            }
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", "/c \"" + command + "\"")
                {
                    WindowStyle = ProcessWindowStyle.Hidden,
                    CreateNoWindow = true,
                    UseShellExecute = false,
                    WorkingDirectory = _config.CascadeDir
                };
                Process.Start(psi);
                Append("SISTEMA", "Plantão disparado via start_always_on.cmd.", HudTheme.Gold);
            }
            catch (Exception ex)
            {
                Append("SISTEMA", "Falha no plantão: " + ex.Message, HudTheme.Red);
            }
        }

        private void SendBriefingHotkey()
        {
            try
            {
                Activate();
                SendKeys.SendWait("^%e");
                Append("SISTEMA", "Briefing solicitado (Ctrl+Alt+E).", HudTheme.Gold);
            }
            catch (Exception ex)
            {
                Append("SISTEMA", "Não consegui disparar o briefing: " + ex.Message, HudTheme.Red);
            }
        }

        private void OpenBrowser(string path)
        {
            string url = _config.BaseUrl + path;
            try
            {
                Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
                Append("SISTEMA", "Aberto no navegador: " + url, HudTheme.Gold);
            }
            catch (Exception)
            {
                try
                {
                    Process.Start(url);
                    Append("SISTEMA", "Aberto no navegador: " + url, HudTheme.Gold);
                }
                catch (Exception ex)
                {
                    Append("SISTEMA", "Falha ao abrir " + url + ": " + ex.Message, HudTheme.Red);
                }
            }
        }

        private void OpenCompact()
        {
            SeverinoForm compact = new SeverinoForm(_config, _statusSink);
            compact.AllowClose = true;
            compact.Show();
        }

        private void OpenClassicHud()
        {
            SeverinoHudForm hud = new SeverinoHudForm(_config, _statusSink);
            hud.AllowClose = true;
            hud.Show();
        }

        // -------------------------------------------------------------
        // Chat
        // -------------------------------------------------------------

        private void InputKeyDown(object sender, KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Enter && !e.Shift)
            {
                e.SuppressKeyPress = true;
                SendFromKey();
            }
        }

        private async void SendFromKey()
        {
            await SendAsync();
        }

        private void Append(string who, string text, Color color)
        {
            if (_chat.InvokeRequired)
            {
                _chat.BeginInvoke(new Action(() => Append(who, text, color)));
                return;
            }
            _chat.SelectionStart = _chat.TextLength;
            _chat.SelectionColor = color;
            _chat.AppendText("[" + DateTime.Now.ToString("HH:mm") + "] " + who + " > ");
            _chat.SelectionColor = HudTheme.Text;
            _chat.AppendText(text + Environment.NewLine);
            _chat.SelectionStart = _chat.TextLength;
            _chat.ScrollToCaret();
        }

        private void ClearChat()
        {
            _chat.Clear();
            _history.Clear();
            _conversationId = Guid.NewGuid().ToString("N");
            _lastReply = "";
            Append("SISTEMA", "Canal limpo. Nova conversa iniciada.", HudTheme.Muted);
        }

        private void SetBusy(bool busy, string note)
        {
            _busy = busy;
            _input.Enabled = !busy;
            _voice.Enabled = !busy;
            _headerStatus.Text = busy ? (note ?? "TRABALHANDO…") : _baseStatus;
            _statusSink(busy ? "trabalhando" : _statusToken);
        }

        private async Task SendAsync()
        {
            string message = _input.Text.Trim();
            if (message.Length == 0 || _busy)
            {
                return;
            }
            _input.Clear();
            Append("VOCÊ", message, HudTheme.Text);
            SetBusy(true, "PROCESSANDO…");

            try
            {
                Dictionary<string, object> body = new Dictionary<string, object>
                {
                    { "message", message },
                    {
                        "user", new Dictionary<string, object>
                        {
                            { "id", "local" },
                            { "name", _config.UserName },
                            { "role", _config.UserRole },
                            { "permissions", new string[0] }
                        }
                    },
                    { "conversation_id", _conversationId },
                    { "history", _history.ToArray() },
                    { "voice", _voice.Checked }
                };
                StringContent content = new StringContent(_ser.Serialize(body), Encoding.UTF8, "application/json");
                HttpResponseMessage response = await _http.PostAsync(_config.BaseUrl + "/api/severino", content);
                string json = await response.Content.ReadAsStringAsync();
                if (!response.IsSuccessStatusCode)
                {
                    Append("S.E.V.E.R.I.N.O.", "Não consegui responder: " + ExtractDetail(json), HudTheme.Red);
                }
                else
                {
                    Dictionary<string, object> data = _ser.Deserialize<Dictionary<string, object>>(json);
                    string reply = data != null && data.ContainsKey("reply") ? Convert.ToString(data["reply"]) : "";
                    if (string.IsNullOrWhiteSpace(reply))
                    {
                        reply = "(resposta vazia)";
                    }
                    _lastReply = reply;
                    Append("S.E.V.E.R.I.N.O.", reply, HudTheme.Cyan);
                    if (data != null && data.ContainsKey("conversation_id"))
                    {
                        _conversationId = Convert.ToString(data["conversation_id"]);
                    }
                    if (data != null && data.ContainsKey("agente"))
                    {
                        Dictionary<string, object> agent = data["agente"] as Dictionary<string, object>;
                        if (agent != null && agent.ContainsKey("id"))
                        {
                            Append("AGENTE", Convert.ToString(agent["id"]), HudTheme.Muted);
                        }
                    }
                    if (_voice.Checked && data != null && data.ContainsKey("voice"))
                    {
                        Dictionary<string, object> voice = data["voice"] as Dictionary<string, object>;
                        if (voice != null && IsTrue(GetValue(voice, "available")) && voice.ContainsKey("audio_base64"))
                        {
                            byte[] audio = Convert.FromBase64String(Convert.ToString(voice["audio_base64"]));
                            await Task.Run(() => PlayWav(audio));
                        }
                        else if (voice != null && voice.ContainsKey("motivo"))
                        {
                            Append("SISTEMA", "Voz: " + Convert.ToString(voice["motivo"]), HudTheme.Muted);
                        }
                    }
                }
                _history.Add(new ChatMessage { Role = "user", Content = message });
                _history.Add(new ChatMessage { Role = "assistant", Content = _lastReply });
                while (_history.Count > 10)
                {
                    _history.RemoveAt(0);
                }
            }
            catch (Exception ex)
            {
                Append("SISTEMA", "Falha ao falar com o cascade: " + ex.Message, HudTheme.Red);
            }
            finally
            {
                SetBusy(false, null);
            }
        }

        public async Task SpeakLastAsync()
        {
            string text = string.IsNullOrWhiteSpace(_lastReply) ? "Tô na área, chefia." : _lastReply;
            try
            {
                Dictionary<string, object> body = new Dictionary<string, object> { { "text", text } };
                StringContent content = new StringContent(_ser.Serialize(body), Encoding.UTF8, "application/json");
                HttpResponseMessage response = await _http.PostAsync(_config.BaseUrl + "/voice/speak", content);
                if (!response.IsSuccessStatusCode)
                {
                    Append("SISTEMA", "Voz indisponível (" + (int)response.StatusCode + ").", HudTheme.Red);
                    return;
                }
                byte[] audio = await response.Content.ReadAsByteArrayAsync();
                await Task.Run(() => PlayWav(audio));
            }
            catch (Exception ex)
            {
                Append("SISTEMA", "Falha ao ouvir: " + ex.Message, HudTheme.Red);
            }
        }

        private string ExtractDetail(string json)
        {
            try
            {
                Dictionary<string, object> data = _ser.Deserialize<Dictionary<string, object>>(json);
                if (data != null && data.ContainsKey("detail"))
                {
                    return Convert.ToString(data["detail"]);
                }
            }
            catch (Exception)
            {
                // Não era JSON: devolve um trecho do corpo.
            }
            return json.Length > 160 ? json.Substring(0, 160) + "…" : json;
        }

        private static void PlayWav(byte[] bytes)
        {
            using (MemoryStream stream = new MemoryStream(bytes))
            using (SoundPlayer player = new SoundPlayer(stream))
            {
                player.Load();
                player.PlaySync();
            }
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Escape)
            {
                Hide();
            }
            base.OnKeyDown(e);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (!AllowClose && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                Hide();
            }
            base.OnFormClosing(e);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                if (_poll != null) { _poll.Dispose(); }
                if (_pulse != null) { _pulse.Dispose(); }
                if (_weatherTimer != null) { _weatherTimer.Dispose(); }
                if (_noticeTimer != null) { _noticeTimer.Dispose(); }
                if (_toastTimer != null) { _toastTimer.Dispose(); }
                if (_http != null) { _http.Dispose(); }
                if (_weatherHttp != null) { _weatherHttp.Dispose(); }
            }
            base.Dispose(disposing);
        }
    }

    // ---------------------------------------------------------------------
    // Elementos gráficos
    // ---------------------------------------------------------------------

    internal sealed class CommandRail : Panel
    {
        internal CommandRail()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            Rectangle r = ClientRectangle;
            HudTheme.Frame(g, new Rectangle(r.X, r.Y, r.Width - 1, r.Height - 1), HudTheme.CyanDim);
            using (Pen line = new Pen(Color.FromArgb(20, 58, 82)))
            {
                g.DrawLine(line, 12, 402, r.Width - 12, 402);
            }
        }
    }

    internal sealed class CommandStage : Panel
    {
        internal CommandStage()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            Rectangle r = ClientRectangle;
            using (Pen line = new Pen(HudTheme.Line))
            {
                g.DrawLine(line, 0, 0, r.Width, 0);
            }
        }
    }

    internal sealed class CommandFeed : Panel
    {
        internal CommandFeed()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            Rectangle r = ClientRectangle;
            HudTheme.Frame(g, new Rectangle(r.X, r.Y, r.Width - 1, r.Height - 1), HudTheme.Gold);
        }
    }

    // Painel biométrico inspirado em G.U.A.R.D / dossiês dos vídeos.
    internal sealed class CommandGuard : Panel
    {
        internal int Phase;

        internal CommandGuard()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            Rectangle r = ClientRectangle;
            HudTheme.Frame(g, r, HudTheme.Green);

            using (Brush title = new SolidBrush(HudTheme.Cyan))
            using (Font font = new Font("Consolas", 10f, FontStyle.Bold))
            {
                g.DrawString("G.U.A.R.D", font, title, 14, 10);
            }
            using (Brush muted = new SolidBrush(HudTheme.Muted))
            using (Font small = new Font("Consolas", 7.5f))
            {
                g.DrawString("STATUS MONITOR · CRACHÁ LOCAL", small, muted, 14, 28);
                g.DrawString("OPERADOR: " + "LOCAL", small, muted, 14, 118);
            }

            int cx = r.Width - 52;
            int cy = 72;
            using (Pen ring = new Pen(HudTheme.CyanDim, 2f))
            using (Pen scan = new Pen(HudTheme.Green, 2f))
            {
                g.DrawEllipse(ring, cx - 30, cy - 30, 60, 60);
                g.DrawEllipse(ring, cx - 20, cy - 20, 40, 40);
                float angle = (Phase * 9f) % 360f;
                double rad = angle * Math.PI / 180.0;
                int px = cx + (int)(26 * Math.Cos(rad));
                int py = cy + (int)(26 * Math.Sin(rad));
                g.DrawLine(scan, cx, cy, px, py);
            }
            using (Brush ok = new SolidBrush(HudTheme.Green))
            using (Brush gold = new SolidBrush(HudTheme.Gold))
            using (Font small = new Font("Consolas", 8f, FontStyle.Bold))
            {
                g.DrawString("ACESSO AUTORIZADO", small, ok, 14, 62);
                g.DrawString("SCANNING " + (Phase % 8 + 1) + "/8", small, gold, 14, 82);
            }
            using (Pen bar = new Pen(HudTheme.Line))
            using (Pen fill = new Pen(HudTheme.Green))
            {
                g.DrawRectangle(bar, 14, 102, 170, 6);
                g.DrawLine(fill, 14, 105, 14 + (170 * (Phase % 8 + 1) / 8), 105);
            }
        }
    }
}
