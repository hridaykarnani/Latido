// Correo (chilelatido/site/mailpages.py, site/templates/correo.html.j2). The sign-up page shows the message the reader
// API sent the reader back with (?estado=). The pages the emails link to read the reader's token from after the #
// (t=<id>.<secret>: the part of an address after the # never reaches a server, only the API this script calls), call
// the reader API (chilelatido/mail/readers.py) and show the message that fits. Both language versions of the page are
// kept in step, so switching languages shows the same state.
(function () {
  var pages = Array.prototype.slice.call(document.querySelectorAll(".mail-page"));
  if (!pages.length) return;
  var kind = pages[0].getAttribute("data-kind");
  var api = pages[0].getAttribute("data-api") || "";

  function each(selector, fn) {
    pages.forEach(function (page) { Array.prototype.forEach.call(page.querySelectorAll(selector), fn); });
  }
  function reveal() {
    var shown = document.querySelector(".lang-version:not([hidden]) .mail-msg:not([hidden])");
    if (shown && shown.scrollIntoView) shown.scrollIntoView({ block: "nearest" });
  }
  function message(state) {
    each("[data-msg]", function (el) { el.hidden = el.getAttribute("data-msg") !== state; });
    if (state) reveal();
  }
  function step(name, on) {
    each('[data-step="' + name + '"]', function (el) { el.hidden = !on; });
  }
  function busy(on) {
    each("button", function (b) { b.disabled = on; });
  }
  function hashParams() {
    // The language switch turns "#t=..." into "#en-t=..." (in-page ids start with en- in English): read both.
    var raw = (location.hash || "").replace(/^#/, "").replace(/^en-/, ""), out = {};
    raw.split("&").forEach(function (pair) {
      var i = pair.indexOf("=");
      if (i <= 0) return;
      try { out[decodeURIComponent(pair.slice(0, i))] = decodeURIComponent(pair.slice(i + 1)); } catch (err) { /* skip */ }
    });
    return out;
  }
  function call(path, body) {
    return fetch(api + path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "server" }; }); })
      .catch(function () { return { ok: false, error: "server" }; });
  }
  function failed(res) {
    message(res && res.error === "invalid" ? "invalid" : "error");
  }

  if (kind === "subscribe") {
    var state = /[?&]estado=([a-z]+)/.exec(location.search);
    if (/[?&]prueba=1(&|$)/.test(location.search)) each("form[data-test]", function (form) { form.hidden = false; });
    if (state) setTimeout(function () { message(state[1]); }, 0);
    return;
  }

  var params = hashParams();
  var token = /^[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{32}$/.test(params.t || "") ? params.t : "";
  each('a[data-link="prefs"]', function (a) {
    if (token) a.setAttribute("href", a.getAttribute("href").split("#")[0] + "#t=" + token);
  });
  if (!token || !api) {
    message("invalid");
    step("again", true);
    return;
  }

  if (kind === "confirm") {
    message("ready");
    step("act", true);
    each('[data-act="confirm"]', function (button) {
      button.addEventListener("click", function () {
        busy(true);
        message("working");
        call("confirm", { t: token }).then(function (res) {
          busy(false);
          step("act", false);
          if (res.ok) { message("done"); step("next", true); }
          else if (res.error === "expired" || res.error === "invalid") { message(res.error); step("again", true); }
          else { message("error"); step("act", true); }
        });
      });
    });
    return;
  }

  if (kind === "unsub") {
    var everything = params.todo === "1", list = everything ? "*" : (params.l || ""), known = false;
    each(".mail-question", function (el) { if (el.getAttribute("data-list") === list) known = true; });
    if (!known) { list = "*"; everything = true; }
    each(".mail-question", function (el) { el.hidden = el.getAttribute("data-list") !== list; });
    step("ask", true);
    each('[data-act="unsubscribe"]', function (button) {
      button.addEventListener("click", function () {
        busy(true);
        message("working");
        var body = { t: token };
        if (everything) body.all = true; else body.list = list;
        call("unsubscribe", body).then(function (res) {
          busy(false);
          if (!res.ok) { failed(res); return; }
          message("");
          step("ask", false);
          step("done", true);
          each("[data-done]", function (el) { el.hidden = el.getAttribute("data-done") !== list; });
          reveal();
        });
      });
    });
    return;
  }

  if (kind === "prefs") {
    var email = "";
    var fill = function (res) {
      if (res.email) email = res.email;
      each('[data-field="email"]', function (el) { el.textContent = email; });
      each('input[name="lists"]', function (box) { box.checked = (res.lists || []).indexOf(box.value) >= 0; });
      each('input[name="lang"]', function (radio) { radio.checked = radio.value === res.lang; });
    };
    var read = function (form) {
      var lists = [], lang = "es";
      Array.prototype.forEach.call(form.querySelectorAll('input[name="lists"]'), function (b) { if (b.checked) lists.push(b.value); });
      Array.prototype.forEach.call(form.querySelectorAll('input[name="lang"]'), function (r) { if (r.checked) lang = r.value; });
      return { lists: lists, lang: lang };
    };
    var settle = function (res, ok) {
      busy(false);
      if (!res.ok) { failed(res); return; }
      fill(res);
      message(res.status === "active" ? ok : "off");
    };
    message("loading");
    call("prefs", { t: token }).then(function (res) {
      if (!res.ok) { failed(res); return; }
      fill(res);
      step("form", true);
      message(res.status === "active" ? "" : "off");
    });
    pages.forEach(function (page) {
      var form = page.querySelector('form[data-step="form"]');
      if (!form) return;
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var chosen = read(form);
        busy(true);
        call("save", { t: token, lists: chosen.lists, lang: chosen.lang }).then(function (res) { settle(res, "saved"); });
      });
      var on = function (act, fn) {
        var el = form.querySelector('[data-act="' + act + '"]');
        if (el) el.addEventListener("click", fn);
      };
      on("leave", function () {
        busy(true);
        call("unsubscribe", { t: token, all: true }).then(function (res) { settle(res, "off"); });
      });
      on("erase", function () { step("erase", true); });
      on("erase-no", function () { step("erase", false); });
      on("erase-yes", function () {
        busy(true);
        call("delete", { t: token }).then(function (res) {
          busy(false);
          if (!res.ok) { failed(res); return; }
          step("form", false);
          message("erased");
          step("again", true);
        });
      });
    });
  }
})();
