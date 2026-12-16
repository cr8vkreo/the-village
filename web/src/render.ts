import { displayPos, store } from "./store";
import type { Character, Room } from "./types";

const ROOM_STYLE: Record<string, { wall: string; floor: string; light: string }> = {
  office:      { wall: "#3a3426", floor: "#5a4a32", light: "#ffd27a" },
  comms:       { wall: "#22333a", floor: "#34474f", light: "#8fe3ff" },
  research:    { wall: "#26362c", floor: "#3b5141", light: "#b8f5a0" },
  archives:    { wall: "#3a2d22", floor: "#5a4330", light: "#ffcf8a" },
  engineering: { wall: "#3a2a22", floor: "#57402f", light: "#ffb36b" },
  inspection:  { wall: "#2b2f3a", floor: "#424a5a", light: "#d6e2ff" },
  cafeteria:   { wall: "#3a3022", floor: "#5f4b2e", light: "#ffe2a0" },
  server:      { wall: "#1d2630", floor: "#2c3946", light: "#7fd0ff" },
  quarters:    { wall: "#2e2a36", floor: "#463f52", light: "#e6c8ff" },
};

export interface Geometry { pad: number; top: number; unit: number; floorH: number; W: number; H: number; }

let rockCache: HTMLCanvasElement | null = null;
let rockKey = "";

export function geometry(canvas: HTMLCanvasElement): Geometry | null {
  const L = store.layout;
  if (!L) return null;
  const W = canvas.width, H = canvas.height;
  const pad = Math.round(W * 0.02);
  const top = Math.round(H * 0.08);
  const unitW = (W - 2 * pad) / L.width;
  const floorH = Math.min(unitW * 5.2, (H - top - pad) / L.floors);
  const unit = Math.min(unitW, floorH / 4.2);
  const worldW = unit * L.width;
  return { pad: Math.round((W - worldW) / 2), top, unit, floorH, W, H };
}

export function worldToScreen(g: Geometry, floor: number, x: number): { sx: number; sy: number } {
  return { sx: g.pad + x * g.unit, sy: g.top + floor * g.floorH + g.floorH - g.floorH * 0.1 };
}

function seeded(seed: number) {
  let s = seed >>> 0;
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
}

function rock(g: Geometry): HTMLCanvasElement {
  const key = `${g.W}x${g.H}`;
  if (rockCache && rockKey === key) return rockCache;
  const c = document.createElement("canvas");
  c.width = g.W; c.height = g.H;
  const ctx = c.getContext("2d")!;
  const grad = ctx.createLinearGradient(0, 0, 0, g.H);
  grad.addColorStop(0, "#3b2f24"); grad.addColorStop(1, "#1c1510");
  ctx.fillStyle = grad; ctx.fillRect(0, 0, g.W, g.H);
  const rnd = seeded(42);
  for (let i = 0; i < (g.W * g.H) / 900; i++) {
    const shade = 30 + Math.floor(rnd() * 40);
    ctx.fillStyle = `rgba(${shade + 30},${shade + 18},${shade},${0.25 + rnd() * 0.3})`;
    const r = 1 + rnd() * 3 * (g.W / 1400);
    ctx.beginPath(); ctx.arc(rnd() * g.W, g.top + rnd() * (g.H - g.top), r, 0, Math.PI * 2); ctx.fill();
  }
  // surface strip
  const sky = ctx.createLinearGradient(0, 0, 0, g.top);
  sky.addColorStop(0, "#14202b"); sky.addColorStop(1, "#2a3a2a");
  ctx.fillStyle = sky; ctx.fillRect(0, 0, g.W, g.top);
  ctx.fillStyle = "#4a3b22"; ctx.fillRect(0, g.top - g.unit * 0.5, g.W, g.unit * 0.5);
  rockCache = c; rockKey = key;
  return c;
}

function roomRect(g: Geometry, r: Room) {
  const x = g.pad + r.x0 * g.unit, w = (r.x1 - r.x0) * g.unit;
  const y = g.top + r.floor * g.floorH + g.floorH * 0.06, h = g.floorH * 0.88;
  return { x, y, w, h };
}

