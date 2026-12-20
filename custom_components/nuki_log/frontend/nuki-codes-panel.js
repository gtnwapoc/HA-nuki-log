// Seite „Nuki Codes“ – Verwaltung der Nuki-Keypad-Codes (nur Admins).
// Spricht ausschließlich die WebSocket-Befehle nuki_log/codes/* und nuki_log/log/list an.

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const DAY_LABEL = { mon: "Mo", tue: "Di", wed: "Mi", thu: "Do", fri: "Fr", sat: "Sa", sun: "So" };
const STATUS_LABEL = {
  active: "Aktiv",
  disabled: "Deaktiviert",
  expired: "Abgelaufen",
  scheduled: "Geplant",
};

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const pad = (n) => String(n).padStart(2, "0");

function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${String(d.getFullYear()).slice(2)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function toInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fromInput(value) {
  return value ? new Date(value).toISOString() : null;
}

function fmtDays(days) {
  if (!days || days.length === 7) return "täglich";
  const idx = days.map((d) => DAYS.indexOf(d)).sort((a, b) => a - b);
  const contiguous = idx.every((v, i) => i === 0 || v === idx[i - 1] + 1);
  if (contiguous && idx.length > 2) return `${DAY_LABEL[DAYS[idx[0]]]}–${DAY_LABEL[DAYS[idx[idx.length - 1]]]}`;
  return idx.map((i) => DAY_LABEL[DAYS[i]]).join(", ");
}

class NukiCodesPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = { enabled: true, locks: [], codes: [] };
    this._loaded = false;
    this._busy = "";
    this._message = null;
    this._search = "";
    this._status = "all";
    this._revealed = new Set();
    this._editing = null; // null | {mode: "create"|"edit", code?}
    this._tab = "codes"; // "codes" | "log"
    this._log = null; // {locks, entries, more}
    this._logAuth = null; // {id, name}: nur Einträge dieses Codes
    this._logSearch = "";
    this._logResult = "all"; // all | ok | fail
  }

  connectedCallback() {
    this._subscribe();
  }

  disconnectedCallback() {
    if (this._unsub) {
      this._unsub.then((unsub) => unsub()).catch(() => {});
      this._unsub = null;
    }
  }

  // Neue Vorgänge kommen als Bus-Event; dann das Protokoll neu laden.
  _subscribe() {
    if (this._unsub || !this._hass || !this._hass.connection || !this.isConnected) return;
    this._unsub = this._hass.connection
      .subscribeEvents(() => {
        if (this._tab === "log" && !this._logAuth && !this._busy) this._loadLog();
        else this._log = null; // beim nächsten Öffnen frisch laden
      }, "nuki_log_activity")
      .catch(() => null);
  }

  set hass(hass) {
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    this._subscribe();
    if (!this._loaded) {
      this._loaded = true;
      this._render();
      this._load();
    }
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  // --- Daten ---------------------------------------------------------------

  async _ws(type, payload = {}) {
    return this._hass.callWS({ type, ...payload });
  }

  async _load() {
    this._busy = "Lade Codes …";
    this._render();
    try {
      this._data = await this._ws("nuki_log/codes/list");
    } catch (err) {
      this._message = { type: "error", text: err.message || String(err) };
    }
    this._busy = "";
    this._render();
  }

  async _loadLog(more = false) {
    this._busy = more ? "Lade ältere Einträge …" : "Lade Protokoll …";
    this._render();
    const payload = {};
    if (this._logAuth) payload.auth_id = this._logAuth.id;
    if (more && this._log) {
      const before = {};
      for (const [sid, hasMore] of Object.entries(this._log.more || {})) {
        if (!hasMore) continue;
        const own = this._log.entries.filter((e) => String(e.smartlock_id) === sid);
        if (own.length) before[sid] = own[own.length - 1].id;
      }
      payload.before = before;
    }
    try {
      const res = await this._ws("nuki_log/log/list", payload);
      if (more && this._log) {
        const known = new Set(this._log.entries.map((e) => e.id));
        const added = res.entries.filter((e) => !known.has(e.id));
        this._log = {
          locks: res.locks,
          entries: [...this._log.entries, ...added].sort((a, b) => (b.timestamp || "").localeCompare(a.timestamp || "")),
          more: { ...this._log.more, ...res.more },
        };
        if (!added.length) for (const k of Object.keys(this._log.more)) this._log.more[k] = false;
      } else {
        this._log = res;
      }
    } catch (err) {
      this._message = { type: "error", text: err.message || String(err) };
    }
    this._busy = "";
    this._render();
  }

  _showLog(auth) {
    this._tab = "log";
    this._logAuth = auth;
    this._log = null;
    this._loadLog();
  }

  async _act(label, fn, success) {
    this._busy = label;
    this._render();
    try {
      const result = await fn();
      const pending = result && result.confirmed === false;
      this._message = {
        type: pending ? "warning" : "success",
        text: pending
          ? `${success} – Nuki hat die Änderung noch nicht bestätigt. Bitte in einer Minute neu laden.`
          : success,
      };
      this._editing = null;
      this._busy = "";
      await this._load();
      return result;
    } catch (err) {
      this._message = { type: "error", text: err.message || String(err) };
      this._busy = "";
      this._render();
      return null;
    }
  }

  // --- Aktionen ------------------------------------------------------------

  _toggle(code) {
    const enable = !code.enabled;
    this._act(
      enable ? "Aktiviere Code …" : "Deaktiviere Code …",
      () => this._ws("nuki_log/codes/update", { code_id: code.id, enabled: enable }),
      `Code „${code.name}“ ${enable ? "aktiviert" : "deaktiviert"}`
    );
  }

  _delete(code) {
    if (!confirm(`Code „${code.name}“ (${code.lock_name}) wirklich löschen? Das kann nicht rückgängig gemacht werden.`)) return;
    this._act(
      "Lösche Code …",
      () => this._ws("nuki_log/codes/delete", { code_id: code.id }),
      `Code „${code.name}“ gelöscht`
    );
  }

  async _generate() {
    const form = this.shadowRoot.querySelector("form");
    const locks = [...form.querySelectorAll("input[name=lock]:checked")].map((i) => Number(i.value));
    try {
      const res = await this._ws("nuki_log/codes/generate", locks.length ? { smartlock_ids: locks } : {});
      form.elements.code.value = res.code;
    } catch (err) {
      alert(err.message || String(err));
    }
  }

  _submit(ev) {
    ev.preventDefault();
    const form = ev.target;
    const f = form.elements;
    const weekdays = [...form.querySelectorAll("input[name=day]:checked")].map((i) => i.value);
    const payload = {
      name: f.name.value.trim(),
      valid_from: fromInput(f.valid_from.value),
      valid_until: fromInput(f.valid_until.value),
      weekdays,
      time_from: f.time_from.value || null,
      time_until: f.time_until.value || null,
    };
    const code = f.code.value.trim();
    // Eingaben merken, damit sie bei einem Fehler erhalten bleiben.
    this._editing.draft = {
      ...payload,
      code,
      enabled: f.enabled ? f.enabled.checked : true,
      locks: [...form.querySelectorAll("input[name=lock]:checked")].map((i) => Number(i.value)),
    };
    if (this._editing.mode === "create") {
      const locks = [...form.querySelectorAll("input[name=lock]:checked")].map((i) => Number(i.value));
      if (!locks.length) {
        alert("Bitte mindestens ein Schloss auswählen.");
        return;
      }
      if (code) payload.code = code;
      payload.smartlock_ids = locks;
      this._act("Lege Code an …", () => this._ws("nuki_log/codes/create", payload), `Code „${payload.name}“ angelegt`);
    } else {
      payload.code = code;
      payload.enabled = f.enabled.checked;
      payload.code_id = this._editing.code.id;
      this._act("Speichere Änderungen …", () => this._ws("nuki_log/codes/update", payload), `Code „${payload.name}“ gespeichert`);
    }
  }

  // --- Darstellung ---------------------------------------------------------

  _filtered() {
    const q = this._search.toLowerCase();
    return this._data.codes.filter(
      (c) =>
        (this._status === "all" || c.status === this._status) &&
        (!q || c.name.toLowerCase().includes(q) || (c.code || "").includes(q) || (c.lock_name || "").toLowerCase().includes(q))
    );
  }

  _row(c, multi) {
    const shown = this._revealed.has(c.id);
    const validity =
      c.valid_from || c.valid_until
        ? `${c.valid_from ? fmtDate(c.valid_from) : "sofort"} – ${c.valid_until ? fmtDate(c.valid_until) : "unbegrenzt"}`
        : "unbegrenzt";
    const timeWindow = c.time_from || c.time_until ? `${c.time_from || "00:00"}–${c.time_until || "24:00"}` : "ganztägig";
    return `
      <tr class="${c.status}">
        <td class="name" data-label="Name">${esc(c.name)}${c.error ? `<div class="err">${esc(c.error)}</div>` : ""}</td>
        <td class="code" data-label="Code"><button class="link" data-act="reveal" data-id="${esc(c.id)}" title="Code anzeigen/verbergen">${shown ? esc(c.code) : "••••••"}</button></td>
        ${multi ? `<td data-label="Schloss">${esc(c.lock_name)}</td>` : ""}
        <td data-label="Gültigkeit">${esc(validity)}</td>
        <td data-label="Tage / Zeit">${esc(fmtDays(c.weekdays))} <span class="sub">${esc(timeWindow)}</span></td>
        <td data-label="Zuletzt benutzt">${c.last_active ? esc(fmtDate(c.last_active)) : '<span class="sub">nie</span>'}</td>
        <td data-label="Status"><span class="badge ${c.status}">${STATUS_LABEL[c.status] || c.status}</span>${c.pending ? '<div class="sub">in Bearbeitung</div>' : ""}</td>
        <td class="actions">
          <button data-act="edit" data-id="${esc(c.id)}">Bearbeiten</button>
          <button data-act="codelog" data-id="${esc(c.id)}">Protokoll</button>
          <button data-act="toggle" data-id="${esc(c.id)}">${c.enabled ? "Deaktivieren" : "Aktivieren"}</button>
          <button class="danger" data-act="delete" data-id="${esc(c.id)}">Löschen</button>
        </td>
      </tr>`;
  }

  _dialog() {
    if (!this._editing) return "";
    const create = this._editing.mode === "create";
    const c = { name: "", code: "", weekdays: DAYS, enabled: true, ...(this._editing.code || {}), ...(this._editing.draft || {}) };
    const draftLocks = this._editing.draft ? this._editing.draft.locks : null;
    const locks = this._data.locks;
    const lockField = create
      ? `<fieldset><legend>Schlösser</legend>${locks
          .map(
            (l) =>
              `<label class="check"><input type="checkbox" name="lock" value="${l.id}" ${(draftLocks ? draftLocks.includes(l.id) : locks.length === 1) ? "checked" : ""}> ${esc(l.name)}</label>`
          )
          .join("")}</fieldset>`
      : `<p class="sub">Schloss: ${esc(c.lock_name)}</p>`;
    return `
      <div class="backdrop">
        <form class="dialog">
          <h2>${create ? "Neuer Keypad-Code" : "Keypad-Code bearbeiten"}</h2>
          <label>Name <span class="sub">(max. 32 Zeichen)</span>
            <input name="name" maxlength="32" required value="${esc(c.name)}"></label>
          <label>Code <span class="sub">(6 Ziffern, keine 0, nicht mit 12 beginnend${create ? ", leer = zufällig" : ""})</span>
            <div class="row"><input name="code" inputmode="numeric" pattern="[1-9]{6}" ${create ? "" : "required"} value="${esc(c.code)}">
            <button type="button" data-act="generate">Zufällig</button></div></label>
          ${lockField}
          <div class="grid2">
            <label>Gültig ab <input type="datetime-local" name="valid_from" value="${toInput(c.valid_from)}"></label>
            <label>Gültig bis <input type="datetime-local" name="valid_until" value="${toInput(c.valid_until)}"></label>
          </div>
          <fieldset><legend>Wochentage</legend>${DAYS.map(
            (d) => `<label class="check"><input type="checkbox" name="day" value="${d}" ${(c.weekdays || DAYS).includes(d) ? "checked" : ""}> ${DAY_LABEL[d]}</label>`
          ).join("")}</fieldset>
          <div class="grid2">
            <label>Uhrzeit von <input type="time" name="time_from" value="${esc(c.time_from || "")}"></label>
            <label>Uhrzeit bis <input type="time" name="time_until" value="${esc(c.time_until || "")}"></label>
          </div>
          <p class="sub">Leere Felder bedeuten: sofort gültig, unbegrenzt, ganztägig.</p>
          ${create ? "" : `<label class="check"><input type="checkbox" name="enabled" ${c.enabled ? "checked" : ""}> Aktiv</label>`}
          <div class="buttons">
            <button type="button" data-act="cancel">Abbrechen</button>
            <button type="submit" class="primary">${create ? "Anlegen" : "Speichern"}</button>
          </div>
        </form>
      </div>`;
  }

  _logFiltered() {
    const q = this._logSearch.toLowerCase();
    return (this._log ? this._log.entries : []).filter(
      (e) =>
        (this._logResult === "all" || (this._logResult === "ok" ? e.success : !e.success)) &&
        (!q || [e.user, e.action_label, e.trigger, e.source, e.result, e.lock_name].some((v) => (v || "").toLowerCase().includes(q)))
    );
  }

  _logView() {
    const multi = this._log ? this._log.locks.length > 1 : false;
    const entries = this._logFiltered();
    const codeIds = new Set(this._data.codes.map((c) => c.id));
    const hasMore = this._log && Object.values(this._log.more || {}).some(Boolean);
    const rows = entries
      .map((e) => {
        const via = e.source && e.source !== "Standard" ? e.source : e.trigger;
        const user = e.auth_id && codeIds.has(e.auth_id) && !this._logAuth
          ? `<button class="link user" data-act="userlog" data-auth="${esc(e.auth_id)}" data-name="${esc(e.user)}" title="Nur Vorgänge dieses Codes">${esc(e.user)}</button>`
          : esc(e.user);
        return `
        <tr class="${e.success ? "" : "fail"}">
          <td data-label="Zeit">${esc(fmtDate(e.timestamp))}</td>
          ${multi ? `<td data-label="Schloss">${esc(e.lock_name)}</td>` : ""}
          <td class="name" data-label="Benutzer">${user}</td>
          <td data-label="Aktion">${esc(e.action_label)}</td>
          <td data-label="Über">${esc(via)}</td>
          <td data-label="Ergebnis">${e.success ? '<span class="badge active">OK</span>' : `<span class="badge failed">${esc(e.result)}</span>`}</td>
        </tr>`;
      })
      .join("");
    const failCount = (this._log ? this._log.entries : []).filter((e) => !e.success).length;
    const total = this._log ? this._log.entries.length : 0;
    return `
      ${this._logAuth ? `<div class="chip">Nur Code „${esc(this._logAuth.name)}“ <button class="link" data-act="clearauth" title="Filter entfernen">×</button></div>` : ""}
      <div class="filters">
        <input type="search" placeholder="Suchen nach Benutzer, Aktion, Ergebnis" value="${esc(this._logSearch)}" data-input="logsearch">
        <select data-input="logresult">
          <option value="all" ${this._logResult === "all" ? "selected" : ""}>Alle (${total})</option>
          <option value="ok" ${this._logResult === "ok" ? "selected" : ""}>Erfolgreich (${total - failCount})</option>
          <option value="fail" ${this._logResult === "fail" ? "selected" : ""}>Fehlversuche (${failCount})</option>
        </select>
      </div>
      <div class="card"><div class="scroll"><table class="log">
        <thead><tr><th>Zeit</th>${multi ? "<th>Schloss</th>" : ""}<th>Benutzer</th><th>Aktion</th><th>Über</th><th>Ergebnis</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="${multi ? 6 : 5}" class="empty">${this._busy ? "" : "Keine Einträge gefunden."}</td></tr>`}</tbody>
      </table></div></div>
      ${hasMore ? `<div class="more"><button data-act="logmore">Ältere Einträge laden</button></div>` : ""}`;
  }

  _codesView() {
    const codes = this._filtered();
    const multi = this._data.locks.length > 1;
    const counts = this._data.codes.reduce((acc, c) => ((acc[c.status] = (acc[c.status] || 0) + 1), acc), {});
    return `
        <div class="filters">
          <input type="search" placeholder="Suchen nach Name, Code, Schloss" value="${esc(this._search)}" data-input="search">
          <select data-input="status">
            ${["all", "active", "scheduled", "expired", "disabled"]
              .map((s) => `<option value="${s}" ${this._status === s ? "selected" : ""}>${s === "all" ? `Alle (${this._data.codes.length})` : `${STATUS_LABEL[s]} (${counts[s] || 0})`}</option>`)
              .join("")}
          </select>
        </div>
        <div class="card"><div class="scroll"><table>
          <thead><tr><th>Name</th><th>Code</th>${multi ? "<th>Schloss</th>" : ""}<th>Gültigkeit</th><th>Tage / Zeit</th><th>Zuletzt benutzt</th><th>Status</th><th></th></tr></thead>
          <tbody>${codes.map((c) => this._row(c, multi)).join("") || `<tr><td colspan="${multi ? 8 : 7}" class="empty">${this._busy ? "" : "Keine Codes gefunden."}</td></tr>`}</tbody>
        </table></div></div>`;
  }

  _render() {
    const log = this._tab === "log";
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="toolbar"><span class="menu"></span><h1>Nuki Codes</h1>
        ${log ? "" : `<button class="primary" data-act="new" ${this._data.enabled ? "" : "disabled"}>Neuer Code</button>`}
        <button data-act="reload" title="Neu laden">↻</button></div>
      <div class="tabs">
        <button class="tab ${log ? "" : "on"}" data-act="tab" data-tab="codes">Codes</button>
        <button class="tab ${log ? "on" : ""}" data-act="tab" data-tab="log">Protokoll</button>
      </div>
      <div class="content">
        ${this._message ? `<div class="msg ${this._message.type}">${esc(this._message.text)}<button class="link" data-act="dismiss">×</button></div>` : ""}
        ${!this._data.enabled ? `<div class="msg warning">Die Code-Verwaltung ist nicht aktiviert. Einstellungen → Geräte &amp; Dienste → Nuki Protokoll → Konfigurieren → „Keypad-Codes verwalten“.</div>` : ""}
        ${log ? this._logView() : this._codesView()}
      </div>
      ${this._dialog()}
      ${this._busy ? `<div class="busy"><div>${esc(this._busy)}</div></div>` : ""}`;

    const menuHost = this.shadowRoot.querySelector(".menu");
    if (customElements.get("ha-menu-button")) {
      this._menu = this._menu || document.createElement("ha-menu-button");
      this._menu.hass = this._hass;
      this._menu.narrow = this._narrow;
      menuHost.appendChild(this._menu);
    }
    this._bind();
  }

  _bind() {
    const root = this.shadowRoot;
    const byId = (id) => this._data.codes.find((c) => c.id === id);
    root.querySelectorAll("[data-act]").forEach((el) =>
      el.addEventListener("click", (ev) => {
        const act = el.dataset.act;
        const code = byId(el.dataset.id);
        if (act === "new") this._editing = { mode: "create" };
        else if (act === "reload") {
          this._message = null;
          return this._tab === "log" ? this._loadLog() : this._load();
        } else if (act === "tab") {
          this._tab = el.dataset.tab;
          this._message = null;
          if (this._tab === "log" && !this._log) return this._loadLog();
        } else if (act === "codelog") return this._showLog({ id: code.id, name: code.name });
        else if (act === "userlog") return this._showLog({ id: el.dataset.auth, name: el.dataset.name });
        else if (act === "clearauth") return this._showLog(null);
        else if (act === "logmore") return this._loadLog(true);
        else if (act === "dismiss") this._message = null;
        else if (act === "cancel") this._editing = null;
        else if (act === "generate") return this._generate();
        else if (act === "edit") this._editing = { mode: "edit", code };
        else if (act === "toggle") return this._toggle(code);
        else if (act === "delete") return this._delete(code);
        else if (act === "reveal") {
          this._revealed.has(code.id) ? this._revealed.delete(code.id) : this._revealed.add(code.id);
        } else return;
        ev.preventDefault();
        this._render();
      })
    );
    const input = (name, fn) => {
      const el = root.querySelector(`[data-input=${name}]`);
      if (el) el.addEventListener(el.tagName === "SELECT" ? "change" : "input", () => fn(el.value, name));
    };
    input("search", (v, n) => ((this._search = v), this._renderKeepFocus(n)));
    input("status", (v) => ((this._status = v), this._render()));
    input("logsearch", (v, n) => ((this._logSearch = v), this._renderKeepFocus(n)));
    input("logresult", (v) => ((this._logResult = v), this._render()));
    const form = root.querySelector("form");
    if (form) form.addEventListener("submit", (ev) => this._submit(ev));
  }

  _renderKeepFocus(name) {
    const el = this.shadowRoot.querySelector(`[data-input=${name}]`);
    const pos = el ? el.selectionStart : null;
    this._render();
    const again = this.shadowRoot.querySelector(`[data-input=${name}]`);
    if (again) {
      again.focus();
      if (pos !== null) again.setSelectionRange(pos, pos);
    }
  }
}

