/* Console único Thrive — site + suporte + voz + sistema na mesma página.
   Os textos vêm de /console/config; os valores abaixo são só fallback. */
(function () {
  "use strict";

  if (document.getElementById("tb-console-panel")) return;

  var FALLBACK = {
    title: "Estação Thrive",
    subtitle: "Tudo aqui · processos isolados",
    tabs: { support: "Suporte", voice: "Voz", system: "Sistema" },
    support: {
      text: "S.E.V.E.R.I.N.O. atende dúvidas públicas sobre produtos e planos. Questões de conta ficam na Área do Cliente.",
      chatButton: "Abrir chat no site",
      supportButton: "Ver página de suporte",
      iframeTitle: "Suporte S.E.V.E.R.I.N.O."
    },
    voice: {
      text: "Voz clonada do Severino. A primeira síntese carrega o modelo na GPU.",
      textDefault: "Tô na área, chefia.",
      speakButton: "Falar",
      healthButton: "Verificar estado"
    },
    system: {
      text: "Serviços iniciados sob demanda. O cascade só encerra o que ele mesmo iniciou.",
      refreshButton: "Atualizar status",
      opencodeButton: "Abrir OpenCode",
      wakeButton: "Escutar “Ô Severino”",
      vramLabel: "Memória de vídeo",
      lanBadge: "Acesso LAN",
      copyButton: "Copiar link do celular",
      lanWarning: "A estação PC (:8003) existe apenas neste computador e não abre na rede.",
      studioTitle: "Criador de Fábulas",
      studioText: "Demonstração local com dados no navegador.",
      studioButton: "Abrir demonstração",
      missionsTitle: "Missões do sistema",
      missionsText: "Painel global: veja o que falta em cada universo e responda por caixas.",
      missionsButton: "Abrir missões"
    }
  };

  function merge(base, over) {
    var out = {};
    Object.keys(base || {}).forEach(function (k) { out[k] = base[k]; });
    Object.keys(over || {}).forEach(function (k) {
      if (base[k] && typeof base[k] === "object" && !Array.isArray(base[k])) {
        out[k] = merge(base[k], over[k]);
      } else {
        out[k] = over[k];
      }
    });
    return out;
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  var cfg = FALLBACK;

  function button(label, className, onClick) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = className || "tb-btn";
    b.textContent = label;
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }

  function note(view, text, kind) {
    var old = view.querySelector(".tb-note");
    if (old) old.remove();
    var n = document.createElement("div");
    n.className = "tb-note" + (kind ? " tb-" + kind : "");
    n.textContent = text;
    view.appendChild(n);
    return n;
  }

  function isLan() {
    var host = location.hostname;
    return host !== "127.0.0.1" && host !== "localhost" && host !== "::1";
  }

  function mount() {
    var launcher = document.createElement("button");
    launcher.id = "tb-console-launcher";
    launcher.type = "button";
    launcher.innerHTML = '<span class="tb-dot"></span><span>Painel Thrive</span>';
    launcher.setAttribute("aria-label", "Abrir painel único Thrive");

    var panel = document.createElement("div");
    panel.id = "tb-console-panel";
    panel.innerHTML =
      '<div class="tb-head">' +
        '<div><strong>' + esc(cfg.title) + '</strong><small>' + esc(cfg.subtitle) + '</small></div>' +
        '<button class="tb-close" type="button" aria-label="Fechar">&times;</button>' +
      '</div>' +
      '<div class="tb-tabs">' +
        '<button class="tb-tab tb-active" data-view="support" type="button">' + esc(cfg.tabs.support) + '</button>' +
        '<button class="tb-tab" data-view="voice" type="button">' + esc(cfg.tabs.voice) + '</button>' +
        '<button class="tb-tab" data-view="system" type="button">' + esc(cfg.tabs.system) + '</button>' +
      '</div>' +
      '<div class="tb-body">' +
        '<section class="tb-view tb-active" data-view="support">' +
          '<p>' + esc(cfg.support.text) + '</p>' +
          '<div class="tb-row">' +
            '<button class="tb-btn" data-act="open-chat" type="button">' + esc(cfg.support.chatButton) + '</button>' +
            '<button class="tb-btn tb-ghost" data-act="open-support" type="button">' + esc(cfg.support.supportButton) + '</button>' +
          '</div>' +
          '<iframe class="tb-iframe" src="/support" title="' + esc(cfg.support.iframeTitle) + '"></iframe>' +
        '</section>' +
        '<section class="tb-view" data-view="voice">' +
          '<p>' + esc(cfg.voice.text) + '</p>' +
          '<textarea class="tb-field" data-role="voice-text">' + esc(cfg.voice.textDefault) + '</textarea>' +
          '<div class="tb-row" style="margin-top:10px">' +
            '<button class="tb-btn" data-act="speak" type="button">' + esc(cfg.voice.speakButton) + '</button>' +
            '<button class="tb-btn tb-ghost" data-act="voice-health" type="button">' + esc(cfg.voice.healthButton) + '</button>' +
          '</div>' +
          '<audio class="tb-audio" controls hidden></audio>' +
        '</section>' +
        '<section class="tb-view" data-view="system">' +
          '<p>' + esc(cfg.system.text) + '</p>' +
          '<div class="tb-flags" data-role="flags"></div>' +
          '<div data-role="vram" class="tb-vram"></div>' +
          '<div data-role="services"></div>' +
          '<div class="tb-row" style="margin-top:12px">' +
            '<button class="tb-btn" data-act="refresh" type="button">' + esc(cfg.system.refreshButton) + '</button>' +
            '<button class="tb-btn tb-ghost" data-act="opencode" type="button">' + esc(cfg.system.opencodeButton) + '</button>' +
            '<button class="tb-btn tb-ghost" data-act="wake" type="button">' + esc(cfg.system.wakeButton) + '</button>' +
          '</div>' +
          '<div class="tb-card studio">' +
            '<b>' + esc(cfg.system.studioTitle) + '</b>' +
            '<p>' + esc(cfg.system.studioText) + '</p>' +
            '<a class="tb-btn" href="/criador-de-fabulas">' + esc(cfg.system.studioButton) + ' &rarr;</a>' +
          '</div>' +
          '<div class="tb-card missions">' +
            '<b>' + esc(cfg.system.missionsTitle) + '</b>' +
            '<p>' + esc(cfg.system.missionsText) + '</p>' +
            '<a class="tb-btn" href="/missoes">' + esc(cfg.system.missionsButton) + ' &rarr;</a>' +
          '</div>' +
          '<div class="tb-warning">' + esc(cfg.system.lanWarning) + '</div>' +
        '</section>' +
      '</div>';

    document.body.appendChild(launcher);
    document.body.appendChild(panel);

    var views = panel.querySelectorAll(".tb-view");
    var tabs = panel.querySelectorAll(".tb-tab");
    var audio = panel.querySelector("audio");
    var flags = panel.querySelector('[data-role="flags"]');

    if (isLan()) {
      var badge = document.createElement("span");
      badge.className = "tb-badge tb-badge-lan";
      badge.textContent = cfg.system.lanBadge;
      flags.appendChild(badge);
      var copy = button(cfg.system.copyButton, "tb-mini", function () {
        var link = location.origin + "/";
        var done = function () { note(panel.querySelector('.tb-view[data-view="system"]'), "Link copiado: " + link, "ok"); };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(link).then(done).catch(function () { note(panel.querySelector('.tb-view[data-view="system"]'), link, "ok"); });
        } else {
          note(panel.querySelector('.tb-view[data-view="system"]'), link, "ok");
        }
      });
      flags.appendChild(copy);
    }

    function setView(name) {
      tabs.forEach(function (t) { t.classList.toggle("tb-active", t.dataset.view === name); });
      views.forEach(function (v) { v.classList.toggle("tb-active", v.dataset.view === name); });
      if (name === "system") { refreshStatus(); refreshVram(); }
      if (name === "voice") checkVoice();
    }

    launcher.addEventListener("click", function () { panel.classList.toggle("tb-open"); });
    panel.querySelector(".tb-close").addEventListener("click", function () { panel.classList.remove("tb-open"); });
    tabs.forEach(function (t) { t.addEventListener("click", function () { setView(t.dataset.view); }); });

    function api(path, options) {
      return fetch(path, options).then(function (r) {
        return r.text().then(function (text) {
          var body;
          try { body = text ? JSON.parse(text) : {}; } catch (e) { body = { detail: text }; }
          if (!r.ok) throw new Error(body.detail || ("HTTP " + r.status));
          return body;
        });
      });
    }

    function checkVoice() {
      var view = panel.querySelector('.tb-view[data-view="voice"]');
      return api("/voice/health").then(function (h) {
        note(view, "Voz " + (h.status === "ok" ? "pronta" : "indisponível") +
          " · " + h.device + " · fp16=" + h.fp16, h.status === "ok" ? "ok" : "err");
      }).catch(function (e) {
        note(view, "Não foi possível consultar a voz: " + e.message, "err");
      });
    }

    function speak() {
      var view = panel.querySelector('.tb-view[data-view="voice"]');
      var text = view.querySelector('[data-role="voice-text"]').value.trim();
      var btn = view.querySelector('[data-act="speak"]');
      if (!text) return note(view, "Digite o texto que o Severino deve falar.", "err");
      btn.disabled = true;
      note(view, "Gerando áudio…");
      fetch("/voice/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text })
      }).then(function (r) {
        if (!r.ok) return r.text().then(function (t) { throw new Error(t || ("HTTP " + r.status)); });
        return r.blob();
      }).then(function (blob) {
        audio.src = URL.createObjectURL(blob);
        audio.hidden = false;
        audio.play().catch(function () { /* autoplay pode ser bloqueado; player fica visível */ });
        note(view, "Áudio pronto. Use o player acima se o autoplay foi bloqueado.", "ok");
      }).catch(function (e) {
        note(view, "Falha ao gerar áudio: " + e.message, "err");
      }).finally(function () { btn.disabled = false; });
    }

    function refreshVram() {
      var box = panel.querySelector('[data-role="vram"]');
      return api("/cascade/vram").then(function (v) {
        if (!v.gpu) {
          box.textContent = cfg.system.vramLabel + ": indisponível";
          return;
        }
        box.textContent = cfg.system.vramLabel + ": " + Math.round(v.free_mib / 1024 * 10) / 10 +
          " GB livres de " + Math.round(v.total_mib / 1024 * 10) / 10 + " GB · " + v.gpu;
      }).catch(function () { box.textContent = cfg.system.vramLabel + ": não consultado"; });
    }

    function refreshStatus() {
      var view = panel.querySelector('.tb-view[data-view="system"]');
      var box = view.querySelector('[data-role="services"]');
      return api("/cascade/status").then(function (data) {
        box.textContent = "";
        Object.keys(data.services).forEach(function (name) {
          var s = data.services[name];
          var row = document.createElement("div");
          row.className = "tb-service" + (s.healthy ? " tb-on" : "") + (s.mode === "own" ? " tb-own" : "");
          var dot = document.createElement("span");
          dot.className = "tb-dot";
          var label = document.createElement("div");
          var title = document.createElement("b");
          title.textContent = name;
          var sub = document.createElement("small");
          sub.textContent = s.mode + (s.pid ? " · pid " + s.pid : "") +
            (s.port ? " · :" + s.port : "");
          label.appendChild(title);
          label.appendChild(sub);
          var actions = document.createElement("div");
          actions.className = "tb-service-actions";
          if (name !== "site") {
            actions.appendChild(button("Iniciar", "tb-mini", function () {
              api("/cascade/start/" + name, { method: "POST" })
                .then(refreshStatus)
                .catch(function (e) { note(view, e.message, "err"); });
            }));
            if (s.mode === "own") {
              actions.appendChild(button("Parar", "tb-mini", function () {
                api("/cascade/stop/" + name, { method: "POST" })
                  .then(refreshStatus)
                  .catch(function (e) { note(view, e.message, "err"); });
              }));
            }
          }
          row.appendChild(dot);
          row.appendChild(label);
          row.appendChild(actions);
          box.appendChild(row);
        });
      }).catch(function (e) {
        note(view, "Não foi possível ler o status: " + e.message, "err");
      });
    }

    panel.addEventListener("click", function (event) {
      var el = event.target.closest("[data-act]");
      if (!el) return;
      var act = el.dataset.act;
      var view = panel.querySelector('.tb-view[data-view="system"]');

      if (act === "open-chat") {
        var sv = document.querySelector(".sv-launcher");
        if (sv) sv.click();
        else note(panel.querySelector('.tb-view[data-view="support"]'), "O chat ainda está carregando.", "err");
      } else if (act === "open-support") {
        panel.querySelector(".tb-iframe").src = "/support";
        note(panel.querySelector('.tb-view[data-view="support"]'), "Suporte aberto dentro do painel.", "ok");
      } else if (act === "speak") {
        speak();
      } else if (act === "voice-health") {
        checkVoice();
      } else if (act === "refresh") {
        refreshStatus();
        refreshVram();
      } else if (act === "opencode") {
        api("/cascade/opencode", { method: "POST" }).then(function (r) {
          note(view, "OpenCode iniciado · pid " + r.pid, "ok");
        }).catch(function (e) { note(view, e.message, "err"); });
      } else if (act === "wake") {
        el.disabled = true;
        note(view, "Iniciando escuta… diga “Ô Severino”.", "ok");
        api("/cascade/wake/start", { method: "POST" }).then(function () {
          note(view, "Wake word ativa. O feedback sonoro toca antes da gravação.", "ok");
          return refreshStatus();
        }).catch(function (e) { note(view, e.message, "err"); })
          .finally(function () { el.disabled = false; });
      }
    });

    setView("support");
  }

  if (window.fetch) {
    fetch("/console/config")
      .then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (data) { cfg = merge(FALLBACK, data); mount(); })
      .catch(function () { mount(); });
  } else {
    mount();
  }
})();