export function draw(canvas: HTMLCanvasElement, now: number): void {
  const ctx = canvas.getContext("2d")!;
  const g = geometry(canvas);
  if (!g || !store.layout) return;
  const L = store.layout;
  ctx.drawImage(rock(g), 0, 0);

  // title on surface
  ctx.fillStyle = "#d9c38a";
  ctx.font = `bold ${Math.round(g.top * 0.38)}px "Courier New", monospace`;
  ctx.textBaseline = "middle";
  ctx.fillText("THE VAULT", g.pad, g.top * 0.42);
  if (store.clock) {
    ctx.textAlign = "right";
    ctx.fillText(store.clock.label + (store.paused ? "  [PAUSED]" : ""), g.W - g.pad, g.top * 0.42);
    ctx.textAlign = "left";
  }

  // elevator shaft
  const ex = g.pad + (L.elevator_x - L.elevator_half_width) * g.unit;
  const ew = L.elevator_half_width * 2 * g.unit;
  ctx.fillStyle = "#15191d";
  ctx.fillRect(ex, g.top, ew, L.floors * g.floorH);
  ctx.strokeStyle = "#5c636b"; ctx.lineWidth = Math.max(1, g.unit * 0.08);
  for (const fx of [ex + ew * 0.15, ex + ew * 0.85]) {
    ctx.beginPath(); ctx.moveTo(fx, g.top); ctx.lineTo(fx, g.top + L.floors * g.floorH); ctx.stroke();
  }
  for (let f = 0; f < L.floors; f++) {
    const y = g.top + f * g.floorH + g.floorH * 0.94;
    ctx.fillStyle = "#3d434a"; ctx.fillRect(ex - g.unit * 0.6, y, ew + g.unit * 1.2, g.floorH * 0.06);
  }

  const minute = store.clock?.minute_of_day ?? 720;
  const night = minute < 360 || minute >= 1320;

  for (const r of L.rooms) drawRoom(ctx, g, r, now, night);
  drawElevatorCars(ctx, g, now);

  // characters (sorted so selected is on top)
  const ids = [...store.runtime.keys()].sort((a, b) =>
    (store.selected?.id === a ? 1 : 0) - (store.selected?.id === b ? 1 : 0));
  for (const id of ids) {
    const ch = store.characters.get(id);
    if (ch) drawCharacter(ctx, g, ch, now);
  }

  if (store.paused) {
    ctx.fillStyle = "rgba(0,0,0,0.35)"; ctx.fillRect(0, g.top, g.W, g.H - g.top);
    ctx.fillStyle = "#ffcf5a"; ctx.textAlign = "center";
    ctx.font = `bold ${Math.round(g.unit * 1.6)}px "Courier New", monospace`;
    ctx.fillText("SIMULATION PAUSED", g.W / 2, g.top + g.floorH * 0.5);
    ctx.textAlign = "left";
  }
}

