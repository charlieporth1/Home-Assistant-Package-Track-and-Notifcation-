/* "Packages" sidebar panel: the package card for each account, add a package, announcement controls. */
import { findPackagesEntity } from "./package-tracker-card.js?v=2.0.0";

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

class PackageTrackerPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    const ids = Object.keys(hass.states).filter((id) => id.startsWith("sensor.") && hass.states[id].attributes?.package_tracker);
    const key = ids.map((id) => hass.states[id].last_updated).join("|") + ids.join(",");
    if (!this.shadowRoot) this._build();
    if (key !== this._key) {
      this._key = key;
      this._ids = ids;
      this._renderSide();
      this._renderCards();
    }
    this.shadowRoot.querySelectorAll("package-tracker-card").forEach((c) => (c.hass = hass));
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) { menu.hass = hass; menu.narrow = this._narrow; }
  }

  set narrow(v) {
    this._narrow = v;
    const menu = this.shadowRoot?.querySelector("ha-menu-button");
    if (menu) menu.narrow = v;
  }

  _build() {
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>
        :host { display: block; background: var(--primary-background-color); min-height: 100vh; -webkit-text-size-adjust: 100%; }
        .toolbar { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; height: var(--header-height, 56px); padding: 0 12px;
          background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff);
          font-size: 20px; gap: 8px; }
        .wrap { display: grid; grid-template-columns: minmax(0, 2fr) minmax(280px, 1fr); gap: 16px; padding: 16px;
          max-width: 1200px; margin: 0 auto; }
        @media (max-width: 870px) {
          .wrap { grid-template-columns: 1fr; padding: 8px; gap: 8px; }
          .cards, .side { gap: 8px; }
        }
        @media (max-width: 600px) {
          .toolbar { padding: 0 4px; padding-top: env(safe-area-inset-top); }
          ha-card { padding: 12px; }
          input, select, textarea { font-size: 16px; padding: 10px; } /* 16px stops iOS zooming in */
          .row button { flex: 1 1 40%; }
          button { min-height: 44px; }
          .wrap { padding-bottom: calc(8px + env(safe-area-inset-bottom)); }
          .src { flex-wrap: wrap; }
        }
        .cards, .side { display: flex; flex-direction: column; gap: 16px; }
        ha-card { padding: 16px; }
        h2 { margin: 0 0 8px; font-size: 1.1em; font-weight: 500; }
        label { display: block; font-size: .85em; color: var(--secondary-text-color); margin-top: 8px; }
        input, select, textarea { width: 100%; box-sizing: border-box; padding: 8px; border-radius: 4px; font: inherit;
          border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
        button { margin-top: 12px; padding: 8px 14px; border: none; border-radius: 4px; cursor: pointer; font: inherit;
          background: var(--primary-color); color: var(--text-primary-color, #fff); }
        button.secondary { background: none; color: var(--primary-color); border: 1px solid var(--primary-color); }
        .row { display: flex; gap: 8px; flex-wrap: wrap; }
        .src { display: flex; gap: 8px; align-items: baseline; font-size: .9em; margin: 4px 0; }
        button.tog { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 44px; margin: 0 0 6px;
          padding: 0 12px; border: 1px solid var(--divider-color); border-radius: 10px; background: none;
          color: var(--primary-text-color); text-align: left; }
        button.tog[disabled] { cursor: default; opacity: .7; }
        .ok { color: var(--success-color, #43a047); } .bad { color: var(--error-color, #db4437); }
        .msg { font-size: .9em; color: var(--secondary-text-color); margin-top: 8px; min-height: 1.2em; }
        .empty { color: var(--secondary-text-color); }
        ul { margin: 4px 0; padding-left: 18px; font-size: .9em; }
      </style>
      <div class="toolbar"><ha-menu-button></ha-menu-button><span>Packages</span></div>
      <div class="wrap"><div class="cards"></div><div class="side"></div></div>`;
  }

  _entry(id) {
    return this._hass.states[id]?.attributes?.config_entry_id;
  }

  _renderCards() {
    const box = this.shadowRoot.querySelector(".cards");
    const want = this._ids.length ? this._ids : [findPackagesEntity(this._hass)].filter(Boolean);
    if (!want.length) {
      box.innerHTML = `<ha-card><div class="empty">Package Tracker is not set up yet. Add it under
        Settings &gt; Devices &amp; services &gt; Add integration &gt; Package Tracker, with your 17TRACK API key.</div></ha-card>`;
      return;
    }
    const have = [...box.querySelectorAll("package-tracker-card")].map((c) => c._config?.entity);
    if (have.join() === want.join()) return;
    box.innerHTML = "";
    for (const id of want) {
      const card = document.createElement("package-tracker-card");
      const name = this._hass.states[id]?.attributes?.friendly_name?.replace(/ Packages$/, "") || "Packages";
      card.setConfig({ entity: id, title: want.length > 1 ? name : "Packages", max_items: 50 });
      card.hass = this._hass;
      box.appendChild(card);
    }
  }

  _renderSide() {
    const side = this.shadowRoot.querySelector(".side");
    const ids = this._ids;
    // Keep what someone is typing: only rebuild the forms once.
    if (!side.querySelector(".add")) {
      side.innerHTML = `
        <ha-card class="add">
          <h2>Add a package</h2>
          ${ids.length > 1 ? `<label>Account</label><select class="acct">${ids.map((id) =>
            `<option value="${esc(this._entry(id))}">${esc(this._hass.states[id].attributes.friendly_name)}</option>`).join("")}</select>` : ""}
          <label>Tracking number</label><input class="tn" placeholder="1Z999AA10123456784">
          <label>Name (spoken in announcements)</label><input class="item" placeholder="New headphones">
          <button class="addbtn">Add</button><div class="msg addmsg"></div>
        </ha-card>
        <ha-card class="speak">
          <h2>Announcements</h2>
          <div class="ann"></div>
          <label>Say on speakers</label><textarea class="say" rows="2" placeholder="Leave empty for a test sentence"></textarea>
          <div class="row">
            <button class="summary">Package update</button>
            <button class="secondary test">Test</button>
            <button class="secondary pending">Play held</button>
          </div>
          <div class="msg speakmsg"></div>
        </ha-card>
        <ha-card class="sources"><h2>17TRACK</h2><div class="srcs"></div></ha-card>`;
      const q = (s) => side.querySelector(s);
      const entry = () => (q(".acct") ? q(".acct").value : this._entry(this._ids[0]));
      const call = async (service, data, msgEl, ok) => {
        msgEl.textContent = "…";
        try {
          const e = entry();
          await this._hass.callService("package_tracker", service, e ? { config_entry_id: e, ...data } : data);
          msgEl.textContent = ok;
        } catch (err) {
          msgEl.textContent = err?.message || String(err);
        }
      };
      q(".addbtn").addEventListener("click", async () => {
        if (!q(".tn").value.trim()) { q(".addmsg").textContent = "Enter a tracking number."; return; }
        const data = { tracking_number: q(".tn").value.trim() };
        if (q(".item").value.trim()) data.name = q(".item").value.trim();
        await call("add_package", data, q(".addmsg"), "Added to 17TRACK.");
        if (q(".addmsg").textContent === "Added to 17TRACK.") ["tn", "item"].forEach((c) => (q(`.${c}`).value = ""));
      });
      q(".summary").addEventListener("click", () => call("announce_summary", {}, q(".speakmsg"), "Announced."));
      q(".test").addEventListener("click", () =>
        call("test_announcement", q(".say").value.trim() ? { message: q(".say").value.trim() } : {}, q(".speakmsg"), "Sent."));
      q(".pending").addEventListener("click", () => call("announce_pending", {}, q(".speakmsg"), "Done."));
    }
    const first = ids.length ? this._hass.states[ids[0]].attributes : {};
    const sw = (part) => Object.keys(this._hass.states).find((id) => id.startsWith("switch.") && id.includes(part));
    const toggles = [
      ["package_announcements", "Spoken announcements", first.announcements_enabled],
      ["package_notifications", "Phone notifications", first.notifications_enabled],
    ].map(([part, label, fallback]) => {
      const id = sw(part);
      const on = id ? this._hass.states[id].state === "on" : fallback;
      return `<button class="tog" data-entity="${esc(id || "")}" ${id ? "" : "disabled"} aria-pressed="${on ? "true" : "false"}">
        <span class="${on ? "ok" : "bad"}">●</span>${label}: <b>${on ? "on" : "off"}</b></button>`;
    });
    const ann = side.querySelector(".ann");
    ann.innerHTML = `${toggles.join("")}
      ${first.quiet_hours ? `<div class="src">Quiet hours now: spoken news is held</div>` : ""}
      ${first.pending_announcements?.length ? `<div>Held for later:</div><ul>${first.pending_announcements.map((m) =>
        `<li>${esc(m)}</li>`).join("")}</ul>` : ""}`;
    if (!ann._bound) {
      ann._bound = true;
      ann.addEventListener("click", (ev) => {
        const b = ev.target.closest(".tog");
        if (b && b.dataset.entity) this._hass.callService("switch", "toggle", { entity_id: b.dataset.entity });
      });
    }
    const names = { "17track": "17TRACK" };
    side.querySelector(".srcs").innerHTML = ids.map((id) => {
      const a = this._hass.states[id].attributes;
      const rows = Object.entries(a.sources || {}).map(([k, s]) =>
        `<div class="src"><span class="${s.ok ? "ok" : "bad"}">●</span><b>${esc(names[k] || k)}</b><span>${esc(s.detail)}</span></div>`);
      return `${ids.length > 1 ? `<div><b>${esc(a.friendly_name)}</b></div>` : ""}
        ${rows.join("") || `<div class="empty">17TRACK has not answered yet. The API key is set in the integration's options.</div>`}`;
    }).join("") || `<div class="empty">—</div>`;
  }
}

if (!customElements.get("package-tracker-panel")) customElements.define("package-tracker-panel", PackageTrackerPanel);
