const assert = require("node:assert/strict");
class Element {
  constructor() { this.children = []; this.style = {}; }
  attachShadow() { return this.shadowRoot = new Element(); }
  append(child) { this.children.push(child); }
  setAttribute(name, value) { this[name] = value; }
  replaceChildren() { this.children = []; }
  labels() { return [this.textContent, ...this.children.flatMap(x => x.labels())].filter(Boolean); }
}
global.HTMLElement = Element;
global.window = {};
global.document = {createElement: () => new Element()};
const registry = new Map();
global.customElements = {get: key => registry.get(key), define: (key,value) => registry.set(key,value)};
require("../custom_components/trimlight_select_plus/trimlight-status.js");
const card = new (registry.get("trimlight-status"))();
card.setConfig({});
const state = (mode, attrs={}) => ({state:mode, attributes:{trimlight_select_plus:true, ...attrs}});
card.hass = {states:{
  "light.example": state("on", {friendly_name:"Roof", effect:"HA: Holiday Chase",
    animation:"CHASE_FORWARD", brightness:153, speed:0, segments:[[255,0,0,1],[0,0,0,2]],last_command:"preview"}),
  "light.side": state("off", {effect:"Stale"}),
  "light.missing": {state:"unavailable", attributes:{}},
  "light.other": {state:"on", attributes:{}}
}, entities:{"light.missing":{platform:"trimlight_select_plus"}}};
assert.deepEqual(card.card.labels(), ["Trimlight","Roof","On","Holiday Chase",
  "Last HA command · chase forward · speed 0 · 60% brightness","light.side","Off · Timer","light.missing","Offline"]);
const strip = card.card.children[1].children.find(c => c.className === "strip");
assert.deepEqual(strip.children.slice(0,4).map(dot => dot.style.color),
  ["rgb(255,0,0)","#344252","#344252","rgb(255,0,0)"]);
card.hass = {states:{"light.example":state("on")}};
assert.ok(card.card.labels().includes("Manual mode · Pattern unknown"));
card.setConfig({entity:"light.other"});
assert.deepEqual(card.card.labels(), ["Trimlight","light.other","Offline"]);
console.log("Status card checks passed");