function drawRoom(ctx: CanvasRenderingContext2D, g: Geometry, r: Room, now: number, night: boolean) {
  const { x, y, w, h } = roomRect(g, r);
  const st = ROOM_STYLE[r.kind] ?? ROOM_STYLE.office;
  const sel = store.selected?.kind === "room" && store.selected.id === r.id;
  const hov = store.hover?.kind === "room" && store.hover.id === r.id;
  // frame
  ctx.fillStyle = "#6b7078"; ctx.fillRect(x - g.unit * 0.25, y - g.unit * 0.25, w + g.unit * 0.5, h + g.unit * 0.5);
  // interior
  const grad = ctx.createLinearGradient(0, y, 0, y + h);
  grad.addColorStop(0, st.wall); grad.addColorStop(0.82, st.wall); grad.addColorStop(0.82, st.floor); grad.addColorStop(1, st.floor);
  ctx.fillStyle = grad; ctx.fillRect(x, y, w, h);
  // ceiling lights
  const lightOn = !(night && r.kind !== "server" && r.kind !== "office");
  for (let i = 1; i <= 3; i++) {
    const lx = x + (w * i) / 4;
    ctx.fillStyle = lightOn ? st.light : "#555";
    ctx.fillRect(lx - g.unit * 0.8, y + g.unit * 0.15, g.unit * 1.6, g.unit * 0.18);
    if (lightOn) {
      const cone = ctx.createRadialGradient(lx, y, 0, lx, y, h * 0.9);
      cone.addColorStop(0, hexA(st.light, 0.18)); cone.addColorStop(1, hexA(st.light, 0));
      ctx.fillStyle = cone; ctx.fillRect(x, y, w, h);
    }
  }
  drawFurniture(ctx, g, r, x, y, w, h, now);
  // header plate
  const occ = store.occupancy[r.id]?.length ?? 0;
  const label = `${r.name.toUpperCase()}  ${occ}/${r.capacity}`;
  ctx.font = `bold ${Math.max(9, Math.round(g.unit * 0.62))}px "Courier New", monospace`;
  const tw = ctx.measureText(label).width + g.unit;
  ctx.fillStyle = "rgba(10,12,14,0.75)"; ctx.fillRect(x + g.unit * 0.3, y + g.unit * 0.45, tw, g.unit * 0.95);
  ctx.fillStyle = "#e8d9a8"; ctx.textBaseline = "middle";
  ctx.fillText(label, x + g.unit * 0.8, y + g.unit * 0.93);
  if (!lightOn) { ctx.fillStyle = "rgba(0,0,20,0.35)"; ctx.fillRect(x, y, w, h); }
  if (sel || hov) {
    ctx.strokeStyle = sel ? "#ffd35a" : "rgba(255,211,90,0.5)"; ctx.lineWidth = Math.max(2, g.unit * 0.15);
    ctx.strokeRect(x - g.unit * 0.25, y - g.unit * 0.25, w + g.unit * 0.5, h + g.unit * 0.5);
  }
}

