/* SalamaNet AI front-end behaviour. Progressive enhancement: every form still works without JavaScript. */
(function (root) {
  "use strict";
  var doc = root.document;
  function $(s, r) { return (r || doc).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || doc).querySelectorAll(s)); }
  function csrf() { var m = $('meta[name="csrf-token"]'); return m ? m.content : ""; }

  /* ---------- pure helpers (also unit-tested) ---------- */
  function formatBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }
  function extOf(name) { var i = name.lastIndexOf("."); return i < 0 ? "" : name.slice(i).toLowerCase(); }
  function validateFile(file, allowed, maxBytes) {
    if (!file) return "Choose a file to inspect.";
    if (!allowed.length || allowed.indexOf(extOf(file.name)) === -1) return "That file type is not supported. Allowed: " + allowed.join(", ").replace(/\./g, "").toUpperCase() + ".";
    if (file.size === 0) return "That file is empty.";
    if (file.size > maxBytes) return "That file is " + formatBytes(file.size) + ". The maximum is " + formatBytes(maxBytes) + ".";
    return "";
  }
  function normalizeUrl(value) {
    var v = (value || "").trim();
    if (!v) return { ok: false, error: "Enter the link you want to check." };
    if (/\s/.test(v)) return { ok: false, error: "A link cannot contain spaces. Copy it again." };
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(v)) v = "https://" + v;
    try {
      var u = new URL(v);
      if (u.protocol !== "http:" && u.protocol !== "https:") return { ok: false, error: "Only http and https links can be checked." };
      if (!u.hostname || u.hostname.indexOf(".") === -1 && !/^\[/.test(u.hostname) && u.hostname !== "localhost") return { ok: false, error: "That does not look like a full web address." };
      return { ok: true, url: v };
    } catch (e) { return { ok: false, error: "That does not look like a valid web address." }; }
  }

  /* ---------- toasts ---------- */
  function toast(message, kind) {
    var stack = $("#toastStack");
    if (!stack) return;
    kind = kind || "info";
    var icon = { success: "bi-check-circle-fill", error: "bi-x-octagon-fill", warning: "bi-exclamation-triangle-fill", info: "bi-info-circle-fill" }[kind] || "bi-info-circle-fill";
    var el = doc.createElement("div");
    el.className = "toast t-" + kind;
    el.setAttribute("role", kind === "error" ? "alert" : "status");
    var body = doc.createElement("div"); body.className = "toast-body";
    var i = doc.createElement("i"); i.className = "bi t-icon " + icon; i.setAttribute("aria-hidden", "true");
    var text = doc.createElement("div"); text.className = "flex-grow-1"; text.textContent = message;
    var close = doc.createElement("button"); close.type = "button"; close.className = "btn-close"; close.setAttribute("data-bs-dismiss", "toast"); close.setAttribute("aria-label", "Dismiss");
    body.appendChild(i); body.appendChild(text); body.appendChild(close); el.appendChild(body); stack.appendChild(el);
    activateToast(el);
  }
  function activateToast(el) {
    if (!root.bootstrap) return;
    var t = new root.bootstrap.Toast(el, { delay: el.classList.contains("t-error") ? 9000 : 5500 });
    el.addEventListener("hidden.bs.toast", function () { el.remove(); });
    t.show();
  }
  function initToasts() { $$("[data-sn-toast]").forEach(activateToast); }

  /* ---------- confirm dialogs ---------- */
  function initConfirm() {
    var modalEl = $("#confirmModal"); if (!modalEl || !root.bootstrap) return;
    var modal = new root.bootstrap.Modal(modalEl), pending = null;
    doc.addEventListener("submit", function (e) {
      var form = e.target;
      if (!form.matches) return;
      var src = form.matches("form[data-confirm]") ? form : (e.submitter && e.submitter.hasAttribute("data-confirm") ? e.submitter : null);
      if (!src) return;
      if (form.dataset.confirmed === "1") { delete form.dataset.confirmed; return; }
      e.preventDefault();
      pending = { form: form, submitter: e.submitter || null };
      $("#confirmBody").textContent = src.getAttribute("data-confirm");
      $("#confirmTitle").textContent = src.getAttribute("data-confirm-title") || "Please confirm";
      $("#confirmOk").textContent = src.getAttribute("data-confirm-label") || "Confirm";
      modal.show();
    }, true);
    $("#confirmOk").addEventListener("click", function () {
      if (!pending) return;
      var p = pending; pending = null; p.form.dataset.confirmed = "1"; modal.hide();
      if (p.form.requestSubmit) { try { p.form.requestSubmit(p.submitter || undefined); return; } catch (e) { /* fall through */ } }
      p.form.submit();
    });
    modalEl.addEventListener("hidden.bs.modal", function () { pending = null; });
  }

  /* ---------- loading state on submit ---------- */
  function initLoading() {
    doc.addEventListener("submit", function (e) {
      var form = e.target;
      if (e.defaultPrevented || !form.matches || form.hasAttribute("data-no-loading") || form.hasAttribute("data-dropzone-form") || form.hasAttribute("data-quickscan-form")) return;
      var btn = e.submitter || $('button[type="submit"], button:not([type])', form);
      if (!btn || btn.hasAttribute("data-no-loading")) return;
      // Defer so the browser still includes the button and the submission starts first.
      setTimeout(function () {
        btn.dataset.origHtml = btn.innerHTML;
        btn.classList.add("btn-loading"); btn.setAttribute("aria-busy", "true"); btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border" aria-hidden="true"></span><span>' + (btn.getAttribute("data-loading-text") || "Working…") + "</span>";
      }, 0);
    });
    // Restore after back/forward cache so a button is never left stuck.
    root.addEventListener("pageshow", function (e) {
      if (!e.persisted) return;
      $$("[data-orig-html]").forEach(function (b) { b.innerHTML = b.dataset.origHtml; b.disabled = false; b.classList.remove("btn-loading"); b.removeAttribute("aria-busy"); });
    });
  }

  /* ---------- small utilities ---------- */
  function initUtilities() {
    $$("[data-toggle-password]").forEach(function (b) {
      b.addEventListener("click", function () {
        var input = doc.getElementById(b.getAttribute("data-toggle-password")); if (!input) return;
        var show = input.type === "password"; input.type = show ? "text" : "password";
        b.setAttribute("aria-label", show ? "Hide password" : "Show password");
        b.firstElementChild.className = show ? "bi bi-eye-slash" : "bi bi-eye";
      });
    });
    $$("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () {
        var text = b.getAttribute("data-copy");
        var done = function () { toast("Copied to clipboard.", "success"); };
        if (root.navigator && root.navigator.clipboard) { root.navigator.clipboard.writeText(text).then(done, function () { toast("Copy failed. Select the text and copy it manually.", "error"); }); }
        else { toast("Copy is not available in this browser. Select the text and copy it manually.", "warning"); }
      });
    });
    $$("select[data-autosubmit]").forEach(function (s) { s.addEventListener("change", function () { s.form.submit(); }); });
    var sidebar = $("#sidebar");
    if (sidebar && root.bootstrap) {
      $$("a", sidebar).forEach(function (a) { a.addEventListener("click", function () {
        if (root.innerWidth < 992) { var oc = root.bootstrap.Offcanvas.getInstance(sidebar); if (oc) oc.hide(); } }); });
    }
    var nb = $("#notifBtn");
    if (nb) nb.addEventListener("shown.bs.dropdown", function () {
      var dot = $("#notifDot"); if (!dot) return;
      fetch(nb.getAttribute("data-read-url"), { method: "POST", headers: { "X-CSRFToken": csrf() }, credentials: "same-origin" })
        .then(function (r) { if (r.ok) dot.remove(); }).catch(function () { /* leave the badge */ });
    });
  }

  /* ---------- URL form ---------- */
  function initUrlForm() {
    var form = $("form[data-url-form]"); if (!form) return;
    var input = $("input[name=url]", form), fb = $("[data-url-error]", form);
    form.addEventListener("submit", function (e) {
      var r = normalizeUrl(input.value);
      if (!r.ok) { e.preventDefault(); input.classList.add("is-invalid"); input.setAttribute("aria-invalid", "true"); fb.textContent = r.error; fb.hidden = false; input.focus(); return; }
      input.value = r.url;
    });
    input.addEventListener("input", function () { input.classList.remove("is-invalid"); input.removeAttribute("aria-invalid"); fb.hidden = true; });
  }

  /* ---------- message form ---------- */
  function initMessageForm() {
    var ta = $("textarea[data-counter]"); if (!ta) return;
    var out = $("#msgCount"), max = parseInt(ta.getAttribute("maxlength"), 10) || 12000;
    function update() { out.textContent = ta.value.length.toLocaleString() + " of " + max.toLocaleString() + " characters"; }
    ta.addEventListener("input", update); update();
    $$("[data-example]").forEach(function (b) { b.addEventListener("click", function () {
      ta.value = b.getAttribute("data-example"); update(); ta.focus();
      var sel = $("select[name=message_type]"); if (sel && b.getAttribute("data-type")) sel.value = b.getAttribute("data-type"); }); });
    var paste = $("[data-paste]");
    if (paste) paste.addEventListener("click", function () {
      if (!root.navigator.clipboard || !root.navigator.clipboard.readText) { toast("Your browser blocks clipboard reading. Paste with Ctrl+V instead.", "warning"); return; }
      root.navigator.clipboard.readText().then(function (t) { ta.value = t.slice(0, max); update(); ta.focus(); }, function () { toast("Clipboard access was denied. Paste with Ctrl+V instead.", "warning"); });
    });
  }

  /* ---------- file dropzone with real upload progress ---------- */
  function initDropzone() {
    var zone = $("[data-dropzone]"); if (!zone) return;
    var form = zone.closest("form"), input = $("input[type=file]", zone.parentNode) || $("input[type=file]", form);
    var allowed = (zone.getAttribute("data-allowed") || "").split(",").filter(Boolean);
    var maxBytes = parseInt(zone.getAttribute("data-max"), 10) || 10485760;
    var err = $("[data-dz-error]", form), card = $("[data-dz-card]", form), submit = $("[data-dz-submit]", form);
    var bar = $("[data-dz-bar]", form), progressBox = $("[data-dz-progress]", form), steps = $$("[data-dz-step]", form), pct = $("[data-dz-pct]", form);
    form.setAttribute("data-dropzone-form", "");
    function setError(msg) { err.textContent = msg; err.hidden = !msg; zone.classList.toggle("has-error", !!msg); }
    function setStep(name) { steps.forEach(function (s) { s.classList.toggle("on", s.getAttribute("data-dz-step") === name); }); }
    function clearFile() { input.value = ""; card.hidden = true; submit.disabled = true; setError(""); }
    function show(file) {
      var msg = validateFile(file, allowed, maxBytes);
      if (msg) { clearFile(); setError(msg); return false; }
      setError(""); $("[data-dz-name]", card).textContent = file.name; $("[data-dz-size]", card).textContent = formatBytes(file.size) + " · " + extOf(file.name).slice(1).toUpperCase();
      card.hidden = false; submit.disabled = false; return true;
    }
    input.addEventListener("change", function () { if (input.files && input.files[0]) show(input.files[0]); else clearFile(); });
    ["dragenter", "dragover"].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("is-over"); }); });
    ["dragleave", "drop"].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove("is-over"); }); });
    zone.addEventListener("drop", function (e) {
      var files = e.dataTransfer && e.dataTransfer.files; if (!files || !files.length) return;
      if (files.length > 1) { setError("Drop one file at a time."); return; }
      try { input.files = files; } catch (x) { /* older browsers: user can browse instead */ }
      show(files[0]);
    });
    $("[data-dz-remove]", form).addEventListener("click", clearFile);
    submit.disabled = !(input.files && input.files.length);

    form.addEventListener("submit", function (e) {
      var file = input.files && input.files[0];
      var msg = validateFile(file, allowed, maxBytes);
      if (msg) { e.preventDefault(); setError(msg); return; }
      if (!root.XMLHttpRequest || !root.FormData) return; // plain submit fallback
      e.preventDefault();
      var xhr = new root.XMLHttpRequest();
      submit.disabled = true; progressBox.hidden = false; setStep("upload"); bar.style.width = "0%"; bar.parentNode.setAttribute("aria-valuenow", "0");
      xhr.upload.onprogress = function (ev) {
        if (!ev.lengthComputable) return; var p = Math.round(ev.loaded / ev.total * 100);
        bar.style.width = p + "%"; bar.parentNode.setAttribute("aria-valuenow", String(p)); pct.textContent = p + "%";
        if (p >= 100) setStep("analyse");
      };
      xhr.upload.onload = function () { setStep("analyse"); };
      xhr.onerror = function () { progressBox.hidden = true; submit.disabled = false; toast("The upload could not reach the server. Check your connection and try again.", "error"); };
      xhr.onload = function () {
        var landed = xhr.responseURL ? new URL(xhr.responseURL).pathname : "";
        if (xhr.status >= 200 && xhr.status < 300 && landed && landed !== root.location.pathname) { setStep("done"); root.location.href = xhr.responseURL; return; }
        progressBox.hidden = true; submit.disabled = false;
        var m = "The file could not be analysed.";
        try { var d = new root.DOMParser().parseFromString(xhr.responseText, "text/html"), el = d.querySelector("[data-file-error]"); if (el && el.textContent.trim()) m = el.textContent.trim(); } catch (x) { /* keep default */ }
        if (xhr.status === 403) m = "Your session expired. Reload the page and log in again.";
        setError(m); toast(m, "error");
      };
      xhr.open("POST", form.getAttribute("action") || root.location.href);
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      xhr.send(new root.FormData(form));
    });
  }

  /* ---------- dashboard quick scan (uses the REST API with the CSRF token) ---------- */
  function initQuickScan() {
    var box = $("[data-quickscan]"); if (!box) return;
    var tabs = $$("[data-qs-tab]", box), panels = $$("[data-qs-panel]", box), out = $("[data-qs-result]", box);
    tabs.forEach(function (t) { t.addEventListener("click", function () {
      tabs.forEach(function (x) { var on = x === t; x.classList.toggle("active", on); x.setAttribute("aria-selected", on ? "true" : "false"); });
      panels.forEach(function (p) { p.hidden = p.getAttribute("data-qs-panel") !== t.getAttribute("data-qs-tab"); });
      out.hidden = true; }); });
    function flatten(data) {
      if (!data) return "The request failed."; if (typeof data === "string") return data; if (data.detail) return data.detail;
      var parts = []; Object.keys(data).forEach(function (k) { var v = data[k]; parts.push((Array.isArray(v) ? v : [v]).join(" ")); }); return parts.join(" ") || "The request failed.";
    }
    function render(kind, data, detailUrl) {
      out.hidden = false; out.className = "quick-result lvl-" + data.risk_level; out.textContent = "";
      var head = doc.createElement("div"); head.className = "d-flex flex-wrap align-items-center gap-2 mb-2";
      var b = doc.createElement("span"); b.className = "sn-badge lvl-" + data.risk_level; b.textContent = data.risk_label;
      var s = doc.createElement("span"); s.className = "text-secondary small"; s.textContent = "Rule score " + data.score + "/100";
      head.appendChild(b); head.appendChild(s); out.appendChild(head);
      var ul = doc.createElement("ul"); ul.className = "mb-2 ps-3";
      (data.findings || []).slice(0, 3).forEach(function (f) { var li = doc.createElement("li"); li.textContent = f; ul.appendChild(li); }); out.appendChild(ul);
      var a = doc.createElement("a"); a.href = detailUrl; a.textContent = "See the full explanation and recommended actions"; out.appendChild(a);
    }
    $$("form[data-quickscan-form]", box).forEach(function (form) {
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var kind = form.getAttribute("data-quickscan-form"), btn = $('button[type="submit"]', form), payload;
        if (kind === "url") {
          var r = normalizeUrl($("input[name=url]", form).value); if (!r.ok) { toast(r.error, "warning"); return; }
          payload = { submitted_url: r.url };
        } else {
          var text = $("textarea[name=content]", form).value.trim(); if (text.length < 10) { toast("Paste at least 10 characters of the message.", "warning"); return; }
          payload = { message_type: $("select[name=message_type]", form).value, content: text };
        }
        var orig = btn.innerHTML; btn.disabled = true; btn.setAttribute("aria-busy", "true"); btn.innerHTML = '<span class="spinner-border" aria-hidden="true"></span><span>Checking…</span>';
        fetch(form.getAttribute("data-api"), { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf(), "Accept": "application/json" }, body: JSON.stringify(payload) })
          .then(function (res) { return res.json().catch(function () { return {}; }).then(function (data) { return { ok: res.ok, status: res.status, data: data }; }); })
          .then(function (r) {
            if (!r.ok) { toast(r.status === 429 ? "You have reached the hourly limit for checks. Try again later." : flatten(r.data), "error"); return; }
            render(kind, r.data, form.getAttribute("data-detail").replace("/0/", "/" + r.data.id + "/"));
            toast("Check complete and saved to your history.", "success");
          })
          .catch(function () { toast("Could not reach the server. Check your connection and try again.", "error"); })
          .then(function () { btn.disabled = false; btn.removeAttribute("aria-busy"); btn.innerHTML = orig; });
      });
    });
  }

  /* ---------- theme, sidebar, tooltips ---------- */
  function applyTheme(t) {
    doc.documentElement.setAttribute("data-bs-theme", t);
    try { root.localStorage.setItem("sn-theme", t); } catch (e) { /* private mode: the choice just lasts for this page */ }
    doc.dispatchEvent(new root.CustomEvent("sn-theme", { detail: t }));
  }
  function initTheme() {
    $$("[data-theme-toggle]").forEach(function (b) { b.addEventListener("click", function () {
      applyTheme(doc.documentElement.getAttribute("data-bs-theme") === "dark" ? "light" : "dark"); }); });
  }
  function initSidebar() {
    var shell = $("#appShell"), btn = $("[data-sidebar-toggle]"); if (!shell || !btn) return;
    try { if (root.localStorage.getItem("sn-side") === "1") shell.classList.add("collapsed"); } catch (e) { /* ignore */ }
    btn.addEventListener("click", function () {
      var on = shell.classList.toggle("collapsed");
      try { root.localStorage.setItem("sn-side", on ? "1" : "0"); } catch (e) { /* ignore */ }
    });
  }
  function initTooltips() {
    if (!root.bootstrap) return;
    $$("[data-bs-toggle=tooltip]").forEach(function (el) { new root.bootstrap.Tooltip(el, { trigger: "hover focus" }); });
  }

  function postOnboarding(what) {
    return fetch("/accounts/onboarding/", { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf(), "Content-Type": "application/x-www-form-urlencoded" }, body: "what=" + encodeURIComponent(what) });
  }
  function initWelcome() {
    var m = $("#welcomeModal");
    if (m && root.bootstrap) {
      var modal = new root.bootstrap.Modal(m); modal.show();
      m.addEventListener("hidden.bs.modal", function () { postOnboarding("welcome"); });
    }
    var d = $("[data-dismiss-checklist]");
    if (d) d.addEventListener("click", function () { postOnboarding("checklist").then(function () { var c = $("#checklistCard"); if (c) c.remove(); }); });
  }

  function init() { initWelcome(); initTheme(); initSidebar(); initTooltips(); initToasts(); initConfirm(); initLoading(); initUtilities(); initUrlForm(); initMessageForm(); initDropzone(); initQuickScan(); }
  root.SalamaNet = { applyTheme: applyTheme, toast: toast, csrf: csrf, formatBytes: formatBytes, extOf: extOf, validateFile: validateFile, normalizeUrl: normalizeUrl, init: init };
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", init); else init();
})(window);
