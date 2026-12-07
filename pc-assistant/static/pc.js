/* Painel exclusivo do Severino no PC. */
(function () {
  "use strict";

  var token = document.querySelector('meta[name="severino-token"]').content;
  var chat = document.getElementById("chat");
  var input = document.getElementById("input");
  var pendingBox = document.getElementById("pending");
  var memoryBox = document.getElementById("memory");
  var operatorButton = document.getElementById("operator");
  var voiceButton = document.getElementById("voice");
  var operatorMode = false;
  var voiceOn = true;
  var history = [];
  var busy = false;

  function api(path, options) {
    var opts = options || {};
    opts.headers = Object.assign({}, opts.headers || {}, { "X-Severino-Token": token });
    if (opts.body && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    return fetch(path, opts).then(function (r) {
      return r.text().then(function (text) {
        var data;
        try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { detail: text }; }
        if (!r.ok) throw new Error(data.detail || ("HTTP " + r.status));
        return data;
      });
    });
  }

  function addMessage(role, text) {
    var div = document.createElement("div");
    div.className = "msg " + role;
    var label = document.createElement("b");
    label.textContent = role === "user" ? "Você" : (role === "system" ? "Sistema" : "Severino");
    var body = document.createElement("p");
    body.textContent = text;
    div.appendChild(label);
    div.appendChild(body);
    chat.appendChild(div);
    chat.scrollTop = chat.scrollHeight;
    return div;
  }

  function addConfirm(action) {
    var result = action.resultado || {};
    var card = document.createElement("div");
    card.className = "confirm";
    var label = document.createElement("small");
    label.textContent = "Pedindo licença";
    var text = document.createElement("p");
    text.textContent = result.preview || ("Executar " + action.ferramenta + "?");
    var button = document.createElement("button");
    button.type = "button";
    button.textContent = "Pode fazer, chefia";
    button.addEventListener("click", function () {
      button.disabled = true;
      api("/api/confirm/" + result.id, { method: "POST" })
        .then(function (data) {
          addMessage("system", data.reply);
          if (voiceOn && data.reply) speak(data.reply);
          card.remove();
          refresh();
        })
        .catch(function (e) { addMessage("system", "Falha: " + e.message); button.disabled = false; });
    });
    card.appendChild(label);
    card.appendChild(text);
    card.appendChild(button);
    chat.appendChild(card);
    chat.scrollTop = chat.scrollHeight;
  }

  function speak(text) {
    return fetch("/api/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Severino-Token": token },
      body: JSON.stringify({ text: text })
    }).then(function (r) {
      if (!r.ok) throw new Error("voz indisponível");
      return r.blob();
    }).then(function (blob) {
      var audio = new Audio(URL.createObjectURL(blob));
      audio.play().catch(function () {});
    }).catch(function () {});
  }

  function setOperator(value) {
    operatorMode = value;
    operatorButton.textContent = value ? "Modo operador: ON" : "Ativar modo operador";
    document.getElementById("badge-operator").textContent = "modo operador: " + (value ? "On" : "Off");
    document.getElementById("badge-operator").classList.toggle("badge-hot", value);
  }

  function send() {
    var message = input.value.trim();
    if (!message || busy) return;
    busy = true;
    input.value = "";
    addMessage("user", message);

    if (/sair do modo operador|desligar modo operador/i.test(message)) setOperator(false);
    if (/modo operador/i.test(message) && !/sair|desligar/i.test(message)) setOperator(true);

    api("/api/chat", {
      method: "POST",
      body: {
        message: message,
        history: history,
        operator_mode: operatorMode
      }
    }).then(function (data) {
      addMessage("assistant", data.reply);
      history.push({ role: "user", content: message });
      history.push({ role: "assistant", content: data.reply });
      history = history.slice(-20);
      (data.actions || []).forEach(function (action) {
        if (action.resultado && action.resultado.precisa_confirmacao) addConfirm(action);
      });
      if (voiceOn) speak(data.reply);
      refresh();
    }).catch(function (e) {
      addMessage("system", "Cara, não consegui responder: " + e.message);
    }).finally(function () { busy = false; });
  }

  function refresh() {
    api("/api/pending").then(function (data) {
      pendingBox.textContent = "";
      if (!data.pending.length) {
        pendingBox.textContent = "Nenhuma ação aguardando confirmação.";
        return;
      }
      var list = document.createElement("ul");
      data.pending.forEach(function (item) {
        var li = document.createElement("li");
        li.textContent = item.preview;
        list.appendChild(li);
      });
      pendingBox.appendChild(list);
    }).catch(function () {});

    api("/api/memory").then(function (data) {
      memoryBox.textContent = "";
      var list = document.createElement("ul");
      (data.fatos || []).slice(0, 5).forEach(function (f) {
        var li = document.createElement("li");
        li.textContent = f.key + ": " + f.value;
        list.appendChild(li);
      });
      (data.tarefas || []).slice(0, 5).forEach(function (t) {
        var li = document.createElement("li");
        li.textContent = "□ " + t.text;
        list.appendChild(li);
      });
      memoryBox.appendChild(list);
      if (!list.children.length) memoryBox.textContent = "Memória vazia.";
    }).catch(function () {});

    api("/api/capabilities").then(function (data) {
      document.getElementById("badge-model").textContent = data.status.model || "qwen2.5:3b";
      document.getElementById("badge-service").textContent = "conectado · " + data.tools.length + " ferramentas";
    }).catch(function () {
      document.getElementById("badge-service").textContent = "sem conexão";
      document.getElementById("badge-service").classList.remove("badge-ok");
    });
  }

  document.getElementById("send").addEventListener("click", send);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); }
  });
  operatorButton.addEventListener("click", function () { setOperator(!operatorMode); });
  voiceButton.addEventListener("click", function () {
    voiceOn = !voiceOn;
    voiceButton.textContent = "Voz: " + (voiceOn ? "ligada" : "desligada");
  });
  document.getElementById("refresh").addEventListener("click", refresh);

  refresh();
})();