function drawFurniture(ctx: CanvasRenderingContext2D, g: Geometry, r: Room, x: number, y: number, w: number, h: number, now: number) {
  const u = g.unit, floorY = y + h * 0.82;
  const blink = Math.floor(now / 400);
  switch (r.kind) {
    case "office": {
      ctx.fillStyle = "#2a2f36"; ctx.fillRect(x + w * 0.35, y + h * 0.2, w * 0.3, h * 0.33);
      ctx.fillStyle = "#3fa06a"; ctx.fillRect(x + w * 0.36, y + h * 0.22, w * 0.28, h * 0.29);
      ctx.fillStyle = "#1c3"; ctx.globalAlpha = 0.5;
      for (let i = 0; i < 5; i++) ctx.fillRect(x + w * 0.38, y + h * (0.25 + i * 0.05), w * (0.1 + ((i * 7) % 5) * 0.03), u * 0.12);
      ctx.globalAlpha = 1;
      ctx.fillStyle = "#6b4a2b"; ctx.fillRect(x + w * 0.38, floorY - u * 1.3, w * 0.24, u * 0.35);
      ctx.fillRect(x + w * 0.39, floorY - u * 1.0, u * 0.3, u); ctx.fillRect(x + w * 0.6, floorY - u * 1.0, u * 0.3, u);
      break;
    }
    case "comms": {
      for (let i = 0; i < 4; i++) {
        const sx = x + w * (0.1 + i * 0.21);
        ctx.fillStyle = "#11181c"; ctx.fillRect(sx, y + h * 0.22, w * 0.17, h * 0.26);
        ctx.fillStyle = (blink + i) % 3 === 0 ? "#6fe3ff" : "#2d8fb0";
        for (let l = 0; l < 4; l++) ctx.fillRect(sx + u * 0.3, y + h * (0.26 + l * 0.05), w * 0.17 * (0.3 + ((l + i) % 3) * 0.2), u * 0.12);
      }
      ctx.fillStyle = "#3b4a52"; ctx.fillRect(x + w * 0.08, floorY - u * 1.2, w * 0.84, u * 0.3);
      break;
    }
    case "research": case "engineering": case "inspection": {
      r.spots.forEach((sx, i) => {
        const px = g.pad + sx * u;
        ctx.fillStyle = "#5b4330"; ctx.fillRect(px - u * 1.4, floorY - u * 1.25, u * 2.8, u * 0.3);
        ctx.fillRect(px - u * 1.3, floorY - u * 0.95, u * 0.2, u * 0.95); ctx.fillRect(px + u * 1.1, floorY - u * 0.95, u * 0.2, u * 0.95);
        ctx.fillStyle = "#1a1f24"; ctx.fillRect(px - u * 0.9, floorY - u * 2.5, u * 1.8, u * 1.15);
        const glow = r.kind === "research" ? "#9be58a" : r.kind === "engineering" ? "#ffb36b" : "#c9d6ff";
        ctx.fillStyle = (blink + i) % 5 === 0 ? "#fff" : glow; ctx.globalAlpha = 0.75;
        ctx.fillRect(px - u * 0.8, floorY - u * 2.4, u * 1.6, u * 0.95); ctx.globalAlpha = 1;
      });
      if (r.kind === "engineering") { ctx.fillStyle = "#6c6f73"; ctx.fillRect(x + w * 0.02, y + h * 0.25, u * 0.6, h * 0.45); }
      break;
    }
    case "archives": {
      for (let i = 0; i < 5; i++) {
        const sx = x + w * (0.04 + i * 0.195);
        ctx.fillStyle = "#4a3322"; ctx.fillRect(sx, y + h * 0.18, w * 0.15, h * 0.64);
        for (let s = 0; s < 4; s++) {
          const sy = y + h * (0.22 + s * 0.15);
          for (let b = 0; b < 7; b++) {
            ctx.fillStyle = ["#8a3b2b", "#2b5a8a", "#7a7a2b", "#3b7a4a", "#6a4a8a"][(b + s + i) % 5];
            ctx.fillRect(sx + u * 0.15 + b * (w * 0.019), sy, w * 0.015, h * 0.11);
          }
        }
      }
      break;
    }
    case "cafeteria": {
      for (let i = 0; i < 3; i++) {
        const tx = x + w * (0.18 + i * 0.32);
        ctx.fillStyle = "#7a5a34"; ctx.fillRect(tx - u * 1.6, floorY - u * 1.15, u * 3.2, u * 0.28);
        ctx.fillRect(tx - u * 0.15, floorY - u * 0.9, u * 0.3, u * 0.9);
        ctx.fillStyle = "#ddd"; ctx.fillRect(tx - u * 0.6, floorY - u * 1.35, u * 0.4, u * 0.2);
      }
      ctx.fillStyle = "#b8b8b8"; ctx.fillRect(x + w * 0.02, y + h * 0.25, u * 1.4, h * 0.57);
      break;
    }
    case "server": {
      const up = store.ollamaReachable;
      const active = store.inference?.active.length ?? 0;
      for (let i = 0; i < 5; i++) {
        const rx = x + w * (0.06 + i * 0.18);
        ctx.fillStyle = "#101418"; ctx.fillRect(rx, y + h * 0.18, w * 0.13, h * 0.64);
        for (let l = 0; l < 8; l++) {
          let c = up === null ? "#666" : up ? "#3cff6e" : "#ff4a3c";
          if (up && i < 2 && l < 4 && i < active) c = (blink + l) % 2 ? "#ffe14a" : "#3cff6e";
          ctx.fillStyle = (blink + l + i) % 4 === 0 && up ? "#0b3" : c;
          ctx.fillRect(rx + u * 0.25, y + h * (0.22 + l * 0.07), u * 0.25, u * 0.18);
        }
      }
      break;
    }
    case "quarters": {
      for (let i = 0; i < 4; i++) {
        const bx = x + w * (0.05 + i * 0.24);
        ctx.fillStyle = "#4b4f5e"; ctx.fillRect(bx, floorY - u * 0.9, w * 0.19, u * 0.6);
        ctx.fillStyle = "#c9c2d8"; ctx.fillRect(bx + u * 0.2, floorY - u * 1.1, u * 0.9, u * 0.3);
        ctx.fillStyle = "#4b4f5e"; ctx.fillRect(bx, y + h * 0.3, w * 0.19, u * 0.5);
      }
      break;
    }
  }
}

