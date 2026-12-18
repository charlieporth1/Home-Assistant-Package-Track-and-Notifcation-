/* Package Tracker card: deliveries tracked by 17TRACK. No build step, no dependencies. */
const CARD_VERSION = "2.0.0";

const STATUS = {
  not_found: { label: "Waiting for carrier", icon: "mdi:package-variant", color: "var(--secondary-text-color)", step: 0 },
  info_received: { label: "Label created", icon: "mdi:label-outline", color: "var(--info-color, #039be5)", step: 0 },
  in_transit: { label: "On the way", icon: "mdi:truck-fast", color: "var(--info-color, #039be5)", step: 1 },
  available_for_pickup: { label: "Ready for pickup", icon: "mdi:store-marker", color: "var(--warning-color, #ff9800)", step: 2 },
  out_for_delivery: { label: "Out for delivery", icon: "mdi:truck-delivery", color: "var(--warning-color, #ff9800)", step: 2 },
  delivered: { label: "Delivered", icon: "mdi:package-variant-closed-check", color: "var(--success-color, #43a047)", step: 3 },
  exception: { label: "Problem", icon: "mdi:alert-circle", color: "var(--error-color, #db4437)", step: 2 },
};
const STEPS = ["Label created", "On the way", "Out for delivery", "Delivered"];

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function trackingLink(p) {
  const n = encodeURIComponent(p.tracking_number || "");
  return n ? `https://t.17track.net/en#nums=${n}` : null;
}

function when(iso, hass) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return esc(iso);
  const lang = hass?.locale?.language || navigator.language;
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  const tomorrow = new Date(today.getTime() + 864e5).toDateString() === d.toDateString();
  const hasTime = /T\d\d:/.test(iso);
  if (sameDay) return hasTime ? `today ${d.toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit" })}` : "today";
  if (tomorrow) return "tomorrow";
  return d.toLocaleDateString(lang, { weekday: "short", month: "short", day: "numeric" });
}

export function findPackagesEntity(hass) {
  return Object.keys(hass?.states || {}).find((id) => id.startsWith("sensor.") && hass.states[id].attributes?.package_tracker);
}

class PackageTrackerCard extends HTMLElement {
  static getStubConfig(hass) {
    return { entity: findPackagesEntity(hass) || "sensor.package_tracker_packages" };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", selector: { entity: { domain: "sensor", integration: "package_tracker" } } },
        { name: "title", selector: { text: {} } },
        { name: "show_delivered", default: true, selector: { boolean: {} } },
        { name: "show_actions", default: true, selector: { boolean: {} } },
        { name: "max_items", default: 10, selector: { number: { min: 1, max: 50, mode: "box" } } },
      ],
    };
  }

  setConfig(config) {
    this._config = { show_delivered: true, show_actions: true, max_items: 10, ...config };
    this._last = undefined;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const id = this._entityId();
    const state = id ? hass.states[id] : undefined;
    // Only redraw when our sensor changed: hass is replaced on every state change in the house.
    if (state === this._last && this.shadowRoot) return;
    this._last = state;
    this._render();
  }

  getCardSize() {
    const n = this._last?.attributes?.packages?.length || 1;
    return 2 + Math.min(n, this._config?.max_items || 10) * 2;
  }

  _entityId() {
    return this._config?.entity || findPackagesEntity(this._hass);
  }

  _call(service, data = {}) {
    const entry = this._last?.attributes?.config_entry_id;
    return this._hass.callService("package_tracker", service, entry ? { config_entry_id: entry, ...data } : data);
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const cfg = this._config || {};
    const st = this._last;
    if (!st) {
      this.shadowRoot.innerHTML = `${STYLE}<ha-card><div class="empty">No Package Tracker sensor found.
        Add the Package Tracker integration, or set <code>entity</code>.</div></ha-card>`;
      return;
    }
    const a = st.attributes;
    let pkgs = a.packages || [];
    if (!cfg.show_delivered) pkgs = pkgs.filter((p) => p.status !== "delivered");
    const shown = pkgs.slice(0, cfg.max_items);
    const count = (s) => (a.packages || []).filter((p) => s.includes(p.status)).length;
    const chips = [
      ["Out for delivery", count(["out_for_delivery"]), "out_for_delivery"],
      ["Ready for pickup", count(["available_for_pickup"]), "available_for_pickup"],
      ["On the way", count(["info_received", "in_transit"]), "in_transit"],
      ["Waiting", count(["not_found"]), "not_found"],
      ["Problems", count(["exception"]), "exception"],
      ["Delivered", count(["delivered"]), "delivered"],
    ].filter(([, n]) => n);
    const failing = Object.entries(a.sources || {}).filter(([, s]) => !s.ok);

    this.shadowRoot.innerHTML = `${STYLE}
      <ha-card>
        <div class="head">
          <div class="title"><ha-icon icon="mdi:package-variant-closed"></ha-icon>${esc(cfg.title || "Packages")}</div>
          ${cfg.show_actions ? `<div class="actions">
            <ha-icon-button class="announce" label="Announce" title="Announce on speakers"><ha-icon icon="mdi:account-voice"></ha-icon></ha-icon-button>
            <ha-icon-button class="refresh" label="Check now" title="Check now"><ha-icon icon="mdi:refresh"></ha-icon></ha-icon-button>
          </div>` : ""}
        </div>
        ${chips.length ? `<div class="chips">${chips.map(([l, n, s]) =>
          `<span class="chip" style="--c:${STATUS[s].color}">${n} ${esc(l)}</span>`).join("")}</div>` : ""}
        ${a.pending_announcements?.length ? `<div class="pending"><ha-icon icon="mdi:bell-badge"></ha-icon>
          ${a.pending_announcements.length} announcement${a.pending_announcements.length > 1 ? "s" : ""} waiting (quiet hours)
          ${cfg.show_actions ? `<a class="play">Play now</a>` : ""}</div>` : ""}
        ${failing.map(([n, s]) => `<div class="warn"><ha-icon icon="mdi:alert"></ha-icon>${esc(n === "17track" ? "17TRACK" : n)}: ${esc(s.detail)}</div>`).join("")}
        <div class="list">
          ${shown.length ? shown.map((p) => this._pkg(p)).join("") : `<div class="empty">No packages on the way.</div>`}
          ${pkgs.length > shown.length ? `<div class="more">${pkgs.length - shown.length} more</div>` : ""}
        </div>
      </ha-card>`;
    const root = this.shadowRoot;
    root.querySelector(".announce")?.addEventListener("click", () => this._call("announce_summary"));
    root.querySelector(".refresh")?.addEventListener("click", () => this._call("refresh"));
    root.querySelector(".play")?.addEventListener("click", () => this._call("announce_pending"));
  }

  _pkg(p) {
    const s = STATUS[p.status] || STATUS.not_found;
    const link = trackingLink(p);
    const title = p.name || (p.carrier ? `${p.carrier} package` : "Package");
    const sub = p.location ? esc(p.location) : "";
    let eta = "";
    if (p.status === "delivered") eta = `Delivered ${when(p.delivered_at, this._hass)}`;
    else if (p.status === "out_for_delivery") eta = "Arriving today";
    else if (p.eta) eta = `Expected ${when(p.eta, this._hass)}`;
    const steps = STEPS.map((label, i) =>
      `<span class="step ${i <= s.step ? "done" : ""} ${p.status === "exception" && i === s.step ? "bad" : ""}" title="${label}"></span>`).join("");
    return `<div class="pkg" style="--c:${s.color}">
      <ha-icon class="icon" icon="${s.icon}"></ha-icon>
      <div class="body">
        <div class="row"><span class="name">${esc(title)}</span><span class="status">${esc(s.label)}</span></div>
        ${sub ? `<div class="sub">${sub}</div>` : ""}
        <div class="steps">${steps}</div>
        <div class="meta">
          ${eta ? `<span>${esc(eta)}</span>` : ""}
          ${p.detail && p.detail !== title ? `<span class="detail">${esc(p.detail)}</span>` : ""}
          ${link ? `<a href="${esc(link)}" target="_blank" rel="noreferrer">${esc(p.carrier || "Track")} ${esc(p.tracking_number)}</a>` : ""}
        </div>
      </div>
    </div>`;
  }
}

