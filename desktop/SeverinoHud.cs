// S.E.V.E.R.I.N.O. — HUD nativo (estilo ponte de comando).
// Compilado junto com SeverinoTray.cs pelo SeverinoTray.ps1 (Add-Type em
// memória). Não cria rotas, tabelas, schemas nem serviços novos: apenas chama
// o cascade local e abre apps que já existem no computador.

namespace SeverinoDesktop
{
    using System;
    using System.Collections.Generic;
    using System.Diagnostics;
    using System.Drawing;
    using System.Drawing.Drawing2D;
    using System.IO;
    using System.Media;
    using System.Net.Http;
    using System.Text;
    using System.Threading.Tasks;
    using System.Web.Script.Serialization;
    using System.Windows.Forms;

    public static class HudProgram
    {
        [STAThread]
        public static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool compact = false;
            bool classic = false;
            bool trayOnly = string.Equals(
                Environment.GetEnvironmentVariable("SEVERINO_TRAY_ONLY"),
                "1", StringComparison.Ordinal);
            foreach (string arg in Environment.GetCommandLineArgs())
            {
                if (arg == null)
                {
                    continue;
                }
                if (arg.Equals("--tray-only", StringComparison.OrdinalIgnoreCase) ||
                    arg.Equals("-TrayOnly", StringComparison.OrdinalIgnoreCase))
                {
                    trayOnly = true;
                }
                else if (arg.Equals("--compact", StringComparison.OrdinalIgnoreCase) ||
                    arg.Equals("-Compact", StringComparison.OrdinalIgnoreCase))
                {
                    compact = true;
                }
                else if (arg.Equals("--classic", StringComparison.OrdinalIgnoreCase) ||
                         arg.Equals("-Classic", StringComparison.OrdinalIgnoreCase) ||
                         arg.Equals("--hud", StringComparison.OrdinalIgnoreCase) ||
                         arg.Equals("-Hud", StringComparison.OrdinalIgnoreCase))
                {
                    classic = true;
                }
            }