function drawElevatorCars(ctx: CanvasRenderingContext2D, g: Geometry, now: number) {
  const L = store.layout!;
  for (const id of store.runtime.keys()) {
    const p = displayPos(id, now);
    const inShaft = Math.abs(p.x - L.elevator_x) < 0.05 && Math.abs(p.floor - Math.round(p.floor)) > 0.01;
    if (!inShaft) continue;
    const { sx, sy } = worldToScreen(g, p.floor, p.x);
    const cw = g.unit * 2.4, ch = g.floorH * 0.7;
    ctx.fillStyle = "rgba(120,130,140,0.35)"; ctx.fillRect(sx - cw / 2, sy - ch, cw, ch);
    ctx.strokeStyle = "#9aa3ad"; ctx.lineWidth = 2; ctx.strokeRect(sx - cw / 2, sy - ch, cw, ch);
  }
}

const STATE_ICON: Record<string, string> = {
  waiting_for_assignment: "⏳", taking_break: "☕", working: "⚙", researching: "🔎", blocked: "⛔",
  waiting_for_model: "⌛", reporting: "📋", awaiting_approval: "✋", socializing: "💬",
};

export function charBox(g: Geometry, id: string, now: number) {
  const p = displayPos(id, now);
  const { sx, sy } = worldToScreen(g, p.floor, p.x);
  const hgt = g.floorH * 0.5;
  return { sx, sy, w: hgt * 0.45, h: hgt, p };
}