const STYLE = `<style>
  :host { display: block; }
  ha-card { padding: 12px 16px 8px; container-type: inline-size; }
  .head { display: flex; align-items: center; justify-content: space-between; }
  .title { display: flex; align-items: center; gap: 8px; font-size: 1.2em; font-weight: 500; }
  .actions { display: flex; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 4px; }
  .chip { border: 1px solid var(--c); color: var(--c); border-radius: 12px; padding: 1px 10px; font-size: .85em; }
  .pending, .warn { display: flex; align-items: center; gap: 6px; font-size: .9em; margin: 6px 0; }
  .pending { color: var(--warning-color, #ff9800); }
  .warn { color: var(--error-color, #db4437); }
  .pending a { margin-left: auto; cursor: pointer; text-decoration: underline; }
  .pkg { display: flex; gap: 12px; padding: 10px 0; border-top: 1px solid var(--divider-color); }
  .pkg:first-child { border-top: none; }
  .icon { color: var(--c); flex: none; margin-top: 2px; }
  .body { flex: 1; min-width: 0; }
  .row { display: flex; justify-content: space-between; gap: 8px; }
  .name { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .status { color: var(--c); font-size: .9em; white-space: nowrap; }
  .sub, .meta { color: var(--secondary-text-color); font-size: .85em; }
  .meta { display: flex; flex-wrap: wrap; gap: 4px 12px; }
  .detail { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%; }
  .meta a { color: var(--primary-color); text-decoration: none; }
  .steps { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; margin: 6px 0 4px; }
  .step { height: 4px; border-radius: 2px; background: var(--divider-color); }
  .step.done { background: var(--c); }
  .step.bad { background: var(--error-color, #db4437); }
  .empty, .more { color: var(--secondary-text-color); padding: 12px 0; text-align: center; }
  ha-icon-button { --mdc-icon-button-size: 44px; }
  .meta a { padding: 4px 0; }
  /* Phones and narrow columns: status under the name, chips scroll sideways, bigger touch targets. */
  @container (max-width: 420px) {
    ha-card { padding: 10px 12px 6px; }
    .row { flex-direction: column; gap: 0; }
    .name { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
    .chips { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch; }
    .chip { white-space: nowrap; padding: 4px 12px; }
    .pkg { gap: 10px; padding: 12px 0; }
    .meta { flex-direction: column; gap: 2px; }
    .detail { white-space: normal; }
    .pending a { padding: 8px 0 8px 12px; }
  }
</style>`;

if (!customElements.get("package-tracker-card")) {
  customElements.define("package-tracker-card", PackageTrackerCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "package-tracker-card",
    name: "Package Tracker",
    description: "Deliveries tracked by 17TRACK, with announce and refresh buttons.",
    preview: true,
    documentationURL: "https://github.com/charlieporth1/ha-shop-app",
  });
  console.info(`%c PACKAGE-TRACKER-CARD %c ${CARD_VERSION} `, "background:#2e7d6b;color:#fff", "");
}