            // Startup: só bandeja. A janela visual canônica é a HUD v2 (PySide).
            if (trayOnly)
            {
                Environment.SetEnvironmentVariable("SEVERINO_TRAY_ONLY", "1");
                Application.Run(new TrayContext());
            }
            else if (compact)
            {
                Application.Run(new TrayContext());
            }
            else if (classic)
            {
                Application.Run(new HudContext());
            }
            else
            {
                Application.Run(new CommandContext());
            }
        }
    }

    // ---------------------------------------------------------------------
    // Tema
    // ---------------------------------------------------------------------

    internal static class HudTheme
    {
        internal static readonly Color Bg = Color.FromArgb(0x05, 0x0A, 0x12);
        internal static readonly Color PanelA = Color.FromArgb(0x09, 0x16, 0x24);
        internal static readonly Color PanelB = Color.FromArgb(0x0C, 0x1D, 0x2E);
        internal static readonly Color Line = Color.FromArgb(0x1E, 0x3A, 0x52);
        internal static readonly Color Cyan = Color.FromArgb(0x39, 0xD5, 0xFF);
        internal static readonly Color CyanDim = Color.FromArgb(0x1B, 0x6C, 0x86);
        internal static readonly Color Gold = Color.FromArgb(0xE8, 0xBE, 0x72);
        internal static readonly Color Green = Color.FromArgb(0x66, 0xE0, 0xA8);
        internal static readonly Color Red = Color.FromArgb(0xFF, 0x6B, 0x6B);
        internal static readonly Color Text = Color.FromArgb(0xDC, 0xEA, 0xF5);
        internal static readonly Color Muted = Color.FromArgb(0x78, 0x93, 0xA8);

        internal static readonly Font Mono = new Font("Consolas", 9f, FontStyle.Bold);
        internal static readonly Font MonoSmall = new Font("Consolas", 8f);
        internal static readonly Font Body = new Font("Segoe UI", 10f);
        internal static readonly Font Title = new Font("Segoe UI", 15f, FontStyle.Bold);

        internal static GraphicsPath Angular(Rectangle r, int cut)
        {
            GraphicsPath path = new GraphicsPath();
            path.AddLine(r.Left + cut, r.Top, r.Right - cut, r.Top);
            path.AddLine(r.Right, r.Top + cut, r.Right, r.Bottom - cut);
            path.AddLine(r.Right - cut, r.Bottom, r.Left + cut, r.Bottom);
            path.AddLine(r.Left, r.Bottom - cut, r.Left, r.Top + cut);
            path.CloseFigure();
            return path;
        }

        internal static void Frame(Graphics g, Rectangle r, Color accent)
        {
            using (GraphicsPath path = Angular(r, 14))
            using (LinearGradientBrush brush = new LinearGradientBrush(
                r, PanelA, PanelB, LinearGradientMode.ForwardDiagonal))
            {
                g.FillPath(brush, path);
                using (Pen pen = new Pen(Line))
                {
                    g.DrawPath(pen, path);
                }
            }

            using (Pen pen = new Pen(accent))
            {
                g.DrawLine(pen, r.Left + 16, r.Top, r.Left + 76, r.Top);
                g.DrawLine(pen, r.Right - 76, r.Bottom, r.Right - 16, r.Bottom);
            }
        }
    }

    // ---------------------------------------------------------------------
    // Bandeja + contextos (HUD é a janela principal; compacta continua disponível)
    // ---------------------------------------------------------------------

    public sealed class HudContext : ApplicationContext
    {
        private readonly AppConfig _config;
        private readonly NotifyIcon _tray;
        private readonly SeverinoHudForm _hud;
        private SeverinoForm _compact;

        public HudContext()
        {
            _config = AppConfig.Load();
            _hud = new SeverinoHudForm(_config, SetTrayText);

            _tray = new NotifyIcon
            {
                Icon = LoadIcon(),
                Visible = true,
                Text = "S.E.V.E.R.I.N.O. — HUD iniciando"
            };
            _tray.DoubleClick += (sender, args) => ShowHud();

            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("Abrir painel HUD", null, (sender, args) => ShowHud());
            menu.Items.Add("Janela compacta", null, (sender, args) => ShowCompact());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Ouvir última resposta", null, async (sender, args) => await _hud.SpeakLastAsync());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Escutar “Ô Severino”", null, async (sender, args) => await _hud.SetWakeAsync(true));
            menu.Items.Add("Parar escuta", null, async (sender, args) => await _hud.SetWakeAsync(false));
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Sair", null, (sender, args) => ExitApp());
            _tray.ContextMenuStrip = menu;

            ShowHud();
        }

        public void SetTrayText(string status)
        {
            _tray.Text = "S.E.V.E.R.I.N.O. — " + status;
        }

        private void ShowHud()
        {
            _hud.Show();
            _hud.WindowState = FormWindowState.Normal;
            _hud.BringToFront();
            _hud.Activate();
        }

        private void ShowCompact()
        {
            if (_compact == null || _compact.IsDisposed)
            {
                _compact = new SeverinoForm(_config, SetTrayText);
            }
            _compact.Show();
            _compact.BringToFront();
            _compact.Activate();
        }

        private void ExitApp()
        {
            _hud.AllowClose = true;
            _hud.Close();
            if (_compact != null && !_compact.IsDisposed)
            {
                _compact.AllowClose = true;
                _compact.Close();
            }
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
                // Ícone ausente: usa o padrão do Windows.
            }
            return SystemIcons.Application;
        }
    }

    // ---------------------------------------------------------------------
    // Cartão de aplicativo
    // ---------------------------------------------------------------------

    internal sealed class HudCard : Panel
    {
        private string _title = "";
        private string _subtitle = "";
        private string _glyph = "◇";
        private Color _accent = HudTheme.Cyan;
        private string _status = "AGUARDANDO";
        private bool _statusOk;
        private bool _owned;

        internal HudCard()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
            BackColor = HudTheme.PanelA;
        }

        internal string CardTitle
        {
            get { return _title; }
            set { _title = value ?? ""; Invalidate(); }
        }

        internal string CardSubtitle
        {
            get { return _subtitle; }
            set { _subtitle = value ?? ""; Invalidate(); }
        }

        internal string CardGlyph
        {
            get { return _glyph; }
            set { _glyph = value ?? "◇"; Invalidate(); }
        }

        internal Color CardAccent
        {
            get { return _accent; }
            set { _accent = value; Invalidate(); }
        }

        internal void SetStatus(string text, bool ok, bool owned)
        {
            _status = text ?? "";
            _statusOk = ok;
            _owned = owned;
            Invalidate();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            Rectangle r = ClientRectangle;
            HudTheme.Frame(g, r, _accent);

            using (Pen ring = new Pen(_accent))
            using (Font glyphFont = new Font("Consolas", 15f, FontStyle.Bold))
            using (StringFormat center = new StringFormat())
            using (Brush glyphBrush = new SolidBrush(_accent))
            {
                center.Alignment = StringAlignment.Center;
                center.LineAlignment = StringAlignment.Center;
                g.DrawEllipse(ring, new Rectangle(14, 12, 36, 36));
                g.DrawString(_glyph, glyphFont, glyphBrush,
                    new Rectangle(14, 12, 36, 36), center);
            }

            using (Brush titleBrush = new SolidBrush(HudTheme.Text))
            using (Brush mutedBrush = new SolidBrush(HudTheme.Muted))
            using (Font titleFont = new Font("Segoe UI", 12f, FontStyle.Bold))
            {
                g.DrawString(_title, titleFont, titleBrush, 60f, 12f);
                g.DrawString(_subtitle, HudTheme.MonoSmall, mutedBrush, 60f, 33f);
            }

            Color dotColor = _statusOk ? (_owned ? HudTheme.Gold : HudTheme.Green) : HudTheme.Red;
            using (Brush dot = new SolidBrush(dotColor))
            {
                if (_statusOk)
                {
                    using (Brush halo = new SolidBrush(Color.FromArgb(45, dotColor)))
                    {
                        g.FillEllipse(halo, r.Width - 29, 14, 18, 18);
                    }
                }
                g.FillEllipse(dot, r.Width - 24, 19, 8, 8);
            }

            using (Brush statusBrush = new SolidBrush(dotColor))
            {
                g.DrawString(_status, HudTheme.MonoSmall, statusBrush, 60f, 54f);
            }

            using (Pen divider = new Pen(HudTheme.Line))
            {
                g.DrawLine(divider, 14, r.Height - 44, r.Width - 14, r.Height - 44);
            }
        }
    }

    internal sealed class HudApp
    {
        internal string Id;
        internal string ServiceKey;
        internal string Title;
        internal string Subtitle;
        internal string Glyph;
        internal Color Accent;

        internal HudApp(string id, string service, string title, string subtitle, string glyph, Color accent)
        {
            Id = id;
            ServiceKey = service;
            Title = title;
            Subtitle = subtitle;
            Glyph = glyph;
            Accent = accent;
        }
    }

    // ---------------------------------------------------------------------
    // Painel principal
    // ---------------------------------------------------------------------

    public sealed class SeverinoHudForm : Form
    {
        private readonly AppConfig _config;
        private readonly Action<string> _statusSink;
        private readonly HttpClient _http;
        private readonly JavaScriptSerializer _ser = new JavaScriptSerializer();
        private readonly List<ChatMessage> _history = new List<ChatMessage>();
        private readonly List<HudApp> _apps = new List<HudApp>();
        private readonly Dictionary<string, HudCard> _cards = new Dictionary<string, HudCard>();
        private readonly Panel _stage;
        private readonly Panel _rail;
        private readonly Panel _services;
        private readonly Label _vram;
        private readonly Label _headerStatus;
        private readonly Label _clock;
        private readonly Label _note;
        private readonly RichTextBox _chat;
        private readonly TextBox _input;
        private readonly CheckBox _voice;
        private readonly Timer _poll;
        private readonly Timer _pulse;

        private string _conversationId = Guid.NewGuid().ToString("N");
        private string _lastReply = "";
        private string _baseStatus = "INICIANDO…";
        private string _statusToken = "iniciando";
        private bool _busy;
        private bool _cascadeUp;
        private int _phase;

        public bool AllowClose { get; set; }

        public SeverinoHudForm(AppConfig config, Action<string> statusSink)
        {
            _config = config;
            _statusSink = statusSink;
            _http = new HttpClient { Timeout = TimeSpan.FromSeconds(180) };

            Text = "S.E.V.E.R.I.N.O. — painel de comando";
            Size = new Size(1600, 900);
            MinimumSize = new Size(1200, 820);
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
                // Sem ícone na janela também é aceitável.
            }

            DefineApps();

            TableLayoutPanel root = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 2,
                BackColor = HudTheme.Bg,
                Padding = new Padding(18, 14, 18, 14)
            };
            root.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 300f));
            root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 142f));
            Controls.Add(root);

            Panel header = new HudHeader
            {
                Dock = DockStyle.Top,
                Height = 92,
                BackColor = HudTheme.PanelA
            };
            Label title = new Label
            {
                Text = "S.E.V.E.R.I.N.O.",
                Location = new Point(26, 12),
                Size = new Size(560, 40),
                Font = new Font("Segoe UI", 25f, FontStyle.Bold),
                ForeColor = HudTheme.Cyan,
                BackColor = Color.Transparent
            };
            Label subtitle = new Label
            {
                Text = "SISTEMA · EMPRESARIAL · VIRTUAL · ESTRATÉGICO · ROTEIRIZADO · INTELIGENTE · NEGOCIAL · OPERACIONAL",
                Location = new Point(28, 54),
                Size = new Size(900, 18),
                Font = new Font("Consolas", 8f),
                ForeColor = HudTheme.Muted,
                BackColor = Color.Transparent
            };
            _headerStatus = new Label
            {
                Text = _baseStatus,
                Location = new Point(0, 20),
                Size = new Size(330, 24),
                Font = HudTheme.Mono,
                ForeColor = HudTheme.Gold,
                BackColor = Color.Transparent,
                TextAlign = ContentAlignment.MiddleRight,
                Anchor = AnchorStyles.Top | AnchorStyles.Right
            };
            _clock = new Label
            {
                Text = DateTime.Now.ToString("HH:mm:ss"),
                Location = new Point(0, 50),
                Size = new Size(330, 20),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Muted,
                BackColor = Color.Transparent,
                TextAlign = ContentAlignment.MiddleRight,
                Anchor = AnchorStyles.Top | AnchorStyles.Right
            };
            header.Controls.Add(title);
            header.Controls.Add(subtitle);
            header.Controls.Add(_headerStatus);
            header.Controls.Add(_clock);

            _rail = new HudRail { BackColor = HudTheme.PanelA };
            _rail.Dock = DockStyle.Fill;
            _rail.Padding = new Padding(12, 14, 12, 12);
            root.Controls.Add(_rail, 0, 0);

            Label railTitle = new Label
            {
                Text = "TELEMETRIA / SISTEMA",
                Location = new Point(14, 12),
                Size = new Size(270, 22),
                Font = HudTheme.Mono,
                ForeColor = HudTheme.Cyan,
                BackColor = Color.Transparent
            };
            _services = new Panel
            {
                Location = new Point(14, 44),
                Size = new Size(270, 300),
                BackColor = Color.Transparent
            };
            _vram = new Label
            {
                Location = new Point(14, 352),
                Size = new Size(270, 40),
                Font = HudTheme.MonoSmall,
                ForeColor = HudTheme.Muted,
                BackColor = Color.Transparent
            };
            _note = new Label
            {
                Location = new Point(14, 400),
                Size = new Size(270, 90),
                Font = new Font("Segoe UI", 9f),
                ForeColor = HudTheme.Text,
                BackColor = Color.Transparent
            };
            _rail.Controls.Add(railTitle);
            _rail.Controls.Add(_services);
            _rail.Controls.Add(_vram);
            _rail.Controls.Add(_note);

            Button briefing = MakeAction("BRIEFING  Ctrl+Alt+E", 14, 500, 270);
            Button hear = MakeAction("OUvir última resposta", 14, 534, 270);
            Button wake = MakeAction("Escutar “Ô Severino”", 14, 568, 270);
            Button plantao = MakeAction("PLANTÃO  iniciar serviços", 14, 602, 270);
            briefing.Click += (sender, args) => SendBriefingHotkey();
            hear.Click += async (sender, args) => await SpeakLastAsync();
            wake.Click += async (sender, args) => await SetWakeAsync(true);
            plantao.Click += async (sender, args) => await StartPlantaoAsync();
            _rail.Controls.Add(briefing);
            _rail.Controls.Add(hear);
            _rail.Controls.Add(wake);
            _rail.Controls.Add(plantao);

            _stage = new HudStage { BackColor = Color.Transparent };
            _stage.Dock = DockStyle.Fill;
            _stage.Paint += StagePaint;
            root.Controls.Add(_stage, 1, 0);

            Panel footer = new HudFooter { Dock = DockStyle.Fill, BackColor = HudTheme.PanelA };
            root.Controls.Add(footer, 0, 1);
            root.SetColumnSpan(footer, 2);

            _chat = new RichTextBox
            {
                Location = new Point(18, 14),
                Size = new Size(1180, 58),
                ReadOnly = true,
                BackColor = HudTheme.Bg,
                ForeColor = HudTheme.Text,
                BorderStyle = BorderStyle.None,
                Font = new Font("Segoe UI", 9f),
                Padding = new Padding(6, 6, 6, 6)
            };
            _input = new TextBox
            {
                Location = new Point(18, 80),
                Size = new Size(1030, 46),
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
                Location = new Point(1060, 88),
                Size = new Size(70, 26),
                ForeColor = HudTheme.Gold,
                Checked = true
            };
            Button send = MakeAction("ENVIAR", 1134, 82, 120);
            send.Click += async (sender, args) => await SendAsync();
            Button clear = MakeAction("LIMPAR", 1260, 82, 110);
            clear.Click += (sender, args) => ClearChat();
            Button compact = MakeAction("COMPACTA", 1376, 82, 150);
            compact.Click += (sender, args) => OpenCompact();
            footer.Controls.Add(_chat);
            footer.Controls.Add(_input);
            footer.Controls.Add(_voice);
            footer.Controls.Add(send);
            footer.Controls.Add(clear);
            footer.Controls.Add(compact);

            Controls.Add(header);

            Resize += (sender, args) => LayoutCards();
            Shown += async (sender, args) =>
            {
                Append("SISTEMA", "Painel de comando online. Todos os apps locais nesta tela.", HudTheme.Muted);
                LayoutCards();
                await RefreshStatusAsync();
                _poll.Start();
            };

            _poll = new Timer { Interval = Math.Max(5, config.PollSeconds) * 1000 };
            _poll.Tick += async (sender, args) => await RefreshStatusAsync();
            _pulse = new Timer { Interval = 120 };
            _pulse.Tick += (sender, args) =>
            {
                _phase++;
                _headerStatus.ForeColor = _phase % 10 < 5 ? HudTheme.Gold : HudTheme.Cyan;
                _stage.Invalidate();
            };
            _pulse.Start();
        }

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

        private void LayoutCards()
        {
            _stage.Controls.Clear();
            _cards.Clear();

            int availableWidth = Math.Max(320, _stage.ClientSize.Width - 32);
            int availableHeight = Math.Max(240, _stage.ClientSize.Height - 32);
            int cols = availableWidth >= 1120 ? 5 : (availableWidth >= 840 ? 4 : 3);
            int rows = (int)Math.Ceiling((double)_apps.Count / cols);
            int gap = 14;
            int cardWidth = Math.Max(180, (availableWidth - gap * (cols - 1)) / cols);
            int cardHeight = Math.Max(126, (availableHeight - gap * (rows - 1)) / rows);

            for (int i = 0; i < _apps.Count; i++)
            {
                HudApp app = _apps[i];
                HudCard card = new HudCard
                {
                    CardTitle = app.Title,
                    CardSubtitle = app.Subtitle,
                    CardGlyph = app.Glyph,
                    CardAccent = app.Accent,
                    Location = new Point(16 + (i % cols) * (cardWidth + gap),
                                         16 + (i / cols) * (cardHeight + gap)),
                    Size = new Size(cardWidth, cardHeight),
                    Anchor = AnchorStyles.Top | AnchorStyles.Left
                };
                AddCardActions(card, app);
                _stage.Controls.Add(card);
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
                Location = new Point(12 + index * 84, card.Height - 34),
                Size = new Size(78, 24),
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
                    string label = healthy
                        ? (owned ? "ATIVO · " + mode.ToUpperInvariant() : "ATIVO")
                        : "OFFLINE";
                    card.SetStatus(label, healthy, owned);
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
                _note.Text = "Somente loopback para a estação PC. Nenhuma ação de escrita sem crachá.";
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
                _note.Text = "Cascade fora do ar. O botão PLANTÃO tenta levantar os serviços.";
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
                    _vram.Text = string.Format("VRAM  {0}\n{1} MB livres / {2} MB",
                        gpu, free, total);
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
                    Location = new Point(0, i * 30),
                    Size = new Size(270, 24),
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
            if (value == null)
            {
                return false;
            }
            if (value is bool)
            {
                return (bool)value;
            }
            string text = Convert.ToString(value).Trim().ToLowerInvariant();
            return text == "true" || text == "1";
        }

        private async Task StartServiceAsync(string name)
        {
            if (string.IsNullOrEmpty(name))
            {
                return;
            }
            await PostAsync("/cascade/start/" + name, "Serviço " + name + " iniciado pelo cascade.",
                "Falha ao iniciar " + name + ": ");
        }

        private async Task StopServiceAsync(string name)
        {
            if (string.IsNullOrEmpty(name))
            {
                return;
            }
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
                    string reply = data != null && data.ContainsKey("reply")
                        ? Convert.ToString(data["reply"]) : "";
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
                        if (voice != null && voice.ContainsKey("available") && IsTrue(voice["available"]) &&
                            voice.ContainsKey("audio_base64"))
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
    }

    internal sealed class HudHeader : Panel
    {
        internal HudHeader()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            Rectangle r = ClientRectangle;
            using (LinearGradientBrush brush = new LinearGradientBrush(
                r, HudTheme.PanelB, HudTheme.PanelA, LinearGradientMode.Horizontal))
            {
                g.FillRectangle(brush, r);
            }
            using (Pen line = new Pen(HudTheme.Cyan))
            {
                g.DrawLine(line, 0, r.Bottom - 2, r.Width, r.Bottom - 2);
                g.DrawLine(line, 18, 10, 18, 36);
                g.DrawLine(line, 18, 10, 48, 10);
                g.DrawLine(line, r.Width - 18, r.Bottom - 12, r.Width - 18, r.Bottom - 38);
                g.DrawLine(line, r.Width - 18, r.Bottom - 12, r.Width - 48, r.Bottom - 12);
            }
        }
    }

    internal sealed class HudRail : Panel
    {
        internal HudRail()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Rectangle r = ClientRectangle;
            HudTheme.Frame(e.Graphics, r, HudTheme.Gold);
        }
    }

    internal sealed class HudStage : Panel
    {
        internal HudStage()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }
    }

    internal sealed class HudFooter : Panel
    {
        internal HudFooter()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Rectangle r = ClientRectangle;
            HudTheme.Frame(e.Graphics, r, HudTheme.Cyan);
        }
    }
}