function drawCharacter(ctx: CanvasRenderingContext2D, g: Geometry, ch: Character, now: number) {
  const rt = store.runtime.get(ch.id)!;
  const { sx, sy, h, p } = charBox(g, ch.id, now);
  const a = ch.appearance;
  const s = h / 10; // body unit
  const walking = p.moving;
  const phase = walking ? Math.sin(now / 110 + ch.id.length) : 0;
  const face = rt.facing >= 0 ? 1 : -1;
  const sel = store.selected?.kind === "character" && store.selected.id === ch.id;
  const hov = store.hover?.kind === "character" && store.hover.id === ch.id;

  ctx.save();
  ctx.fillStyle = "rgba(0,0,0,0.35)";
  ctx.beginPath(); ctx.ellipse(sx, sy, s * 2.2, s * 0.5, 0, 0, Math.PI * 2); ctx.fill();
  if (sel || hov) {
    ctx.strokeStyle = sel ? "#ffd35a" : "rgba(255,211,90,0.6)"; ctx.lineWidth = Math.max(2, s * 0.35);
    ctx.beginPath(); ctx.ellipse(sx, sy, s * 2.8, s * 0.8, 0, 0, Math.PI * 2); ctx.stroke();
  }
  // legs
  ctx.fillStyle = shade(a.suit, -0.3);
  ctx.fillRect(sx - s * 1.1 + phase * s * 0.6, sy - s * 3.2, s * 0.9, s * 3.2);
  ctx.fillRect(sx + s * 0.2 - phase * s * 0.6, sy - s * 3.2, s * 0.9, s * 3.2);
  ctx.fillStyle = "#2a2522";
  ctx.fillRect(sx - s * 1.2 + phase * s * 0.6, sy - s * 0.5, s * 1.2, s * 0.5);
  ctx.fillRect(sx + s * 0.1 - phase * s * 0.6, sy - s * 0.5, s * 1.2, s * 0.5);
  // body
  ctx.fillStyle = a.suit;
  roundRect(ctx, sx - s * 1.5, sy - s * 7, s * 3, s * 4.1, s * 0.7); ctx.fill();
  ctx.fillStyle = a.accent;
  ctx.fillRect(sx - s * 1.5, sy - s * 3.9, s * 3, s * 0.4);           // belt
  ctx.fillRect(sx - s * 0.25, sy - s * 7, s * 0.5, s * 3.1);          // zip stripe
  if (ch.is_overseer) { ctx.fillStyle = "#e0b040"; ctx.fillRect(sx - s * 1.5, sy - s * 7, s * 3, s * 0.5); }
  // arms
  ctx.fillStyle = shade(a.suit, -0.12);
  ctx.fillRect(sx - s * 2.1, sy - s * 6.6 - phase * s * 0.3, s * 0.7, s * 3);
  ctx.fillRect(sx + s * 1.4, sy - s * 6.6 + phase * s * 0.3, s * 0.7, s * 3);
  ctx.fillStyle = a.skin;
  ctx.fillRect(sx - s * 2.1, sy - s * 3.7 - phase * s * 0.3, s * 0.7, s * 0.6);
  ctx.fillRect(sx + s * 1.4, sy - s * 3.7 + phase * s * 0.3, s * 0.7, s * 0.6);
  // head
  const hy = sy - s * 8.4;
  ctx.fillStyle = a.skin;
  ctx.beginPath(); ctx.arc(sx, hy, s * 1.45, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = a.hair;
  ctx.beginPath(); ctx.arc(sx, hy - s * 0.35, s * 1.5, Math.PI, 0); ctx.fill();
  if (a.hair_style === "long") ctx.fillRect(sx - s * 1.5 * face, hy - s * 0.4, s * 0.8 * face, s * 2.2);
  if (a.hair_style === "bun") { ctx.beginPath(); ctx.arc(sx - s * 1.1 * face, hy - s * 1.4, s * 0.7, 0, Math.PI * 2); ctx.fill(); }
  ctx.fillStyle = "#1a1a1a";
  ctx.fillRect(sx + s * 0.55 * face - s * 0.15, hy - s * 0.1, s * 0.3, s * 0.35);
  // name label
  const first = ch.is_overseer ? "OVERSEER" : ch.name.split(" ")[0];
  ctx.font = `${sel ? "bold " : ""}${Math.max(9, Math.round(s * 1.5))}px "Courier New", monospace`;
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  const tw = ctx.measureText(first).width;
  ctx.fillStyle = "rgba(0,0,0,0.6)"; ctx.fillRect(sx - tw / 2 - 3, sy + s * 0.5, tw + 6, s * 1.8);
  ctx.fillStyle = ch.is_overseer ? "#ffd35a" : "#f0ead6"; ctx.fillText(first, sx, sy + s * 0.65);
  // state icon / bubble
  const icon = rt.bubble === "wave" ? "👋" : STATE_ICON[rt.state];
  if (icon) {
    const by = hy - s * 3.6, br = s * 1.5;
    ctx.fillStyle = rt.bubble ? "#fffbe6" : "rgba(20,24,28,0.75)";
    roundRect(ctx, sx - br, by - br, br * 2, br * 1.9, br * 0.5); ctx.fill();
    if (rt.bubble) { ctx.beginPath(); ctx.moveTo(sx - s * 0.4, by + br * 0.85); ctx.lineTo(sx, by + br * 1.5); ctx.lineTo(sx + s * 0.4, by + br * 0.85); ctx.fill(); }
    ctx.font = `${Math.round(br * 1.25)}px sans-serif`; ctx.textBaseline = "middle";
    ctx.fillText(icon, sx, by - br * 0.02);
  }
  ctx.restore();
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function shade(hex: string, amt: number): string {
  const n = parseInt(hex.replace("#", ""), 16);
  const f = (v: number) => Math.max(0, Math.min(255, Math.round(v + 255 * amt)));
  return `rgb(${f((n >> 16) & 255)},${f((n >> 8) & 255)},${f(n & 255)})`;
}

function hexA(hex: string, a: number): string {
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

/** What is under the mouse (characters win over rooms). */
export function hitTest(canvas: HTMLCanvasElement, px: number, py: number, now: number): { kind: "character" | "room"; id: string } | null {
  const g = geometry(canvas);
  if (!g || !store.layout) return null;
  let best: { id: string; d: number } | null = null;
  for (const id of store.runtime.keys()) {
    const b = charBox(g, id, now);
    if (px >= b.sx - b.w * 0.75 && px <= b.sx + b.w * 0.75 && py >= b.sy - b.h * 1.05 && py <= b.sy + b.h * 0.2) {
      const d = Math.abs(px - b.sx);
      if (!best || d < best.d) best = { id, d };
    }
  }
  if (best) return { kind: "character", id: best.id };
  for (const r of store.layout.rooms) {
    const { x, y, w, h } = roomRect(g, r);
    if (px >= x && px <= x + w && py >= y && py <= y + h) return { kind: "room", id: r.id };
  }
  return null;
}
