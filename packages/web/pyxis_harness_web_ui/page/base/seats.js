import { toast } from "./dom.js";
import { on } from "./events.js";
import { T } from "./i18n.js";

export const BUILT_IN = "web-ui";
const occupants = {};
const seats = {};
function chosen(name) {
  if (new URLSearchParams(location.search).get("seats") === "default") return BUILT_IN;
  return window.__PYH_BOOT__?.seats?.[name] || BUILT_IN;
}
function settle(name, owner = chosen(name)) {
  const seat = seats[name];
  const occupant = (occupants[name] || []).find((o) => o.owner === owner);
  if (!seat || seat.owner || !occupant) return;
  seat.owner = owner;
  try {
    occupant.mount(seat.el);
  } catch (err) {
    console.error(err);
    seat.el.innerHTML = "";
    seat.owner = null;
    if (owner !== BUILT_IN) {
      toast(T.seatFailed(owner, name));
      settle(name, BUILT_IN);
    }
  }
}
export function occupy(owner, spec, mount) {
  const occupant = { owner, label: spec.label || owner, mount };
  occupants[spec.seat] ||= [];
  occupants[spec.seat].push(occupant);
  settle(spec.seat);
  return () => {
    const list = occupants[spec.seat];
    const i = list.indexOf(occupant);
    if (i >= 0) list.splice(i, 1);
  };
}
export function seatList() {
  return Object.keys(occupants).map((name) => ({
    seat: name,
    chosen: chosen(name),
    occupants: occupants[name].map(({ owner, label }) => ({ owner, label })),
  }));
}
export function seatAt(name, el) {
  seats[name] = { el, owner: null };
  settle(name);
}

export function wire() {
  on("ready", () => {
    for (const name of Object.keys(seats)) settle(name, BUILT_IN);
  });
}
