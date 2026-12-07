// S.E.V.E.R.I.N.O. — interface desktop (bandeja + janela), C# / WinForms.
// Fala apenas com o cascade local em http://127.0.0.1:8080. Nenhuma rota,
// tabela, schema ou arquivo do sistema principal é alterado por este app.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Media;
using System.Net.Http;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace SeverinoDesktop
{
    public static class Program
    {
        [STAThread]
        public static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new TrayContext());
        }
    }

    public sealed class AppConfig
    {
        public string BaseUrl = "http://127.0.0.1:8080";
        public string UserName = "Operador local";
        public string UserRole = "user";
        public int PollSeconds = 20;
        public string CascadeDir = @"C:\empresa\03-SERVICOS\cascade";
        public string CityName = "Petrópolis, RJ";
        public double Latitude = -22.505;
        public double Longitude = -43.17861;

        public static AppConfig Load()
        {
            var cfg = new AppConfig();
            try
            {
                string path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "config.json");
                if (!File.Exists(path))
                {
                    return cfg;
                }

                var ser = new JavaScriptSerializer();
                var dict = ser.Deserialize<Dictionary<string, object>>(File.ReadAllText(path, Encoding.UTF8));
                if (dict == null)
                {
                    return cfg;
                }

                object value;
                if (dict.TryGetValue("BaseUrl", out value) && value != null)
                {
                    cfg.BaseUrl = Convert.ToString(value).Trim().TrimEnd('/');
                }
                if (dict.TryGetValue("UserName", out value) && value != null)
                {
                    cfg.UserName = Convert.ToString(value);
                }
                if (dict.TryGetValue("UserRole", out value) && value != null)
                {
                    cfg.UserRole = Convert.ToString(value);
                }
                if (dict.TryGetValue("PollSeconds", out value) && value != null)
                {
                    int seconds;
                    if (int.TryParse(Convert.ToString(value), out seconds) && seconds >= 5)
                    {
                        cfg.PollSeconds = seconds;
                    }
                }
                if (dict.TryGetValue("CascadeDir", out value) && value != null)
                {
                    cfg.CascadeDir = Convert.ToString(value);
                }
                if (dict.TryGetValue("CityName", out value) && value != null)
                {
                    cfg.CityName = Convert.ToString(value);
                }
                if (dict.TryGetValue("Latitude", out value) && value != null)
                {
                    double lat;
                    if (double.TryParse(Convert.ToString(value), NumberStyles.Float,
                                        CultureInfo.InvariantCulture, out lat) && lat >= -90 && lat <= 90)
                    {
                        cfg.Latitude = lat;
                    }
                }
                if (dict.TryGetValue("Longitude", out value) && value != null)
                {
                    double lon;
                    if (double.TryParse(Convert.ToString(value), NumberStyles.Float,
                                        CultureInfo.InvariantCulture, out lon) && lon >= -180 && lon <= 180)
                    {
                        cfg.Longitude = lon;
                    }
                }
            }
            catch (Exception)
            {
                // Config inválida não impede a abertura: usa os padrões.
            }

            return cfg;
        }
    }

    public sealed class ChatMessage
    {
        public string Role { get; set; }
        public string Content { get; set; }
    }

    public sealed class TrayContext : ApplicationContext
    {
        private readonly NotifyIcon _tray;
        private readonly SeverinoForm _form;
        private readonly bool _trayOnly;

        public TrayContext()
        {
            _trayOnly = string.Equals(
                Environment.GetEnvironmentVariable("SEVERINO_TRAY_ONLY"),
                "1", StringComparison.Ordinal);
            AppConfig config = AppConfig.Load();
            _form = new SeverinoForm(config, SetTrayText);

            _tray = new NotifyIcon
            {
                Icon = LoadIcon(),
                Visible = true,
                Text = "S.E.V.E.R.I.N.O. — iniciando"
            };
            _tray.DoubleClick += (sender, args) => ToggleWindow();

            var menu = new ContextMenuStrip();
            menu.Items.Add(_trayOnly ? "Abrir HUD" : "Abrir janela",
                           null, (sender, args) => ShowWindow());
            menu.Items.Add("Ouvir última resposta", null, async (sender, args) => await _form.SpeakLastAsync());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Escutar “Ô Severino”", null, async (sender, args) => await _form.SetWakeAsync(true));
            menu.Items.Add("Parar escuta", null, async (sender, args) => await _form.SetWakeAsync(false));
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Sair", null, (sender, args) => ExitApp());
            _tray.ContextMenuStrip = menu;

            // No boot só o ícone aparece; a janela canônica é a HUD v2.
            if (!_trayOnly)
            {
                ShowWindow();
            }
        }

        public void SetTrayText(string status)
        {
            _tray.Text = "S.E.V.E.R.I.N.O. — " + status;
        }

        private void ShowWindow()
        {
            if (_trayOnly)
            {
                LaunchHud();
                return;
            }
            _form.Show();
            _form.WindowState = FormWindowState.Normal;
            _form.BringToFront();
            _form.Activate();
        }

        private static void LaunchHud()
        {
            try
            {
                // Caminho absoluto estável desta máquina; a trava da HUD evita duplicata.
                string root = @"C:\empresa\03-SERVICOS\severino-suite\hud";
                string script = Path.Combine(root, "main.py");
                string python = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "Programs", "Python", "Python39", "pythonw.exe");
                if (!File.Exists(python))
                {
                    python = "pythonw.exe";
                }
                Process.Start(new ProcessStartInfo
                {
                    FileName = python,
                    Arguments = "\"" + script + "\"",
                    WorkingDirectory = root,
                    UseShellExecute = false,
                    CreateNoWindow = true
                });
            }
            catch (Exception exc)
            {
                MessageBox.Show("Não foi possível abrir a HUD: " + exc.Message,
                                "S.E.V.E.R.I.N.O.", MessageBoxButtons.OK,
                                MessageBoxIcon.Warning);
            }
        }

        private void ToggleWindow()
        {
            if (_trayOnly)
            {
                LaunchHud();
                return;
            }
            if (_form.Visible)
            {
                _form.Hide();
            }
            else
            {
                ShowWindow();
            }
        }

        private void ExitApp()
        {
            _form.AllowClose = true;
            _form.Close();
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

    public sealed class SeverinoForm : Form
    {
        private static readonly Color Abyss = Color.FromArgb(0x24, 0x24, 0x1F);
        private static readonly Color Surface = Color.FromArgb(0x2F, 0x2F, 0x2B);
        private static readonly Color Olive = Color.FromArgb(0x53, 0x53, 0x4A);
        private static readonly Color OliveLight = Color.FromArgb(0x6C, 0x6C, 0x60);
        private static readonly Color Gold = Color.FromArgb(0xDD, 0xCE, 0xA4);
        private static readonly Color Bronze = Color.FromArgb(0x95, 0x85, 0x5C);
        private static readonly Color Cream = Color.FromArgb(0xF7, 0xF5, 0xEF);
        private static readonly Color Gray = Color.FromArgb(0xA4, 0xAC, 0xA4);

        private readonly AppConfig _config;
        private readonly Action<string> _statusSink;
        private readonly HttpClient _http;
        private readonly JavaScriptSerializer _ser = new JavaScriptSerializer();
        private readonly List<ChatMessage> _history = new List<ChatMessage>();
        private readonly RichTextBox _chat;
        private readonly TextBox _input;
        private readonly CheckBox _voice;
        private readonly Button _send;
        private readonly Button _listen;
        private readonly Button _clear;
        private readonly Button _plantao;
        private readonly Label _statusLabel;
        private readonly Timer _poll;

        private string _conversationId = Guid.NewGuid().ToString("N");
        private string _lastReply = "";
        private string _baseStatus = "Iniciando…";
        private string _statusToken = "iniciando";
        private bool _busy;

        public bool AllowClose { get; set; }

        public SeverinoForm(AppConfig config, Action<string> statusSink)
        {
            _config = config;
            _statusSink = statusSink;
            _http = new HttpClient { Timeout = TimeSpan.FromSeconds(180) };

            Text = "S.E.V.E.R.I.N.O. — assistente local";
            Size = new Size(600, 680);
            MinimumSize = new Size(440, 480);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Abyss;
            ForeColor = Cream;
            Font = new Font("Segoe UI", 10f);
            ShowInTaskbar = false;
            MinimizeBox = false;
            MaximizeBox = false;
            KeyPreview = true;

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

            var header = new Panel { Dock = DockStyle.Top, Height = 82, BackColor = Olive };
            var title = new Label
            {
                Text = "S.E.V.E.R.I.N.O.",
                Location = new Point(14, 8),
                Size = new Size(520, 32),
                Font = new Font("Segoe UI", 18f, FontStyle.Bold),
                ForeColor = Gold,
                BackColor = Olive
            };
            var subtitle = new Label
            {
                Text = "Sistema · Empresarial · Virtual · Estratégico · Roteirizado · Inteligente · Negocial · Operacional",
                Location = new Point(14, 40),
                Size = new Size(560, 16),
                Font = new Font("Segoe UI", 8f),
                ForeColor = Gray,
                BackColor = Olive
            };
            _statusLabel = new Label
            {
                Text = _baseStatus,
                Location = new Point(14, 59),
                Size = new Size(560, 18),
                Font = new Font("Segoe UI", 9f, FontStyle.Bold),
                ForeColor = Cream,
                BackColor = Olive
            };
            header.Controls.Add(title);
            header.Controls.Add(subtitle);
            header.Controls.Add(_statusLabel);

            _chat = new RichTextBox
            {
                Dock = DockStyle.Fill,
                ReadOnly = true,
                BackColor = Abyss,
                ForeColor = Cream,
                BorderStyle = BorderStyle.None,
                Font = new Font("Segoe UI", 10f),
                Padding = new Padding(12, 12, 12, 12),
                WordWrap = true
            };

            var bottom = new Panel { Dock = DockStyle.Bottom, Height = 132, BackColor = Surface };
            _input = new TextBox
            {
                Location = new Point(12, 10),
                Size = new Size(576, 54),
                Multiline = true,
                AcceptsReturn = true,
                ScrollBars = ScrollBars.Vertical,
                BackColor = Abyss,
                ForeColor = Cream,
                BorderStyle = BorderStyle.FixedSingle,
                Font = new Font("Segoe UI", 10f)
            };
            _input.KeyDown += InputKeyDown;

            _voice = new CheckBox
            {
                Text = "Responder com voz",
                Location = new Point(12, 76),
                Size = new Size(180, 24),
                ForeColor = Cream,
                Checked = true
            };

            _send = MakeButton("Enviar", 198, 74, 90, true);
            _listen = MakeButton("Ouvir", 296, 74, 90, false);
            _clear = MakeButton("Limpar", 394, 74, 90, false);
            _plantao = MakeButton("Plantão", 492, 74, 96, false);

            _send.Click += async (sender, args) => await SendAsync();
            _listen.Click += async (sender, args) => await SpeakLastAsync();
            _clear.Click += (sender, args) => ClearChat();
            _plantao.Click += async (sender, args) => await StartPlantaoAsync();

            bottom.Controls.Add(_input);
            bottom.Controls.Add(_voice);
            bottom.Controls.Add(_send);
            bottom.Controls.Add(_listen);
            bottom.Controls.Add(_clear);
            bottom.Controls.Add(_plantao);

            Controls.Add(_chat);
            Controls.Add(bottom);
            Controls.Add(header);

            _poll = new Timer { Interval = Math.Max(5, _config.PollSeconds) * 1000 };
            _poll.Tick += async (sender, args) => await RefreshStatusAsync();

            Shown += async (sender, args) =>
            {
                Append("Sistema", "Bandeja ativa. Digite um comando para o S.E.V.E.R.I.N.O.", Gray);
                await RefreshStatusAsync();
                _poll.Start();
            };
        }

        private Button MakeButton(string text, int x, int y, int width, bool primary)
        {
            var button = new Button
            {
                Text = text,
                Location = new Point(x, y),
                Size = new Size(width, 28),
                FlatStyle = FlatStyle.Flat,
                Font = new Font("Segoe UI", 9f, FontStyle.Bold),
                Cursor = Cursors.Hand,
                BackColor = primary ? OliveLight : Surface,
                ForeColor = primary ? Gold : Cream
            };
            button.FlatAppearance.BorderColor = primary ? Gold : Bronze;
            return button;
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
            _chat.AppendText("[" + DateTime.Now.ToString("HH:mm") + "] " + who + "\n");
            _chat.SelectionColor = Cream;
            _chat.AppendText(text + "\n\n");
            _chat.SelectionStart = _chat.TextLength;
            _chat.ScrollToCaret();
        }

        private void ClearChat()
        {
            _chat.Clear();
            _history.Clear();
            _conversationId = Guid.NewGuid().ToString("N");
            _lastReply = "";
            Append("Sistema", "Histórico limpo. Nova conversa iniciada.", Gray);
        }

        private void SetBusy(bool busy, string note)
        {
            _busy = busy;
            _send.Enabled = !busy;
            _listen.Enabled = !busy;
            _plantao.Enabled = !busy;
            _input.Enabled = !busy;
            _statusLabel.Text = busy ? (note ?? "Trabalhando…") : _baseStatus;
            _statusSink(busy ? "trabalhando" : _statusToken);
        }

        private async Task RefreshStatusAsync()
        {
            try
            {
                string json = await _http.GetStringAsync(_config.BaseUrl + "/cascade/status");
                var root = _ser.Deserialize<Dictionary<string, object>>(json);
                Dictionary<string, object> services = null;
                if (root != null && root.ContainsKey("services"))
                {
                    services = root["services"] as Dictionary<string, object>;
                }

                bool assistant = IsHealthy(services, "assistant");
                bool ollama = IsHealthy(services, "ollama");
                bool voice = IsHealthy(services, "voice");
                bool wake = IsRunning(services, "wake");

                string token;
                string text;
                if (!assistant)
                {
                    token = "offline";
                    text = "Cascade ativo · assistente fora do ar";
                }
                else if (!ollama)
                {
                    token = "parcial";
                    text = "Pronto · Ollama não responde";
                }
                else if (!voice)
                {
                    token = "sem-voz";
                    text = "Pronto · voz carregando";
                }
                else
                {
                    token = "pronto";
                    text = "Pronto · voz e assistente online" + (wake ? " · escutando" : "");
                }

                _baseStatus = text;
                _statusToken = token;
                if (!_busy)
                {
                    _statusLabel.Text = text;
                }
                _statusSink(token);
            }
            catch (Exception)
            {
                _baseStatus = "Cascade offline — clique em Plantão";
                _statusToken = "offline";
                if (!_busy)
                {
                    _statusLabel.Text = _baseStatus;
                }
                _statusSink("offline");
            }
        }

        private static bool IsHealthy(Dictionary<string, object> services, string name)
        {
            if (services == null || !services.ContainsKey(name))
            {
                return false;
            }
            var service = services[name] as Dictionary<string, object>;
            return service != null && service.ContainsKey("healthy") && IsTrue(service["healthy"]);
        }

        private static bool IsRunning(Dictionary<string, object> services, string name)
        {
            if (services == null || !services.ContainsKey(name))
            {
                return false;
            }
            var service = services[name] as Dictionary<string, object>;
            if (service == null || !service.ContainsKey("mode"))
            {
                return false;
            }
            string mode = Convert.ToString(service["mode"]);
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

        private async Task SendAsync()
        {
            string message = _input.Text.Trim();
            if (message.Length == 0 || _busy)
            {
                return;
            }

            _input.Clear();
            Append("Você", message, Cream);
            SetBusy(true, "Pensando…");

            try
            {
                var body = new Dictionary<string, object>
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

                var content = new StringContent(_ser.Serialize(body), Encoding.UTF8, "application/json");
                var response = await _http.PostAsync(_config.BaseUrl + "/api/severino", content);
                string json = await response.Content.ReadAsStringAsync();

                if (!response.IsSuccessStatusCode)
                {
                    Append("S.E.V.E.R.I.N.O.", "Cara, não consegui responder: " + ExtractDetail(json), Gold);
                }
                else
                {
                    var data = _ser.Deserialize<Dictionary<string, object>>(json);
                    string reply = data != null && data.ContainsKey("reply") ? Convert.ToString(data["reply"]) : "";
                    if (string.IsNullOrWhiteSpace(reply))
                    {
                        reply = "(resposta vazia)";
                    }
                    _lastReply = reply;
                    Append("S.E.V.E.R.I.N.O.", reply, Gold);

                    if (data != null && data.ContainsKey("conversation_id"))
                    {
                        _conversationId = Convert.ToString(data["conversation_id"]);
                    }

                    if (_voice.Checked && data != null && data.ContainsKey("voice"))
                    {
                        var voice = data["voice"] as Dictionary<string, object>;
                        if (voice != null && voice.ContainsKey("available") && IsTrue(voice["available"]) && voice.ContainsKey("audio_base64"))
                        {
                            byte[] audio = Convert.FromBase64String(Convert.ToString(voice["audio_base64"]));
                            await Task.Run(() => PlayWav(audio));
                        }
                        else if (voice != null && voice.ContainsKey("motivo"))
                        {
                            Append("Sistema", "Voz: " + Convert.ToString(voice["motivo"]), Gray);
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
                Append("Sistema", "Falha ao falar com o cascade: " + ex.Message, Gray);
            }
            finally
            {
                SetBusy(false, null);
            }
        }

        private string ExtractDetail(string json)
        {
            try
            {
                var data = _ser.Deserialize<Dictionary<string, object>>(json);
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

        public async Task SpeakLastAsync()
        {
            if (string.IsNullOrWhiteSpace(_lastReply))
            {
                Append("Sistema", "Ainda não há resposta para ouvir.", Gray);
                return;
            }

            try
            {
                var body = new Dictionary<string, object> { { "text", _lastReply } };
                var content = new StringContent(_ser.Serialize(body), Encoding.UTF8, "application/json");
                var response = await _http.PostAsync(_config.BaseUrl + "/voice/speak", content);
                if (!response.IsSuccessStatusCode)
                {
                    Append("Sistema", "Voz indisponível (" + (int)response.StatusCode + ").", Gray);
                    return;
                }

                byte[] audio = await response.Content.ReadAsByteArrayAsync();
                await Task.Run(() => PlayWav(audio));
            }
            catch (Exception ex)
            {
                Append("Sistema", "Falha ao ouvir: " + ex.Message, Gray);
            }
        }

        public async Task SetWakeAsync(bool start)
        {
            string path = start ? "/cascade/wake/start" : "/cascade/stop/wake";
            try
            {
                var content = new StringContent("", Encoding.UTF8, "application/json");
                var response = await _http.PostAsync(_config.BaseUrl + path, content);
                Append(
                    "Sistema",
                    response.IsSuccessStatusCode
                        ? (start ? "Escuta ativada: diga “Ô Severino”." : "Escuta desligada.")
                        : "Falha ao " + (start ? "ativar" : "desligar") + " a escuta (" + (int)response.StatusCode + ").",
                    Gray);
                await RefreshStatusAsync();
            }
            catch (Exception ex)
            {
                Append("Sistema", "Falha na escuta: " + ex.Message, Gray);
            }
        }

        private async Task StartPlantaoAsync()
        {
            // Se o cascade responde, pede a ele que acorde os serviços. Isso
            // evita subir uma segunda instância na porta 8080.
            try
            {
                var empty = new StringContent("", Encoding.UTF8, "application/json");
                foreach (string name in new[] { "ollama", "assistant", "voice", "pc" })
                {
                    var response = await _http.PostAsync(_config.BaseUrl + "/cascade/start/" + name, empty);
                    if (!response.IsSuccessStatusCode)
                    {
                        throw new Exception("cascade/start/" + name + " → " + (int)response.StatusCode);
                    }
                }
                Append("Sistema", "Plantão ativado pelo cascade. Aguardando a voz…", Gray);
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
                Append("Sistema", "Não encontrei " + command, Gray);
                return;
            }

            try
            {
                var psi = new ProcessStartInfo("cmd.exe", "/c \"" + command + "\"")
                {
                    WindowStyle = ProcessWindowStyle.Hidden,
                    CreateNoWindow = true,
                    UseShellExecute = false,
                    WorkingDirectory = _config.CascadeDir
                };
                Process.Start(psi);
                Append("Sistema", "Plantão disparado. Aguardando os serviços…", Gray);
            }
            catch (Exception ex)
            {
                Append("Sistema", "Falha ao iniciar o plantão: " + ex.Message, Gray);
            }
        }

        private static void PlayWav(byte[] bytes)
        {
            using (var stream = new MemoryStream(bytes))
            using (var player = new SoundPlayer(stream))
            {
                player.Load();
                player.PlaySync();
            }
        }
    }
}
