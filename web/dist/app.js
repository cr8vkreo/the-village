"use strict";
(() => {
  // src/api.ts
  async function call(method, url, body) {
    const res = await fetch(url, {
      method,
      headers: body !== void 0 ? { "Content-Type": "application/json" } : void 0,
      body: body !== void 0 ? JSON.stringify(body) : void 0
    });
    const text = await res.text();
    const data = text ? JSON.parse(text) : {};
    if (!res.ok) throw new Error(data && data.error || `HTTP ${res.status}`);
    return data;
  }
  var api = {
    get: (url) => call("GET", url),
    post: (url, body) => call("POST", url, body ?? {}),
    put: (url, body) => call("PUT", url, body),
    del: (url) => call("DELETE", url)
  };

  // src/store.ts
  var store = {
    layout: null,
    characters: /* @__PURE__ */ new Map(),
    runtime: /* @__PURE__ */ new Map(),
    motion: /* @__PURE__ */ new Map(),
    occupancy: {},
    clock: null,
    paused: false,
    inferencePaused: false,
    inference: null,
    ollamaReachable: null,
    events: [],
    roles: [],
    selected: null,
    hover: null,
    connected: false,
    tickInterval: 500,
    listeners: /* @__PURE__ */ new Set()
  };
  function emit(what) {
    for (const fn of store.listeners) fn(what);
  }
  function displayPos(id, now) {
    const m = store.motion.get(id);
    const rt = store.runtime.get(id);
    if (!m || !rt) return { floor: rt?.floor ?? 0, x: rt?.x ?? 0, moving: false };
    const a = Math.min(1, Math.max(0, (now - m.t0) / store.tickInterval));
    const floor = m.fromFloor + (m.toFloor - m.fromFloor) * a;
    const x = m.fromX + (m.toX - m.fromX) * a;
    const moving = Math.abs(m.toX - m.fromX) > 1e-3 || Math.abs(m.toFloor - m.fromFloor) > 1e-3;
    return { floor, x, moving };
  }
  function applyRuntime(list, now) {
    const seen = /* @__PURE__ */ new Set();
    for (const rt of list) {
      seen.add(rt.id);
      const cur = displayPos(rt.id, now);
      const had = store.runtime.has(rt.id);
      store.motion.set(rt.id, {
        fromFloor: had ? cur.floor : rt.floor,
        fromX: had ? cur.x : rt.x,
        toFloor: rt.floor,
        toX: rt.x,
        t0: now
      });
      store.runtime.set(rt.id, rt);
    }
    for (const id of [...store.runtime.keys()]) if (!seen.has(id)) {
      store.runtime.delete(id);
      store.motion.delete(id);
    }
  }
  function roomName(id) {
    if (!id) return "Hallway";
    if (id === "elevator") return "Elevator";
    return store.layout?.rooms.find((r) => r.id === id)?.name ?? id;
  }
  function charName(id) {
    if (!id) return "";
    return store.characters.get(id)?.name ?? id;
  }
  var STATE_LABEL = {
    idle: "Idle",
    walking: "Walking",
    socializing: "Socializing",
    working: "Working",
    researching: "Researching",
    waiting_for_assignment: "Waiting for assignment",
    waiting_for_model: "Waiting for model",
    blocked: "Blocked",
    taking_break: "Taking a break",
    reporting: "Reporting to Overseer",
    awaiting_approval: "Awaiting approval"
  };

  // src/render.ts
  var ROOM_STYLE = {
    office: { wall: "#3a3426", floor: "#5a4a32", light: "#ffd27a" },
    comms: { wall: "#22333a", floor: "#34474f", light: "#8fe3ff" },
    research: { wall: "#26362c", floor: "#3b5141", light: "#b8f5a0" },
    archives: { wall: "#3a2d22", floor: "#5a4330", light: "#ffcf8a" },
    engineering: { wall: "#3a2a22", floor: "#57402f", light: "#ffb36b" },
    inspection: { wall: "#2b2f3a", floor: "#424a5a", light: "#d6e2ff" },
    cafeteria: { wall: "#3a3022", floor: "#5f4b2e", light: "#ffe2a0" },
    server: { wall: "#1d2630", floor: "#2c3946", light: "#7fd0ff" },
    quarters: { wall: "#2e2a36", floor: "#463f52", light: "#e6c8ff" }
  };
  var rockCache = null;
  var rockKey = "";
  function geometry(canvas2) {
    const L = store.layout;
    if (!L) return null;
    const W = canvas2.width, H = canvas2.height;
    const pad = Math.round(W * 0.02);
    const top = Math.round(H * 0.08);
    const unitW = (W - 2 * pad) / L.width;
    const floorH = Math.min(unitW * 5.2, (H - top - pad) / L.floors);
    const unit = Math.min(unitW, floorH / 4.2);
    const worldW = unit * L.width;
    return { pad: Math.round((W - worldW) / 2), top, unit, floorH, W, H };
  }
  function worldToScreen(g, floor, x) {
    return { sx: g.pad + x * g.unit, sy: g.top + floor * g.floorH + g.floorH - g.floorH * 0.1 };
  }
  function seeded(seed) {
    let s = seed >>> 0;
    return () => {
      s = s * 1664525 + 1013904223 >>> 0;
      return s / 4294967296;
    };
  }
  function rock(g) {
    const key = `${g.W}x${g.H}`;
    if (rockCache && rockKey === key) return rockCache;
    const c = document.createElement("canvas");
    c.width = g.W;
    c.height = g.H;
    const ctx = c.getContext("2d");
    const grad = ctx.createLinearGradient(0, 0, 0, g.H);
    grad.addColorStop(0, "#3b2f24");
    grad.addColorStop(1, "#1c1510");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, g.W, g.H);
    const rnd = seeded(42);
    for (let i = 0; i < g.W * g.H / 900; i++) {
      const shade2 = 30 + Math.floor(rnd() * 40);
      ctx.fillStyle = `rgba(${shade2 + 30},${shade2 + 18},${shade2},${0.25 + rnd() * 0.3})`;
      const r = 1 + rnd() * 3 * (g.W / 1400);
      ctx.beginPath();
      ctx.arc(rnd() * g.W, g.top + rnd() * (g.H - g.top), r, 0, Math.PI * 2);
      ctx.fill();
    }
    const sky = ctx.createLinearGradient(0, 0, 0, g.top);
    sky.addColorStop(0, "#14202b");
    sky.addColorStop(1, "#2a3a2a");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, g.W, g.top);
    ctx.fillStyle = "#4a3b22";
    ctx.fillRect(0, g.top - g.unit * 0.5, g.W, g.unit * 0.5);
    rockCache = c;
    rockKey = key;
    return c;
  }
  function roomRect(g, r) {
    const x = g.pad + r.x0 * g.unit, w = (r.x1 - r.x0) * g.unit;
    const y = g.top + r.floor * g.floorH + g.floorH * 0.06, h = g.floorH * 0.88;
    return { x, y, w, h };
  }
  function draw(canvas2, now) {
    const ctx = canvas2.getContext("2d");
    const g = geometry(canvas2);
    if (!g || !store.layout) return;
    const L = store.layout;
    ctx.drawImage(rock(g), 0, 0);
    ctx.fillStyle = "#d9c38a";
    ctx.font = `bold ${Math.round(g.top * 0.38)}px "Courier New", monospace`;
    ctx.textBaseline = "middle";
    ctx.fillText("THE VAULT", g.pad, g.top * 0.42);
    if (store.clock) {
      ctx.textAlign = "right";
      ctx.fillText(store.clock.label + (store.paused ? "  [PAUSED]" : ""), g.W - g.pad, g.top * 0.42);
      ctx.textAlign = "left";
    }
    const ex = g.pad + (L.elevator_x - L.elevator_half_width) * g.unit;
    const ew = L.elevator_half_width * 2 * g.unit;
    ctx.fillStyle = "#15191d";
    ctx.fillRect(ex, g.top, ew, L.floors * g.floorH);
    ctx.strokeStyle = "#5c636b";
    ctx.lineWidth = Math.max(1, g.unit * 0.08);
    for (const fx of [ex + ew * 0.15, ex + ew * 0.85]) {
      ctx.beginPath();
      ctx.moveTo(fx, g.top);
      ctx.lineTo(fx, g.top + L.floors * g.floorH);
      ctx.stroke();
    }
    for (let f = 0; f < L.floors; f++) {
      const y = g.top + f * g.floorH + g.floorH * 0.94;
      ctx.fillStyle = "#3d434a";
      ctx.fillRect(ex - g.unit * 0.6, y, ew + g.unit * 1.2, g.floorH * 0.06);
    }
    const minute = store.clock?.minute_of_day ?? 720;
    const night = minute < 360 || minute >= 1320;
    for (const r of L.rooms) drawRoom(ctx, g, r, now, night);
    drawElevatorCars(ctx, g, now);
    const ids = [...store.runtime.keys()].sort((a, b) => (store.selected?.id === a ? 1 : 0) - (store.selected?.id === b ? 1 : 0));
    for (const id of ids) {
      const ch = store.characters.get(id);
      if (ch) drawCharacter(ctx, g, ch, now);
    }
    if (store.paused) {
      ctx.fillStyle = "rgba(0,0,0,0.35)";
      ctx.fillRect(0, g.top, g.W, g.H - g.top);
      ctx.fillStyle = "#ffcf5a";
      ctx.textAlign = "center";
      ctx.font = `bold ${Math.round(g.unit * 1.6)}px "Courier New", monospace`;
      ctx.fillText("SIMULATION PAUSED", g.W / 2, g.top + g.floorH * 0.5);
      ctx.textAlign = "left";
    }
  }
  function drawRoom(ctx, g, r, now, night) {
    const { x, y, w, h } = roomRect(g, r);
    const st = ROOM_STYLE[r.kind] ?? ROOM_STYLE.office;
    const sel = store.selected?.kind === "room" && store.selected.id === r.id;
    const hov = store.hover?.kind === "room" && store.hover.id === r.id;
    ctx.fillStyle = "#6b7078";
    ctx.fillRect(x - g.unit * 0.25, y - g.unit * 0.25, w + g.unit * 0.5, h + g.unit * 0.5);
    const grad = ctx.createLinearGradient(0, y, 0, y + h);
    grad.addColorStop(0, st.wall);
    grad.addColorStop(0.82, st.wall);
    grad.addColorStop(0.82, st.floor);
    grad.addColorStop(1, st.floor);
    ctx.fillStyle = grad;
    ctx.fillRect(x, y, w, h);
    const lightOn = !(night && r.kind !== "server" && r.kind !== "office");
    for (let i = 1; i <= 3; i++) {
      const lx = x + w * i / 4;
      ctx.fillStyle = lightOn ? st.light : "#555";
      ctx.fillRect(lx - g.unit * 0.8, y + g.unit * 0.15, g.unit * 1.6, g.unit * 0.18);
      if (lightOn) {
        const cone = ctx.createRadialGradient(lx, y, 0, lx, y, h * 0.9);
        cone.addColorStop(0, hexA(st.light, 0.18));
        cone.addColorStop(1, hexA(st.light, 0));
        ctx.fillStyle = cone;
        ctx.fillRect(x, y, w, h);
      }
    }
    drawFurniture(ctx, g, r, x, y, w, h, now);
    const occ = store.occupancy[r.id]?.length ?? 0;
    const label = `${r.name.toUpperCase()}  ${occ}/${r.capacity}`;
    ctx.font = `bold ${Math.max(9, Math.round(g.unit * 0.62))}px "Courier New", monospace`;
    const tw = ctx.measureText(label).width + g.unit;
    ctx.fillStyle = "rgba(10,12,14,0.75)";
    ctx.fillRect(x + g.unit * 0.3, y + g.unit * 0.45, tw, g.unit * 0.95);
    ctx.fillStyle = "#e8d9a8";
    ctx.textBaseline = "middle";
    ctx.fillText(label, x + g.unit * 0.8, y + g.unit * 0.93);
    if (!lightOn) {
      ctx.fillStyle = "rgba(0,0,20,0.35)";
      ctx.fillRect(x, y, w, h);
    }
    if (sel || hov) {
      ctx.strokeStyle = sel ? "#ffd35a" : "rgba(255,211,90,0.5)";
      ctx.lineWidth = Math.max(2, g.unit * 0.15);
      ctx.strokeRect(x - g.unit * 0.25, y - g.unit * 0.25, w + g.unit * 0.5, h + g.unit * 0.5);
    }
  }
  function drawFurniture(ctx, g, r, x, y, w, h, now) {
    const u = g.unit, floorY = y + h * 0.82;
    const blink = Math.floor(now / 400);
    switch (r.kind) {
      case "office": {
        ctx.fillStyle = "#2a2f36";
        ctx.fillRect(x + w * 0.35, y + h * 0.2, w * 0.3, h * 0.33);
        ctx.fillStyle = "#3fa06a";
        ctx.fillRect(x + w * 0.36, y + h * 0.22, w * 0.28, h * 0.29);
        ctx.fillStyle = "#1c3";
        ctx.globalAlpha = 0.5;
        for (let i = 0; i < 5; i++) ctx.fillRect(x + w * 0.38, y + h * (0.25 + i * 0.05), w * (0.1 + i * 7 % 5 * 0.03), u * 0.12);
        ctx.globalAlpha = 1;
        ctx.fillStyle = "#6b4a2b";
        ctx.fillRect(x + w * 0.38, floorY - u * 1.3, w * 0.24, u * 0.35);
        ctx.fillRect(x + w * 0.39, floorY - u * 1, u * 0.3, u);
        ctx.fillRect(x + w * 0.6, floorY - u * 1, u * 0.3, u);
        break;
      }
      case "comms": {
        for (let i = 0; i < 4; i++) {
          const sx = x + w * (0.1 + i * 0.21);
          ctx.fillStyle = "#11181c";
          ctx.fillRect(sx, y + h * 0.22, w * 0.17, h * 0.26);
          ctx.fillStyle = (blink + i) % 3 === 0 ? "#6fe3ff" : "#2d8fb0";
          for (let l = 0; l < 4; l++) ctx.fillRect(sx + u * 0.3, y + h * (0.26 + l * 0.05), w * 0.17 * (0.3 + (l + i) % 3 * 0.2), u * 0.12);
        }
        ctx.fillStyle = "#3b4a52";
        ctx.fillRect(x + w * 0.08, floorY - u * 1.2, w * 0.84, u * 0.3);
        break;
      }
      case "research":
      case "engineering":
      case "inspection": {
        r.spots.forEach((sx, i) => {
          const px = g.pad + sx * u;
          ctx.fillStyle = "#5b4330";
          ctx.fillRect(px - u * 1.4, floorY - u * 1.25, u * 2.8, u * 0.3);
          ctx.fillRect(px - u * 1.3, floorY - u * 0.95, u * 0.2, u * 0.95);
          ctx.fillRect(px + u * 1.1, floorY - u * 0.95, u * 0.2, u * 0.95);
          ctx.fillStyle = "#1a1f24";
          ctx.fillRect(px - u * 0.9, floorY - u * 2.5, u * 1.8, u * 1.15);
          const glow = r.kind === "research" ? "#9be58a" : r.kind === "engineering" ? "#ffb36b" : "#c9d6ff";
          ctx.fillStyle = (blink + i) % 5 === 0 ? "#fff" : glow;
          ctx.globalAlpha = 0.75;
          ctx.fillRect(px - u * 0.8, floorY - u * 2.4, u * 1.6, u * 0.95);
          ctx.globalAlpha = 1;
        });
        if (r.kind === "engineering") {
          ctx.fillStyle = "#6c6f73";
          ctx.fillRect(x + w * 0.02, y + h * 0.25, u * 0.6, h * 0.45);
        }
        break;
      }
      case "archives": {
        for (let i = 0; i < 5; i++) {
          const sx = x + w * (0.04 + i * 0.195);
          ctx.fillStyle = "#4a3322";
          ctx.fillRect(sx, y + h * 0.18, w * 0.15, h * 0.64);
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
          ctx.fillStyle = "#7a5a34";
          ctx.fillRect(tx - u * 1.6, floorY - u * 1.15, u * 3.2, u * 0.28);
          ctx.fillRect(tx - u * 0.15, floorY - u * 0.9, u * 0.3, u * 0.9);
          ctx.fillStyle = "#ddd";
          ctx.fillRect(tx - u * 0.6, floorY - u * 1.35, u * 0.4, u * 0.2);
        }
        ctx.fillStyle = "#b8b8b8";
        ctx.fillRect(x + w * 0.02, y + h * 0.25, u * 1.4, h * 0.57);
        break;
      }
      case "server": {
        const up = store.ollamaReachable;
        const active = store.inference?.active.length ?? 0;
        for (let i = 0; i < 5; i++) {
          const rx = x + w * (0.06 + i * 0.18);
          ctx.fillStyle = "#101418";
          ctx.fillRect(rx, y + h * 0.18, w * 0.13, h * 0.64);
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
          ctx.fillStyle = "#4b4f5e";
          ctx.fillRect(bx, floorY - u * 0.9, w * 0.19, u * 0.6);
          ctx.fillStyle = "#c9c2d8";
          ctx.fillRect(bx + u * 0.2, floorY - u * 1.1, u * 0.9, u * 0.3);
          ctx.fillStyle = "#4b4f5e";
          ctx.fillRect(bx, y + h * 0.3, w * 0.19, u * 0.5);
        }
        break;
      }
    }
  }
  function drawElevatorCars(ctx, g, now) {
    const L = store.layout;
    for (const id of store.runtime.keys()) {
      const p = displayPos(id, now);
      const inShaft = Math.abs(p.x - L.elevator_x) < 0.05 && Math.abs(p.floor - Math.round(p.floor)) > 0.01;
      if (!inShaft) continue;
      const { sx, sy } = worldToScreen(g, p.floor, p.x);
      const cw = g.unit * 2.4, ch = g.floorH * 0.7;
      ctx.fillStyle = "rgba(120,130,140,0.35)";
      ctx.fillRect(sx - cw / 2, sy - ch, cw, ch);
      ctx.strokeStyle = "#9aa3ad";
      ctx.lineWidth = 2;
      ctx.strokeRect(sx - cw / 2, sy - ch, cw, ch);
    }
  }
  var STATE_ICON = {
    waiting_for_assignment: "\u23F3",
    taking_break: "\u2615",
    working: "\u2699",
    researching: "\u{1F50E}",
    blocked: "\u26D4",
    waiting_for_model: "\u231B",
    reporting: "\u{1F4CB}",
    awaiting_approval: "\u270B",
    socializing: "\u{1F4AC}"
  };
  function charBox(g, id, now) {
    const p = displayPos(id, now);
    const { sx, sy } = worldToScreen(g, p.floor, p.x);
    const hgt = g.floorH * 0.5;
    return { sx, sy, w: hgt * 0.45, h: hgt, p };
  }
  function drawCharacter(ctx, g, ch, now) {
    const rt = store.runtime.get(ch.id);
    const { sx, sy, h, p } = charBox(g, ch.id, now);
    const a = ch.appearance;
    const s = h / 10;
    const walking = p.moving;
    const phase = walking ? Math.sin(now / 110 + ch.id.length) : 0;
    const face = rt.facing >= 0 ? 1 : -1;
    const sel = store.selected?.kind === "character" && store.selected.id === ch.id;
    const hov = store.hover?.kind === "character" && store.hover.id === ch.id;
    ctx.save();
    ctx.fillStyle = "rgba(0,0,0,0.35)";
    ctx.beginPath();
    ctx.ellipse(sx, sy, s * 2.2, s * 0.5, 0, 0, Math.PI * 2);
    ctx.fill();
    if (sel || hov) {
      ctx.strokeStyle = sel ? "#ffd35a" : "rgba(255,211,90,0.6)";
      ctx.lineWidth = Math.max(2, s * 0.35);
      ctx.beginPath();
      ctx.ellipse(sx, sy, s * 2.8, s * 0.8, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.fillStyle = shade(a.suit, -0.3);
    ctx.fillRect(sx - s * 1.1 + phase * s * 0.6, sy - s * 3.2, s * 0.9, s * 3.2);
    ctx.fillRect(sx + s * 0.2 - phase * s * 0.6, sy - s * 3.2, s * 0.9, s * 3.2);
    ctx.fillStyle = "#2a2522";
    ctx.fillRect(sx - s * 1.2 + phase * s * 0.6, sy - s * 0.5, s * 1.2, s * 0.5);
    ctx.fillRect(sx + s * 0.1 - phase * s * 0.6, sy - s * 0.5, s * 1.2, s * 0.5);
    ctx.fillStyle = a.suit;
    roundRect(ctx, sx - s * 1.5, sy - s * 7, s * 3, s * 4.1, s * 0.7);
    ctx.fill();
    ctx.fillStyle = a.accent;
    ctx.fillRect(sx - s * 1.5, sy - s * 3.9, s * 3, s * 0.4);
    ctx.fillRect(sx - s * 0.25, sy - s * 7, s * 0.5, s * 3.1);
    if (ch.is_overseer) {
      ctx.fillStyle = "#e0b040";
      ctx.fillRect(sx - s * 1.5, sy - s * 7, s * 3, s * 0.5);
    }
    ctx.fillStyle = shade(a.suit, -0.12);
    ctx.fillRect(sx - s * 2.1, sy - s * 6.6 - phase * s * 0.3, s * 0.7, s * 3);
    ctx.fillRect(sx + s * 1.4, sy - s * 6.6 + phase * s * 0.3, s * 0.7, s * 3);
    ctx.fillStyle = a.skin;
    ctx.fillRect(sx - s * 2.1, sy - s * 3.7 - phase * s * 0.3, s * 0.7, s * 0.6);
    ctx.fillRect(sx + s * 1.4, sy - s * 3.7 + phase * s * 0.3, s * 0.7, s * 0.6);
    const hy = sy - s * 8.4;
    ctx.fillStyle = a.skin;
    ctx.beginPath();
    ctx.arc(sx, hy, s * 1.45, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = a.hair;
    ctx.beginPath();
    ctx.arc(sx, hy - s * 0.35, s * 1.5, Math.PI, 0);
    ctx.fill();
    if (a.hair_style === "long") ctx.fillRect(sx - s * 1.5 * face, hy - s * 0.4, s * 0.8 * face, s * 2.2);
    if (a.hair_style === "bun") {
      ctx.beginPath();
      ctx.arc(sx - s * 1.1 * face, hy - s * 1.4, s * 0.7, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = "#1a1a1a";
    ctx.fillRect(sx + s * 0.55 * face - s * 0.15, hy - s * 0.1, s * 0.3, s * 0.35);
    const first = ch.is_overseer ? "OVERSEER" : ch.name.split(" ")[0];
    ctx.font = `${sel ? "bold " : ""}${Math.max(9, Math.round(s * 1.5))}px "Courier New", monospace`;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const tw = ctx.measureText(first).width;
    ctx.fillStyle = "rgba(0,0,0,0.6)";
    ctx.fillRect(sx - tw / 2 - 3, sy + s * 0.5, tw + 6, s * 1.8);
    ctx.fillStyle = ch.is_overseer ? "#ffd35a" : "#f0ead6";
    ctx.fillText(first, sx, sy + s * 0.65);
    const icon = rt.bubble === "wave" ? "\u{1F44B}" : STATE_ICON[rt.state];
    if (icon) {
      const by = hy - s * 3.6, br = s * 1.5;
      ctx.fillStyle = rt.bubble ? "#fffbe6" : "rgba(20,24,28,0.75)";
      roundRect(ctx, sx - br, by - br, br * 2, br * 1.9, br * 0.5);
      ctx.fill();
      if (rt.bubble) {
        ctx.beginPath();
        ctx.moveTo(sx - s * 0.4, by + br * 0.85);
        ctx.lineTo(sx, by + br * 1.5);
        ctx.lineTo(sx + s * 0.4, by + br * 0.85);
        ctx.fill();
      }
      ctx.font = `${Math.round(br * 1.25)}px sans-serif`;
      ctx.textBaseline = "middle";
      ctx.fillText(icon, sx, by - br * 0.02);
    }
    ctx.restore();
  }
  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }
  function shade(hex, amt) {
    const n = parseInt(hex.replace("#", ""), 16);
    const f = (v) => Math.max(0, Math.min(255, Math.round(v + 255 * amt)));
    return `rgb(${f(n >> 16 & 255)},${f(n >> 8 & 255)},${f(n & 255)})`;
  }
  function hexA(hex, a) {
    const n = parseInt(hex.replace("#", ""), 16);
    return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`;
  }
  function hitTest(canvas2, px, py, now) {
    const g = geometry(canvas2);
    if (!g || !store.layout) return null;
    let best = null;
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

  // src/ui.ts
  var $ = (sel, root = document) => root.querySelector(sel);
  var esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  function fmtVaultTime(minutes) {
    const day = Math.floor(minutes / 1440) + 1, m = Math.floor(minutes % 1440);
    return `D${day} ${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  }
  function toast(msg, kind = "ok") {
    const t = document.createElement("div");
    t.className = `toast ${kind}`;
    t.textContent = msg;
    $("#toasts").appendChild(t);
    setTimeout(() => t.remove(), 4500);
  }
  var activeTab = "inspector";
  function initTabs() {
    document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => showTab(btn.dataset.tab)));
  }
  function showTab(tab) {
    activeTab = tab;
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("hidden", p.id !== `panel-${tab}`));
    refreshActive(true);
  }
  function currentTab() {
    return activeTab;
  }
  function refreshActive(force = false) {
    if (activeTab === "inspector") renderInspector(force);
    else if (activeTab === "workers") renderWorkers();
    else if (activeTab === "events") {
      if (force) loadEvents(true);
    } else if (activeTab === "server") renderServer();
    else if (activeTab === "setup" && force) renderSetup();
  }
  var inspectorKey = "";
  var detail = null;
  async function select(target) {
    store.selected = target;
    detail = null;
    if (target?.kind === "character") {
      try {
        detail = await api.get(`/api/characters/${target.id}`);
      } catch {
        detail = null;
      }
    }
    if (activeTab !== "inspector") showTab("inspector");
    else renderInspector(true);
    emit("selection");
  }
  function renderInspector(force) {
    const el = $("#panel-inspector");
    const sel = store.selected;
    if (!sel) {
      if (force || inspectorKey !== "none") {
        el.innerHTML = `<div class="empty"><h3>Welcome, Owner.</h3><p>Click a resident or a room in the Vault to inspect it.</p>
        <p class="muted">Everything shown is live from the Vault backend. Residents follow real schedules stored in the database;
        their states change only when something actually happens.</p></div>`;
        inspectorKey = "none";
      }
      return;
    }
    if (sel.kind === "room") return renderRoom(el, sel.id, force);
    const ch = store.characters.get(sel.id);
    const rt = store.runtime.get(sel.id);
    if (!ch) {
      el.innerHTML = `<div class="empty">That resident no longer exists.</div>`;
      return;
    }
    const key = `c:${ch.id}`;
    if (force || inspectorKey !== key) {
      inspectorKey = key;
      el.innerHTML = characterHTML(ch);
      $("#btn-edit", el).addEventListener("click", () => openCharacterForm(ch));
      const del = el.querySelector("#btn-remove");
      del?.addEventListener("click", async () => {
        if (!confirm(`Remove ${ch.name} from the Vault? Their profile is archived and history kept.`)) return;
        try {
          await api.del(`/api/characters/${ch.id}`);
          toast(`${ch.name} removed.`);
          select(null);
        } catch (e) {
          toast(e.message, "err");
        }
      });
    }
    if (rt) {
      $("#live-state", el).innerHTML = `<span class="badge st-${esc(rt.state)}">${esc(STATE_LABEL[rt.state] ?? rt.state)}</span>`;
      $("#live-activity", el).textContent = rt.activity;
      $("#live-room", el).textContent = roomName(rt.room_id) + (rt.goal_room && rt.goal_room !== rt.room_id ? `  \u2192  ${roomName(rt.goal_room)}` : "");
      $("#live-energy", el).style.width = `${Math.round(rt.energy * 100)}%`;
      $("#live-task", el).textContent = rt.current_task_id ?? "None (task system arrives in Milestone 3)";
    }
  }
  function characterHTML(ch) {
    const list = (xs) => xs.length ? xs.map((x) => `<span class="chip">${esc(x)}</span>`).join("") : `<span class="muted">none</span>`;
    const rels = detail?.relationships ?? [];
    const events = detail?.recent_events ?? [];
    return `
  <div class="profile-head">
    <div class="swatch" style="background:${esc(ch.appearance.suit)};border-color:${esc(ch.appearance.accent)}"></div>
    <div><h2>${esc(ch.name)}</h2><div class="muted">${esc(ch.is_overseer ? "Overseer" : cap(ch.role))} \xB7 ${esc(ch.department)}</div></div>
  </div>
  <div class="live">
    <div><label>State</label><div id="live-state"></div></div>
    <div><label>Doing</label><div id="live-activity"></div></div>
    <div><label>Location</label><div id="live-room"></div></div>
    <div><label>Current task</label><div id="live-task" class="muted"></div></div>
    <div><label>Energy</label><div class="bar"><div id="live-energy"></div></div></div>
  </div>
  <div class="actions"><button id="btn-edit">Edit profile</button>${ch.is_overseer ? "" : `<button id="btn-remove" class="danger-outline">Remove</button>`}</div>
  <section><h4>Specialty</h4><p>${esc(ch.specialty) || '<span class="muted">-</span>'}</p></section>
  <section><h4>Personality</h4><p>${esc(ch.personality) || '<span class="muted">-</span>'}</p></section>
  <section><h4>Communication style</h4><p>${esc(ch.communication_style) || '<span class="muted">-</span>'}</p></section>
  ${ch.backstory ? `<section><h4>History</h4><p>${esc(ch.backstory)}</p></section>` : ""}
  <section><h4>Interests</h4>${list(ch.interests)}</section>
  <section><h4>Skills</h4>${list(ch.skills)}</section>
  <section><h4>Assigned tools</h4>${list(ch.tools)}</section>
  <section><h4>Permissions</h4>${list(ch.permissions)}
    <p class="note">Recorded now. Enforced by the backend (not the model) when tools are connected in Milestone 7.</p></section>
  <section><h4>Daily schedule</h4><table class="sched">${ch.schedule.map((b) => `<tr><td>${esc(b.start)}\u2013${esc(b.end)}</td><td>${esc(b.kind)}</td><td>${esc(resolveRoomLabel(b.room, ch))}</td></tr>`).join("")}</table>
    <p class="note">Change times shift by up to \xB112 min each day so residents don't move in lockstep.</p></section>
  <section><h4>Relationships</h4>${rels.length ? rels.map((r) => `<div class="rel"><span>${esc(charName(r.with))}</span><span class="muted">${r.encounters} encounter${r.encounters === 1 ? "" : "s"}</span>
     <div class="bar small"><div style="width:${Math.round(r.familiarity * 100)}%"></div></div></div>`).join("") : `<span class="muted">No encounters yet.</span>`}</section>
  <section><h4>Recent activity</h4>${events.length ? `<ul class="evlist">${events.map(eventLI).join("")}</ul>` : `<span class="muted">Nothing yet.</span>`}</section>
  <section><h4>Memories, work history, conversations</h4><p class="muted">Not built yet: memory arrives in Milestone 6, tasks in Milestone 3, conversations in Milestone 5.</p></section>`;
  }
  function resolveRoomLabel(room, ch) {
    if (room === "@home") return roomName(ch.home_room);
    if (room === "@work") return roomName(ch.work_room);
    if (room === "@preferred") return "Preferred room (weighted pick)";
    return roomName(room);
  }
  function renderRoom(el, id, force) {
    const r = store.layout?.rooms.find((x) => x.id === id);
    if (!r) return;
    const occ = store.occupancy[id] ?? [];
    const key = `r:${id}:${occ.join(",")}`;
    if (!force && key === inspectorKey && id !== "server") return;
    inspectorKey = key;
    const heading = [...store.runtime.values()].filter((rt) => rt.goal_room === id && rt.room_id !== id);
    el.innerHTML = `
    <h2>${esc(r.name)}</h2><p class="muted">${esc(r.purpose)}</p>
    <section><h4>Occupancy ${occ.length}/${r.capacity}</h4>${occ.length ? occ.map((cid) => {
      const rt = store.runtime.get(cid);
      return `<div class="row link" data-cid="${esc(cid)}"><b>${esc(charName(cid))}</b><span class="muted">${esc(rt.activity)}</span></div>`;
    }).join("") : `<span class="muted">Empty.</span>`}</section>
    ${heading.length ? `<section><h4>On the way here</h4>${heading.map((rt) => `<div class="row link" data-cid="${esc(rt.id)}">${esc(charName(rt.id))}</div>`).join("")}</section>` : ""}
    ${id === "server" ? `<section><h4>Live status</h4><div id="room-server"></div><button id="goto-server">Open Server Room panel</button></section>` : ""}
    ${id === "comms" ? `<section><h4>Communications</h4><p class="muted">Live conversation feeds arrive in Milestone 5. The full event log is under the Events tab.</p></section>` : ""}
    ${id === "overseer" ? `<section><h4>Overseer chat</h4><p class="muted">Talking to the Overseer arrives in Milestone 2.</p></section>` : ""}`;
    el.querySelectorAll("[data-cid]").forEach((n) => n.addEventListener("click", () => select({ kind: "character", id: n.dataset.cid })));
    el.querySelector("#goto-server")?.addEventListener("click", () => showTab("server"));
    if (id === "server") {
      const s = store.inference;
      $("#room-server", el).innerHTML = `Ollama: <b class="${store.ollamaReachable ? "ok" : "bad"}">${store.ollamaReachable === null ? "checking" : store.ollamaReachable ? "online" : "offline"}</b><br>
      Model jobs: ${s ? `${s.active.length}/${s.max_concurrent} running, ${s.queued} queued` : "-"}`;
    }
  }
  function renderWorkers() {
    const el = $("#panel-workers");
    if (!el.dataset.ready) {
      el.innerHTML = `<div class="toolbar"><input id="w-search" placeholder="Search name, skill\u2026"><select id="w-role"><option value="">All roles</option></select>
      <select id="w-state"><option value="">All states</option>${Object.entries(STATE_LABEL).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
      <button id="w-new" class="primary">+ New resident</button></div><div id="w-list"></div>`;
      el.dataset.ready = "1";
      ["#w-search", "#w-role", "#w-state"].forEach((s) => $(s, el).addEventListener("input", renderWorkers));
      $("#w-new", el).addEventListener("click", () => openCharacterForm(null));
    }
    const roleSel = $("#w-role", el);
    if (roleSel.options.length - 1 !== store.roles.length) {
      roleSel.innerHTML = `<option value="">All roles</option>` + store.roles.map((r) => `<option value="${r}">${cap(r)}</option>`).join("");
    }
    const q = $("#w-search", el).value.toLowerCase();
    const role = roleSel.value, st = $("#w-state", el).value;
    const rows = [...store.characters.values()].filter((c) => {
      const rt = store.runtime.get(c.id);
      const hay = [c.name, c.role, c.department, c.specialty, ...c.skills, ...c.interests].join(" ").toLowerCase();
      return (!q || hay.includes(q)) && (!role || c.role === role) && (!st || rt?.state === st);
    });
    $("#w-list", el).innerHTML = rows.map((c) => {
      const rt = store.runtime.get(c.id);
      return `<div class="card link" data-cid="${esc(c.id)}"><div class="swatch sm" style="background:${esc(c.appearance.suit)}"></div>
      <div class="grow"><b>${esc(c.name)}</b><div class="muted">${esc(c.is_overseer ? "Overseer" : cap(c.role))} \xB7 ${esc(roomName(rt?.room_id))}</div></div>
      <span class="badge st-${esc(rt?.state)}">${esc(STATE_LABEL[rt?.state ?? ""] ?? "")}</span></div>`;
    }).join("") || `<p class="muted">No residents match.</p>`;
    el.querySelectorAll("[data-cid]").forEach((n) => n.addEventListener("click", () => select({ kind: "character", id: n.dataset.cid })));
  }
  var KINDS = ["work", "break", "rest", "free", "social"];
  function openCharacterForm(ch) {
    const dlg = $("#dlg");
    const rooms = store.layout.rooms;
    const roomOpts = (sel, extra = false) => (extra ? ["@work", "@home", "@preferred"] : []).concat(rooms.map((r) => r.id)).map((id) => `<option value="${id}" ${id === sel ? "selected" : ""}>${id.startsWith("@") ? { "@work": "(work room)", "@home": "(home room)", "@preferred": "(preferred room)" }[id] : esc(roomName(id))}</option>`).join("");
    const a = ch?.appearance ?? { suit: "#3c6e8f", accent: "#e0b040", skin: "#d2a27f", hair: "#3a2a1a", hair_style: "short" };
    const schedule = ch?.schedule ?? [];
    dlg.innerHTML = `<form method="dialog" id="cform">
    <h2>${ch ? `Edit ${esc(ch.name)}` : "New resident"}</h2>
    <div class="grid2">
      <label>Name<input name="name" required value="${esc(ch?.name ?? "")}"></label>
      <label>Role${ch ? `<input disabled value="${esc(ch.role)}">` : `<select name="role">${store.roles.filter((r) => r !== "overseer").map((r) => `<option>${r}</option>`).join("")}</select>`}</label>
      <label>Department<input name="department" value="${esc(ch?.department ?? "")}" placeholder="from role"></label>
      <label>Specialty<input name="specialty" value="${esc(ch?.specialty ?? "")}"></label>
    </div>
    <label>Personality<textarea name="personality" rows="2">${esc(ch?.personality ?? "")}</textarea></label>
    <label>Communication style<textarea name="communication_style" rows="2">${esc(ch?.communication_style ?? "")}</textarea></label>
    <label>History / backstory<textarea name="backstory" rows="2">${esc(ch?.backstory ?? "")}</textarea></label>
    <div class="grid2">
      <label>Interests (comma separated)<input name="interests" value="${esc(ch?.interests.join(", ") ?? "")}"></label>
      <label>Skills ${ch ? "" : "(blank = role default)"}<input name="skills" value="${esc(ch?.skills.join(", ") ?? "")}"></label>
      <label>Tools ${ch ? "" : "(blank = role default)"}<input name="tools" value="${esc(ch?.tools.join(", ") ?? "")}"></label>
      <label>Permissions ${ch ? "" : "(blank = role default)"}<input name="permissions" value="${esc(ch?.permissions.join(", ") ?? "")}"></label>
      <label>Work room<select name="work_room">${roomOpts(ch?.work_room ?? "")}</select></label>
      <label>Home room<select name="home_room">${roomOpts(ch?.home_room ?? "quarters")}</select></label>
    </div>
    <fieldset><legend>Appearance</legend><div class="colors">
      ${["suit", "accent", "skin", "hair"].map((k) => `<label>${k}<input type="color" name="ap_${k}" value="${esc(a[k])}"></label>`).join("")}
      <label>hair style<select name="ap_hair_style">${["short", "long", "bun"].map((s) => `<option ${a.hair_style === s ? "selected" : ""}>${s}</option>`).join("")}</select></label>
    </div></fieldset>
    <fieldset><legend>Daily schedule ${ch ? "" : "(leave empty to use the role's default)"}</legend>
      <table class="sched-edit"><tbody id="sched-rows"></tbody></table>
      <button type="button" id="add-block">+ Add block</button>
      <p class="note">Blocks must cover 00:00 to 24:00 with no gaps.</p></fieldset>
    <p id="form-err" class="err"></p>
    <div class="actions"><button value="cancel" formnovalidate>Cancel</button><button id="save" class="primary" value="save">Save</button></div>
  </form>`;
    const tbody = $("#sched-rows", dlg);
    const addRow = (b) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td><input class="t" value="${esc(b?.start ?? "")}" placeholder="HH:MM"></td><td><input class="t" value="${esc(b?.end ?? "")}" placeholder="HH:MM"></td>
      <td><select>${KINDS.map((k) => `<option ${b?.kind === k ? "selected" : ""}>${k}</option>`).join("")}</select></td>
      <td><select>${roomOpts(b?.room ?? "@work", true)}</select></td><td><button type="button" class="x">\u2715</button></td>`;
      tr.querySelector(".x").addEventListener("click", () => tr.remove());
      tbody.appendChild(tr);
    };
    schedule.forEach(addRow);
    $("#add-block", dlg).addEventListener("click", () => addRow());
    $("#save", dlg).addEventListener("click", async (ev) => {
      ev.preventDefault();
      const f = $("#cform", dlg);
      const fd = new FormData(f);
      const csv = (k) => String(fd.get(k) ?? "").split(",").map((s) => s.trim()).filter(Boolean);
      const blocks = [...tbody.querySelectorAll("tr")].map((tr) => {
        const ins = tr.querySelectorAll("input"), sels = tr.querySelectorAll("select");
        return { start: ins[0].value.trim(), end: ins[1].value.trim(), kind: sels[0].value, room: sels[1].value };
      });
      const payload = {
        name: fd.get("name"),
        department: fd.get("department") || void 0,
        specialty: fd.get("specialty"),
        personality: fd.get("personality"),
        communication_style: fd.get("communication_style"),
        backstory: fd.get("backstory"),
        interests: csv("interests"),
        work_room: fd.get("work_room"),
        home_room: fd.get("home_room"),
        appearance: { suit: fd.get("ap_suit"), accent: fd.get("ap_accent"), skin: fd.get("ap_skin"), hair: fd.get("ap_hair"), hair_style: fd.get("ap_hair_style") }
      };
      for (const k of ["skills", "tools", "permissions"]) {
        const v = csv(k);
        if (ch || v.length) payload[k] = v;
      }
      if (blocks.length) payload.schedule = blocks;
      try {
        let saved;
        if (ch) saved = await api.put(`/api/characters/${ch.id}`, payload);
        else {
          payload.role = fd.get("role");
          if (!fd.get("work_room") || !payload.work_room) delete payload.work_room;
          saved = await api.post("/api/characters", payload);
        }
        dlg.close();
        toast(`${saved.name} saved.`);
        store.characters.set(saved.id, saved);
        select({ kind: "character", id: saved.id });
      } catch (e) {
        $("#form-err", dlg).textContent = e.message;
      }
    });
    if (!ch) {
      const roleSel = dlg.querySelector('select[name="role"]');
      const wr = dlg.querySelector('select[name="work_room"]');
      const roleRoom = { researcher: "research", archivist: "archives", engineer: "engineering", inspector: "inspection" };
      const sync = () => {
        if (roleRoom[roleSel.value]) wr.value = roleRoom[roleSel.value];
      };
      roleSel.addEventListener("change", sync);
      sync();
    }
    dlg.showModal();
  }
  var oldestEventId = null;
  function eventLI(e) {
    return `<li class="imp${e.importance}"><span class="t">${fmtVaultTime(e.vault_time)}</span> <span class="ty">${esc(e.type)}</span> ${esc(e.summary)}</li>`;
  }
  async function loadEvents(reset) {
    const el = $("#panel-events");
    if (!el.dataset.ready) {
      el.innerHTML = `<div class="toolbar"><select id="e-type"><option value="">All types</option>${["movement", "encounter", "activity", "character", "system", "control", "settings"].map((t) => `<option>${t}</option>`).join("")}</select>
      <select id="e-actor"></select><select id="e-room"></select>
      <select id="e-imp"><option value="0">All importance</option><option value="2">Notable+</option><option value="3">Important+</option></select></div>
      <ul id="e-list" class="evlist big"></ul><button id="e-more">Load older</button>`;
      el.dataset.ready = "1";
      ["#e-type", "#e-actor", "#e-room", "#e-imp"].forEach((s) => $(s, el).addEventListener("change", () => loadEvents(true)));
      $("#e-more", el).addEventListener("click", () => loadEvents(false));
    }
    const actorSel = $("#e-actor", el), roomSel = $("#e-room", el);
    if (reset) {
      const a = actorSel.value, r = roomSel.value;
      actorSel.innerHTML = `<option value="">All residents</option>` + [...store.characters.values()].map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
      roomSel.innerHTML = `<option value="">All rooms</option>` + store.layout.rooms.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("");
      actorSel.value = a;
      roomSel.value = r;
    }
    const params = new URLSearchParams({
      limit: "60",
      type: $("#e-type", el).value,
      actor: actorSel.value,
      room: roomSel.value,
      min_importance: $("#e-imp", el).value
    });
    if (!reset && oldestEventId) params.set("before", String(oldestEventId));
    const events = await api.get(`/api/events?${params}`);
    const list = $("#e-list", el);
    if (reset) list.innerHTML = "";
    list.insertAdjacentHTML("beforeend", events.map(eventLI).join(""));
    if (events.length) oldestEventId = events[events.length - 1].id;
  }
  function onLiveEvent(e) {
    const ticker = $("#ticker");
    ticker.insertAdjacentHTML("afterbegin", eventLI(e));
    while (ticker.children.length > 6) ticker.lastElementChild.remove();
    if (activeTab === "events") {
      const el = $("#panel-events");
      const f = (s) => el.querySelector(s)?.value ?? "";
      const ok = (!f("#e-type") || f("#e-type") === e.type) && (!f("#e-actor") || f("#e-actor") === e.actor_id) && (!f("#e-room") || f("#e-room") === e.room_id) && e.importance >= Number(f("#e-imp") || 0);
      if (ok) $("#e-list", el)?.insertAdjacentHTML("afterbegin", eventLI(e));
    }
  }
  async function renderServer() {
    const el = $("#panel-server");
    let s;
    try {
      s = await api.get("/api/system");
    } catch (e) {
      el.innerHTML = `<p class="err">Cannot reach the Vault backend: ${esc(e.message)}</p>`;
      return;
    }
    const o = s.ollama, inf = s.inference, h = s.host;
    const gpu = s.gpu?.gpus?.length ? s.gpu.gpus.map((g) => `${esc(g.name)}: ${g.mem_used_mb}/${g.mem_total_mb} MB, ${g.util_pct}% busy, ${g.temp_c}\xB0C`).join("<br>") : "No NVIDIA GPU detected on the machine running the Vault.";
    el.innerHTML = `
    <h2>Server Room</h2>
    <section><h4>Ollama</h4>
      <div class="kv"><span>Address</span><b>${esc(o.base_url ?? "")}</b></div>
      <div class="kv"><span>Status</span><b class="${o.reachable ? "ok" : "bad"}">${o.reachable === void 0 || o.reachable === null ? "checking\u2026" : o.reachable ? `online (v${esc(o.version)}, ${o.latency_ms} ms)` : "offline"}</b></div>
      ${o.error ? `<p class="err small">${esc(o.error)}</p>` : ""}
      ${o.configured ? Object.entries(o.configured).map(([role, c]) => `<div class="kv"><span>${cap(role)} model</span><b class="${c.installed ? "ok" : c.installed === null ? "" : "warn"}">${esc(c.model)} ${c.installed ? "\u2713 installed" : c.installed === null ? "(unknown while offline)" : "\u2717 not installed"}</b></div>`).join("") : ""}
      <h5>Installed models</h5>${o.models?.length ? `<table class="mini">${o.models.map((m) => `<tr><td>${esc(m.name)}</td><td>${esc(m.parameters ?? "")}</td><td>${esc(m.quantization ?? "")}</td><td>${m.size_gb} GB</td></tr>`).join("")}</table>` : `<span class="muted">none / unknown</span>`}
      <h5>Loaded in memory now</h5>${o.loaded?.length ? o.loaded.map((m) => `<div class="kv"><span>${esc(m.name)}</span><b>${m.size_gb} GB (${m.vram_gb} GB on GPU)</b></div>`).join("") : `<span class="muted">none (models load on demand and unload when idle)</span>`}
    </section>
    <section><h4>Model request queue</h4>
      <div class="kv"><span>Running</span><b>${inf.active.length} / ${inf.max_concurrent} (hard cap ${inf.hard_limit})</b></div>
      <div class="kv"><span>Waiting</span><b>${inf.queued}</b></div>
      <div class="kv"><span>Completed / failed</span><b>${inf.completed} / ${inf.failed}</b></div>
      <div class="kv"><span>Inference</span><b class="${inf.paused ? "warn" : "ok"}">${inf.paused ? "paused" : "accepting"}</b></div>
      ${inf.active.map((j) => `<div class="kv"><span>${esc(j.requester)}: ${esc(j.purpose)}</span><b>${j.running_s}s</b></div>`).join("")}
      ${inf.last_error ? `<p class="err small">Last error: ${esc(inf.last_error)}</p>` : ""}
    </section>
    <section><h4>Host (machine running the Vault)</h4>
      <div class="kv"><span>CPU</span><b>${h.cpu_pct}% of ${h.cpu_count} threads</b></div>
      <div class="kv"><span>RAM</span><b>${h.ram_used_gb} / ${h.ram_total_gb} GB (${h.ram_pct}%)</b></div>
      <div class="kv"><span>Vault process</span><b>${h.vault_process_mb} MB</b></div>
      <div class="kv"><span>GPU</span><b>${gpu}</b></div>
      <div class="kv"><span>Platform</span><b class="small">${esc(h.platform)}</b></div>
    </section>
    <section><h4>Database</h4>
      <div class="kv"><span>File</span><b class="small">${esc(s.database.path)}</b></div>
      <div class="kv"><span>Size</span><b>${s.database.size_mb} MB \xB7 schema ${esc(s.database.schema_version)} \xB7 ${s.database.events} events</b></div>
      <button id="btn-backup">Back up database now</button>
    </section>`;
    $("#btn-backup", el).addEventListener("click", async () => {
      try {
        const r = await api.post("/api/backup");
        toast(`Backup saved: ${r.path}`);
      } catch (e) {
        toast(e.message, "err");
      }
    });
  }
  async function renderSetup() {
    const el = $("#panel-setup");
    el.innerHTML = `<h2>Setup &amp; Models</h2><p class="muted">Checking requirements\u2026</p>`;
    const [checks, cfg] = await Promise.all([api.get("/api/setup"), api.get("/api/settings/models")]);
    const sys = await api.get("/api/system");
    const installed = (sys.ollama.models ?? []).map((m) => m.name);
    const icon = { ok: "\u2714", warn: "\u25B2", fail: "\u2716", unknown: "?", info: "i" };
    el.innerHTML = `<h2>Setup &amp; Models</h2>
    <section><h4>Requirements</h4>${checks.map((c) => `<div class="check ${c.status}"><span class="ic">${icon[c.status]}</span>
      <div><b>${esc(c.label)}</b><div class="small">${esc(c.detail)}</div>${c.fix ? `<div class="fix">${esc(c.fix)}</div>` : ""}</div></div>`).join("")}
      <button id="recheck">Re-check</button></section>
    <section><h4>Model configuration</h4>
      <form id="mform">
        <label>Ollama address<input name="ollama_url" value="${esc(cfg.ollama_url)}" placeholder="http://localhost:11434"></label>
        <p class="note">Standalone: http://localhost:11434 \xB7 Remote (Windows PC): http://&lt;pc-ip&gt;:11434</p>
        <label>Overseer model<input name="overseer" list="mlist" value="${esc(cfg.models.overseer)}"></label>
        <label>Worker model<input name="worker" list="mlist" value="${esc(cfg.models.worker)}"></label>
        <datalist id="mlist">${installed.map((m) => `<option value="${esc(m)}">`).join("")}</datalist>
        <div class="actions"><button class="primary">Save</button></div>
      </form>
      <p class="note">Model jobs at once: ${cfg.max_concurrent} (hard cap 2, enforced by the scheduler).</p></section>
    <section><h4>Test a model</h4>
      <p class="muted">Runs 3 small real requests on your hardware: a basic reply, a structured plan (JSON schema), and a native tool call. Takes from seconds to a few minutes on CPU.</p>
      <div class="toolbar"><input id="probe-model" list="mlist" value="${esc(cfg.models.overseer)}"><button id="probe" class="primary">Run test</button></div>
      <div id="probe-out"></div></section>`;
    $("#recheck", el).addEventListener("click", renderSetup);
    $("#mform", el).addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await api.put("/api/settings/models", Object.fromEntries(fd));
        toast("Model settings saved.");
        renderSetup();
      } catch (e) {
        toast(e.message, "err");
      }
    });
    $("#probe", el).addEventListener("click", async () => {
      const out = $("#probe-out", el), btn = $("#probe", el);
      btn.disabled = true;
      out.innerHTML = `<p class="muted">Testing\u2026 (waits its turn in the model queue)</p>`;
      try {
        const r = await api.post("/api/inference/probe", { model: $("#probe-model", el).value });
        out.innerHTML = `<p><b>${esc(r.verdict ?? "")}</b></p>${r.error ? `<p class="err">${esc(r.error)}</p>` : ""}
        ${r.capabilities ? `<p class="small">Ollama-reported capabilities: ${esc(r.capabilities.join(", "))}</p>` : ""}
        ${Object.entries(r.tests ?? {}).map(([k, t]) => `<div class="check ${t.passed ? "ok" : t.skipped ? "info" : "fail"}"><span class="ic">${t.passed ? "\u2714" : t.skipped ? "\u2013" : "\u2716"}</span>
        <div><b>${esc(k)}</b> ${t.latency_s != null ? `\xB7 ${t.latency_s}s` : ""} ${t.tokens_per_s ? `\xB7 ${t.tokens_per_s} tok/s` : ""}
        <div class="small">${esc(t.error ?? t.detail ?? "")}</div>${t.content ? `<pre>${esc(t.content)}</pre>` : ""}${t.tool_calls ? `<pre>${esc(JSON.stringify(t.tool_calls, null, 1))}</pre>` : ""}</div></div>`).join("")}`;
      } catch (e) {
        out.innerHTML = `<p class="err">${esc(e.message)}</p>`;
      }
      btn.disabled = false;
    });
  }
  function cap(s) {
    return s ? s[0].toUpperCase() + s.slice(1) : s;
  }

  // src/main.ts
  var canvas = document.getElementById("vault");
  async function loadState() {
    const s = await api.get("/api/state");
    store.layout = s.layout;
    store.roles = s.roles;
    store.characters = new Map(s.characters.map((c) => [c.id, c]));
    store.clock = s.clock;
    store.paused = s.control.simulation_paused;
    store.inferencePaused = s.control.inference_paused;
    store.occupancy = s.occupancy;
    applyRuntime(s.runtime, performance.now());
    updateHeader();
  }
  function updateHeader() {
    const pb = document.getElementById("btn-pause");
    pb.textContent = store.paused ? "\u25B6 Resume" : "\u275A\u275A Pause";
    const inf = store.inference;
    document.getElementById("pill-model").textContent = inf ? `Model jobs ${inf.active.length}/${inf.max_concurrent}${inf.queued ? ` \xB7 ${inf.queued} waiting` : ""}${inf.paused ? " \xB7 paused" : ""}` : "Model jobs \u2013";
    const op = document.getElementById("pill-ollama");
    op.textContent = store.ollamaReachable === null ? "Ollama ?" : store.ollamaReachable ? "Ollama online" : "Ollama offline";
    op.className = "pill " + (store.ollamaReachable ? "ok" : store.ollamaReachable === false ? "bad" : "");
    const cp = document.getElementById("pill-conn");
    cp.textContent = store.connected ? "Live" : "Reconnecting\u2026";
    cp.className = "pill " + (store.connected ? "ok" : "bad");
  }
  function connect() {
    const es = new EventSource("/api/stream");
    es.onopen = () => {
      store.connected = true;
      updateHeader();
    };
    es.onerror = () => {
      store.connected = false;
      updateHeader();
    };
    es.onmessage = (m) => {
      const msg = JSON.parse(m.data);
      const now = performance.now();
      switch (msg.kind) {
        case "hello":
        case "tick":
          store.clock = msg.clock;
          store.paused = msg.paused;
          store.occupancy = msg.occupancy;
          applyRuntime(msg.characters, now);
          updateHeader();
          if (currentTab() === "inspector" || currentTab() === "workers") refreshActive(false);
          break;
        case "event":
          onLiveEvent(msg.event);
          if (msg.event.type === "control") pollControl();
          break;
        case "inference":
          store.inference = msg.stats;
          updateHeader();
          break;
        case "characters_changed":
        case "resync":
          loadState().then(() => refreshActive(true));
          break;
      }
    };
  }
  async function pollControl() {
    const c = await api.get("/api/control/status");
    store.paused = c.simulation_paused;
    store.inferencePaused = c.inference_paused;
    updateHeader();
  }
  async function pollSystem() {
    try {
      const s = await api.get("/api/system");
      store.ollamaReachable = s.ollama.reachable ?? null;
      store.inference = s.inference;
      updateHeader();
      if (currentTab() === "server") renderServer();
    } catch {
    }
  }
  function resize() {
    const r = canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(r.width * dpr);
    canvas.height = Math.round(r.height * dpr);
    canvas.style.width = `${r.width}px`;
    canvas.style.height = `${r.height}px`;
  }
  function frame(now) {
    draw(canvas, now);
    requestAnimationFrame(frame);
  }
  function canvasPoint(ev) {
    const r = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    return { x: (ev.clientX - r.left) * dpr, y: (ev.clientY - r.top) * dpr };
  }
  async function main() {
    initTabs();
    resize();
    window.addEventListener("resize", resize);
    canvas.addEventListener("mousemove", (ev) => {
      const p = canvasPoint(ev);
      store.hover = hitTest(canvas, p.x, p.y, performance.now());
      canvas.style.cursor = store.hover ? "pointer" : "default";
    });
    canvas.addEventListener("click", (ev) => {
      const p = canvasPoint(ev);
      select(hitTest(canvas, p.x, p.y, performance.now()));
    });
    document.getElementById("btn-pause").addEventListener("click", async () => {
      await api.post(`/api/control/${store.paused ? "resume" : "pause"}`);
      pollControl();
    });
    document.getElementById("btn-stop").addEventListener("click", async () => {
      if (!confirm("EMERGENCY STOP: freeze the simulation and cancel all waiting model requests?")) return;
      const r = await api.post("/api/control/emergency-stop");
      toast(`Emergency stop: ${r.cancelled_requests} request(s) cancelled. Press Resume to continue.`, "err");
      pollControl();
    });
    await loadState();
    connect();
    pollSystem();
    setInterval(pollSystem, 4e3);
    showTab("inspector");
    requestAnimationFrame(frame);
  }
  main().catch((e) => {
    document.body.insertAdjacentHTML("afterbegin", `<div class="fatal">Could not start the Vault interface: ${String(e)}</div>`);
  });
})();
