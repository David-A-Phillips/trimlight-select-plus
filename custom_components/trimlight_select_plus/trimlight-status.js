// Read-only, no network requests. Only the controller mode is verified on hardware.
(() => {
  const tag = "trimlight-status";
  if (customElements.get(tag)) return;
  const styles = `
    :host { display:block; color:var(--primary-text-color,#202831) }
    ha-card { display:block; padding:18px 20px 4px; font:inherit }
    header { display:flex; align-items:center; gap:9px; font-size:18px; font-weight:500 }
    ha-icon { color:var(--primary-color,#0288d1); --mdc-icon-size:22px }
    section { padding:17px 0 }
    section + section { border-top:1px solid var(--divider-color,#80808036) }
    .line { display:flex; align-items:center; justify-content:space-between; gap:12px }
    .name { font-size:15px; font-weight:600; overflow-wrap:anywhere }
    .pill { flex-shrink:0; padding:4px 10px; border-radius:20px; font-size:12px;
      font-weight:600; color:var(--secondary-text-color,#606773); background:currentColor;
      background:color-mix(in srgb,currentColor 10%,transparent) }
    .on { color:var(--success-color,#15845a) }
    .offline { color:var(--error-color,#ba3c39) }
    .pattern { margin-top:8px; font-size:14px; overflow-wrap:anywhere }
    .sub { color:var(--secondary-text-color,#606773); font-size:12px; margin-top:5px; line-height:1.5 }
    .strip { display:flex; gap:5px; align-items:center; padding:10px 12px;
      background:#152233; border-radius:10px; margin-top:11px; overflow:hidden }
    .bulb { flex:0 0 9px; height:9px; border-radius:50%; background:currentColor;
      box-shadow:0 0 7px color-mix(in srgb,currentColor 42%,transparent) }
  `;
  function add(parent, tag, cls, text) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (text != null) element.textContent = text;
    parent.append(element);
    return element;
  }
  function drawStrip(section, segments) {
    if (!Array.isArray(segments)) return;
    const bulbs = [];
    for (const row of segments.slice(0, 7)) {
      if (!Array.isArray(row) || row.length !== 4 ||
          !row.every(n => Number.isInteger(n) && n >= 0 && n <= 255)) return;
      const [r,g,b,count] = row;
      if (count < 1 || count > 30) return;
      for (let i=0; i<count; i++) bulbs.push(r+g+b ? `rgb(${r},${g},${b})` : "#344252");
    }
    if (!bulbs.length) return;
    const strip = add(section, "div", "strip");
    strip.setAttribute("aria-hidden","true");
    for (let i=0; i<96; i++) add(strip,"span","bulb").style.color = bulbs[i % bulbs.length];
  }
  class TrimlightStatus extends HTMLElement {
    static getStubConfig() { return {}; }
    constructor() {
      super();
      this.attachShadow({mode:"open"});
      add(this.shadowRoot, "style", "", styles);
      this.card = add(this.shadowRoot, "ha-card");
    }
    setConfig(config) {
      this.config = config;
      this.previous = null;
      this.render();
    }
    set hass(value) {
      this.ha = value;
      this.render();
    }
    getCardSize() { return 1 + 3 * (this.previous?.length || 1); }
    render() {
      if (!this.ha || !this.config) return;
      const states = this.ha.states;
      const children = new Set(Object.values(states).map(s => s.attributes.trimlight_child_light).filter(Boolean));
      const ids = this.config.entities || (this.config.entity ? [this.config.entity] :
        Object.keys(states).filter(id => id.startsWith("light.") && !children.has(id) &&
          (states[id].attributes.trimlight_select_plus || this.ha.entities?.[id]?.platform === "trimlight_select_plus")));
      const rows = ids.map(id => states[id]);
      if (this.previous?.length === rows.length && rows.every((s,i) => s === this.previous[i])) return;
      this.previous = rows;
      this.card.replaceChildren();
      const header = add(this.card,"header");
      add(header,"ha-icon").setAttribute("icon","mdi:string-lights");
      add(header,"span","",this.config.title || "Trimlight");
      if (!rows.length) add(this.card,"section","sub","No Trimlight Select Plus lights found.");
      rows.forEach((state,i) => {
        let a = state?.attributes || {};
        const section = add(this.card,"section");
        const line = add(section,"div","line");
        add(line,"span","name",a.friendly_name || ids[i]);
        const active = state?.state === "on";
        const offline = !state || state.state === "unavailable";
        const label = offline ? "Offline" : active ? "On" : state.state === "off" ? "Off · Timer" : "Unknown";
        add(line,"span","pill " + (active ? "on" : offline ? "offline" : ""),label);
        for (const child of a.mirrors || []) {
          const mode = child.mode || "unknown";
          const mismatch = mode !== a.controller_mode;
          add(section,"div",mismatch ? "sub offline" : "sub",
            child.name + " · " + mode + (mismatch && mode !== "offline" ? " · mode mismatch" : ""));
        }
        if (!active) return;
        const historical = !!a.last_pattern;
        if (historical) a = a.last_pattern;
        if (!["preview","saved"].includes(a.last_command)) {
          add(section,"div","sub","Manual mode · Pattern unknown");
          return;
        }
        const title = a.effect && !["off","Custom pattern"].includes(a.effect)
          ? a.effect.replace(/^HA: /,"") : a.color_pattern || "Custom pattern";
        add(section,"div","pattern",a.pattern_name ? a.pattern_name + " · Slot " + a.slot : title);
        drawStrip(section,a.segments);
        const detail = [a.animation?.toLowerCase().replaceAll("_"," ")];
        if (a.animation && a.animation !== "STATIC" && a.speed != null) detail.push("speed " + a.speed);
        const brightness = a.pattern_brightness ?? a.brightness;
        if (brightness != null) detail.push(Math.round(brightness * 100 / 255) + "% brightness");
        add(section,"div","sub",[historical ? "Last HA pattern · unverified" : "Last HA command", ...detail].filter(Boolean).join(" · "));
      });
    }
  }
  customElements.define(tag, TrimlightStatus);
  window.customCards = window.customCards || [];
  window.customCards.push({type:tag, name:"Trimlight Status", preview:true,
    description:"Show Trimlight Select Plus modes and the last patterns sent by Home Assistant."});
})();