const STYLE = `
  :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color);
    font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
  .toolbar { display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 12px;
    background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff); }
  .toolbar h1 { font-size: 20px; font-weight: 400; margin: 0; flex: 1; }
  .content { padding: 16px; max-width: 1400px; margin: 0 auto; }
  .tabs { display: flex; gap: 4px; padding: 0 12px; background: var(--app-header-background-color, var(--primary-color)); }
  .tabs .tab { border: none; border-radius: 0; background: none; color: var(--app-header-text-color, #fff); opacity: .75;
    padding: 10px 16px; border-bottom: 3px solid transparent; }
  .tabs .tab.on { opacity: 1; border-bottom-color: var(--app-header-text-color, #fff); }
  .chip { display: inline-flex; align-items: center; gap: 4px; padding: 4px 6px 4px 12px; margin-bottom: 12px; border-radius: 16px;
    background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .chip button { color: inherit; font-size: 16px; }
  .more { text-align: center; margin: 12px 0; }
  button.user { text-decoration: underline dotted; font-weight: inherit; }
  tr.fail td { color: var(--error-color); }
  .badge.failed { background: var(--error-color, #db4437); color: #fff; }
  .filters { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
  .filters input { flex: 1; min-width: 200px; }
  input, select { font: inherit; padding: 8px; border: 1px solid var(--divider-color); border-radius: 6px;
    background: var(--card-background-color); color: var(--primary-text-color); box-sizing: border-box; }
  button { font: inherit; padding: 6px 12px; border-radius: 6px; border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color); cursor: pointer; }
  button:disabled { opacity: .5; cursor: default; }
  button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
  .toolbar button { border-color: transparent; }
  button.danger { color: var(--error-color); }
  button.link { border: none; background: none; padding: 0 4px; color: inherit; }
  .card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px);
    box-shadow: var(--ha-card-box-shadow, none); border: 1px solid var(--divider-color); }
  .scroll { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--divider-color); vertical-align: top; }
  th { font-weight: 500; color: var(--secondary-text-color); white-space: nowrap; }
  tr.expired td, tr.disabled td { color: var(--secondary-text-color); }
  td.code button { font-family: monospace; font-size: 15px; letter-spacing: 2px; }
  td.actions { white-space: nowrap; }
  td.actions button { margin: 2px; }
  .empty { text-align: center; color: var(--secondary-text-color); padding: 32px; }
  .sub { color: var(--secondary-text-color); font-size: 12px; }
  .err { color: var(--error-color); font-size: 12px; }
  .badge { padding: 2px 8px; border-radius: 10px; font-size: 12px; white-space: nowrap; background: var(--divider-color); }
  .badge.active { background: var(--success-color, #43a047); color: #fff; }
  .badge.scheduled { background: var(--info-color, #039be5); color: #fff; }
  .badge.expired { background: var(--warning-color, #ffa600); color: #fff; }
  .msg { display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; border-radius: 8px; margin-bottom: 12px; color: #fff; }
  .msg.success { background: var(--success-color, #43a047); }
  .msg.warning { background: var(--warning-color, #ffa600); }
  .msg.error { background: var(--error-color, #db4437); }
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; z-index: 10; }
  .dialog { background: var(--card-background-color); color: var(--primary-text-color); border-radius: 12px; padding: 20px;
    width: min(560px, 94vw); max-height: 92vh; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; box-sizing: border-box; }
  .dialog h2 { margin: 0 0 4px; font-weight: 400; }
  .dialog label { display: flex; flex-direction: column; gap: 4px; }
  .dialog label.check { flex-direction: row; align-items: center; display: inline-flex; margin-right: 12px; }
  .dialog .row { display: flex; gap: 8px; } .dialog .row input { flex: 1; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  fieldset { border: 1px solid var(--divider-color); border-radius: 8px; }
  .buttons { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
  .busy { position: fixed; inset: 0; background: rgba(0,0,0,.3); display: flex; align-items: center; justify-content: center; z-index: 20; }
  .busy div { background: var(--card-background-color); padding: 16px 24px; border-radius: 10px; }
  @media (max-width: 600px) { .grid2 { grid-template-columns: 1fr; } .content { padding: 8px; } }
  @media (max-width: 900px) {
    thead { display: none; }
    table, tbody, tr, td { display: block; width: 100%; box-sizing: border-box; }
    tr { border-bottom: 1px solid var(--divider-color); padding: 8px 0; }
    td { border: none; padding: 4px 12px; display: flex; gap: 8px; }
    td[data-label]::before { content: attr(data-label); flex: 0 0 120px; color: var(--secondary-text-color); font-size: 13px; }
    td.name { font-weight: 500; font-size: 16px; }
    td.name::before { display: none; }
    td.actions { white-space: normal; padding-top: 8px; }
    .empty { display: block; }
    table.log tr { display: grid; grid-template-columns: auto auto 1fr auto; column-gap: 12px; row-gap: 2px; padding: 8px 12px; align-items: baseline; }
    table.log td { display: block; width: auto; padding: 0; }
    table.log td::before { display: none; }
    table.log td.name { grid-row: 1; grid-column: 1 / 4; }
    table.log td[data-label=Ergebnis] { grid-row: 1; grid-column: 4; text-align: right; }
    table.log td[data-label=Zeit] { grid-row: 2; grid-column: 1; }
    table.log td[data-label=Aktion] { grid-row: 2; grid-column: 2; }
    table.log td[data-label="Über"] { grid-row: 2; grid-column: 3; }
    table.log td[data-label=Schloss] { grid-row: 3; grid-column: 1 / 5; }
    table.log td:not(.name):not([data-label=Ergebnis]) { color: var(--secondary-text-color); font-size: 13px; }
    table.log td.empty { grid-column: 1 / 5; }
  }
`;

customElements.define("nuki-codes-panel", NukiCodesPanel);
