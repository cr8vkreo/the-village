import { api } from "./api";
import { charName, emit, roomName, STATE_LABEL, store } from "./store";
import type { Character, ScheduleBlock, VaultEvent } from "./types";

const $ = <T extends HTMLElement = HTMLElement>(sel: string, root: ParentNode = document) => root.querySelector(sel) as T;
export const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));

export function fmtVaultTime(minutes: number): string {
  const day = Math.floor(minutes / 1440) + 1, m = Math.floor(minutes % 1440);
  return `D${day} ${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

export function toast(msg: string, kind: "ok" | "err" = "ok") {
  const t = document.createElement("div");
  t.className = `toast ${kind}`; t.textContent = msg;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 4500);
}

// ---------------- tabs ----------------
let activeTab = "inspector";
export function initTabs() {
  document.querySelectorAll<HTMLButtonElement>(".tab").forEach(btn => btn.addEventListener("click", () => showTab(btn.dataset.tab!)));
}
export function showTab(tab: string) {
  activeTab = tab;
  document.querySelectorAll<HTMLButtonElement>(".tab").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll<HTMLElement>(".panel").forEach(p => p.classList.toggle("hidden", p.id !== `panel-${tab}`));
  refreshActive(true);
}
export function currentTab() { return activeTab; }

export function refreshActive(force = false) {
  if (activeTab === "inspector") renderInspector(force);
  else if (activeTab === "workers") renderWorkers();
  else if (activeTab === "events") { if (force) loadEvents(true); }
  else if (activeTab === "server") renderServer();
  else if (activeTab === "setup" && force) renderSetup();
}

// ---------------- inspector ----------------
let inspectorKey = "";
let detail: any = null;

export async function select(target: { kind: "character" | "room"; id: string } | null) {
  store.selected = target;
  detail = null;
  if (target?.kind === "character") {
    try { detail = await api.get(`/api/characters/${target.id}`); } catch { detail = null; }
  }
  if (activeTab !== "inspector") showTab("inspector"); else renderInspector(true);
  emit("selection");
}

function renderInspector(force: boolean) {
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
  if (!ch) { el.innerHTML = `<div class="empty">That resident no longer exists.</div>`; return; }
  const key = `c:${ch.id}`;
  if (force || inspectorKey !== key) {
    inspectorKey = key;
    el.innerHTML = characterHTML(ch);
    $("#btn-edit", el).addEventListener("click", () => openCharacterForm(ch));
    const del = el.querySelector<HTMLButtonElement>("#btn-remove");
    del?.addEventListener("click", async () => {
      if (!confirm(`Remove ${ch.name} from the Vault? Their profile is archived and history kept.`)) return;
      try { await api.del(`/api/characters/${ch.id}`); toast(`${ch.name} removed.`); select(null); }
      catch (e) { toast((e as Error).message, "err"); }
    });
  }
  if (rt) {
    $("#live-state", el).innerHTML = `<span class="badge st-${esc(rt.state)}">${esc(STATE_LABEL[rt.state] ?? rt.state)}</span>`;
    $("#live-activity", el).textContent = rt.activity;
    $("#live-room", el).textContent = roomName(rt.room_id) + (rt.goal_room && rt.goal_room !== rt.room_id ? `  →  ${roomName(rt.goal_room)}` : "");
    $("#live-energy", el).style.width = `${Math.round(rt.energy * 100)}%`;
    $("#live-task", el).textContent = rt.current_task_id ?? "None (task system arrives in Milestone 3)";
  }
}

function characterHTML(ch: Character): string {
  const list = (xs: string[]) => xs.length ? xs.map(x => `<span class="chip">${esc(x)}</span>`).join("") : `<span class="muted">none</span>`;
  const rels = (detail?.relationships ?? []) as { with: string; familiarity: number; encounters: number }[];
  const events = (detail?.recent_events ?? []) as VaultEvent[];
  return `
  <div class="profile-head">
    <div class="swatch" style="background:${esc(ch.appearance.suit)};border-color:${esc(ch.appearance.accent)}"></div>
    <div><h2>${esc(ch.name)}</h2><div class="muted">${esc(ch.is_overseer ? "Overseer" : cap(ch.role))} · ${esc(ch.department)}</div></div>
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
  <section><h4>Daily schedule</h4><table class="sched">${ch.schedule.map(b =>
    `<tr><td>${esc(b.start)}–${esc(b.end)}</td><td>${esc(b.kind)}</td><td>${esc(resolveRoomLabel(b.room, ch))}</td></tr>`).join("")}</table>
    <p class="note">Change times shift by up to ±12 min each day so residents don't move in lockstep.</p></section>
  <section><h4>Relationships</h4>${rels.length ? rels.map(r =>
    `<div class="rel"><span>${esc(charName(r.with))}</span><span class="muted">${r.encounters} encounter${r.encounters === 1 ? "" : "s"}</span>
     <div class="bar small"><div style="width:${Math.round(r.familiarity * 100)}%"></div></div></div>`).join("")
    : `<span class="muted">No encounters yet.</span>`}</section>
  <section><h4>Recent activity</h4>${events.length ? `<ul class="evlist">${events.map(eventLI).join("")}</ul>` : `<span class="muted">Nothing yet.</span>`}</section>
  <section><h4>Memories, work history, conversations</h4><p class="muted">Not built yet: memory arrives in Milestone 6, tasks in Milestone 3, conversations in Milestone 5.</p></section>`;
}

function resolveRoomLabel(room: string, ch: Character) {
  if (room === "@home") return roomName(ch.home_room);
  if (room === "@work") return roomName(ch.work_room);
  if (room === "@preferred") return "Preferred room (weighted pick)";
  return roomName(room);
}

function renderRoom(el: HTMLElement, id: string, force: boolean) {
  const r = store.layout?.rooms.find(x => x.id === id);
  if (!r) return;
  const occ = store.occupancy[id] ?? [];
  const key = `r:${id}:${occ.join(",")}`;
  if (!force && key === inspectorKey && id !== "server") return;
  inspectorKey = key;
  const heading = [...store.runtime.values()].filter(rt => rt.goal_room === id && rt.room_id !== id);
  el.innerHTML = `
    <h2>${esc(r.name)}</h2><p class="muted">${esc(r.purpose)}</p>
    <section><h4>Occupancy ${occ.length}/${r.capacity}</h4>${occ.length ? occ.map(cid => {
      const rt = store.runtime.get(cid)!;
      return `<div class="row link" data-cid="${esc(cid)}"><b>${esc(charName(cid))}</b><span class="muted">${esc(rt.activity)}</span></div>`;
    }).join("") : `<span class="muted">Empty.</span>`}</section>
    ${heading.length ? `<section><h4>On the way here</h4>${heading.map(rt =>
      `<div class="row link" data-cid="${esc(rt.id)}">${esc(charName(rt.id))}</div>`).join("")}</section>` : ""}
    ${id === "server" ? `<section><h4>Live status</h4><div id="room-server"></div><button id="goto-server">Open Server Room panel</button></section>` : ""}
    ${id === "comms" ? `<section><h4>Communications</h4><p class="muted">Live conversation feeds arrive in Milestone 5. The full event log is under the Events tab.</p></section>` : ""}
    ${id === "overseer" ? `<section><h4>Overseer chat</h4><p class="muted">Talking to the Overseer arrives in Milestone 2.</p></section>` : ""}`;
  el.querySelectorAll<HTMLElement>("[data-cid]").forEach(n => n.addEventListener("click", () => select({ kind: "character", id: n.dataset.cid! })));
  el.querySelector("#goto-server")?.addEventListener("click", () => showTab("server"));
  if (id === "server") {
    const s = store.inference;
    $("#room-server", el).innerHTML = `Ollama: <b class="${store.ollamaReachable ? "ok" : "bad"}">${store.ollamaReachable === null ? "checking" : store.ollamaReachable ? "online" : "offline"}</b><br>
      Model jobs: ${s ? `${s.active.length}/${s.max_concurrent} running, ${s.queued} queued` : "-"}`;
  }
}

// ---------------- workers ----------------
export function renderWorkers() {
  const el = $("#panel-workers");
  if (!el.dataset.ready) {
    el.innerHTML = `<div class="toolbar"><input id="w-search" placeholder="Search name, skill…"><select id="w-role"><option value="">All roles</option></select>
      <select id="w-state"><option value="">All states</option>${Object.entries(STATE_LABEL).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
      <button id="w-new" class="primary">+ New resident</button></div><div id="w-list"></div>`;
    el.dataset.ready = "1";
    ["#w-search", "#w-role", "#w-state"].forEach(s => $(s, el).addEventListener("input", renderWorkers));
    $("#w-new", el).addEventListener("click", () => openCharacterForm(null));
  }
  const roleSel = $<HTMLSelectElement>("#w-role", el);
  if (roleSel.options.length - 1 !== store.roles.length) {
    roleSel.innerHTML = `<option value="">All roles</option>` + store.roles.map(r => `<option value="${r}">${cap(r)}</option>`).join("");
  }
  const q = $<HTMLInputElement>("#w-search", el).value.toLowerCase();
  const role = roleSel.value, st = $<HTMLSelectElement>("#w-state", el).value;
  const rows = [...store.characters.values()].filter(c => {
    const rt = store.runtime.get(c.id);
    const hay = [c.name, c.role, c.department, c.specialty, ...c.skills, ...c.interests].join(" ").toLowerCase();
    return (!q || hay.includes(q)) && (!role || c.role === role) && (!st || rt?.state === st);
  });
  $("#w-list", el).innerHTML = rows.map(c => {
    const rt = store.runtime.get(c.id);
    return `<div class="card link" data-cid="${esc(c.id)}"><div class="swatch sm" style="background:${esc(c.appearance.suit)}"></div>
      <div class="grow"><b>${esc(c.name)}</b><div class="muted">${esc(c.is_overseer ? "Overseer" : cap(c.role))} · ${esc(roomName(rt?.room_id))}</div></div>
      <span class="badge st-${esc(rt?.state)}">${esc(STATE_LABEL[rt?.state ?? ""] ?? "")}</span></div>`;
  }).join("") || `<p class="muted">No residents match.</p>`;
  el.querySelectorAll<HTMLElement>("[data-cid]").forEach(n => n.addEventListener("click", () => select({ kind: "character", id: n.dataset.cid! })));
}

// ---------------- create / edit form ----------------
const KINDS = ["work", "break", "rest", "free", "social"];

export function openCharacterForm(ch: Character | null) {
  const dlg = $<HTMLDialogElement>("#dlg");
  const rooms = store.layout!.rooms;
  const roomOpts = (sel: string, extra = false) =>
    (extra ? ["@work", "@home", "@preferred"] : []).concat(rooms.map(r => r.id))
      .map(id => `<option value="${id}" ${id === sel ? "selected" : ""}>${id.startsWith("@") ? { "@work": "(work room)", "@home": "(home room)", "@preferred": "(preferred room)" }[id] : esc(roomName(id))}</option>`).join("");
  const a = ch?.appearance ?? { suit: "#3c6e8f", accent: "#e0b040", skin: "#d2a27f", hair: "#3a2a1a", hair_style: "short" };
  const schedule: ScheduleBlock[] = ch?.schedule ?? [];
  dlg.innerHTML = `<form method="dialog" id="cform">
    <h2>${ch ? `Edit ${esc(ch.name)}` : "New resident"}</h2>
    <div class="grid2">
      <label>Name<input name="name" required value="${esc(ch?.name ?? "")}"></label>
      <label>Role${ch ? `<input disabled value="${esc(ch.role)}">` : `<select name="role">${store.roles.filter(r => r !== "overseer").map(r => `<option>${r}</option>`).join("")}</select>`}</label>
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
      ${(["suit", "accent", "skin", "hair"] as const).map(k => `<label>${k}<input type="color" name="ap_${k}" value="${esc(a[k])}"></label>`).join("")}
      <label>hair style<select name="ap_hair_style">${["short", "long", "bun"].map(s => `<option ${a.hair_style === s ? "selected" : ""}>${s}</option>`).join("")}</select></label>
    </div></fieldset>
    <fieldset><legend>Daily schedule ${ch ? "" : "(leave empty to use the role's default)"}</legend>
      <table class="sched-edit"><tbody id="sched-rows"></tbody></table>
      <button type="button" id="add-block">+ Add block</button>
      <p class="note">Blocks must cover 00:00 to 24:00 with no gaps.</p></fieldset>
    <p id="form-err" class="err"></p>
    <div class="actions"><button value="cancel" formnovalidate>Cancel</button><button id="save" class="primary" value="save">Save</button></div>
  </form>`;
  const tbody = $("#sched-rows", dlg);
  const addRow = (b?: ScheduleBlock) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td><input class="t" value="${esc(b?.start ?? "")}" placeholder="HH:MM"></td><td><input class="t" value="${esc(b?.end ?? "")}" placeholder="HH:MM"></td>
      <td><select>${KINDS.map(k => `<option ${b?.kind === k ? "selected" : ""}>${k}</option>`).join("")}</select></td>
      <td><select>${roomOpts(b?.room ?? "@work", true)}</select></td><td><button type="button" class="x">✕</button></td>`;
    tr.querySelector(".x")!.addEventListener("click", () => tr.remove());
    tbody.appendChild(tr);
  };
  schedule.forEach(addRow);
  $("#add-block", dlg).addEventListener("click", () => addRow());
  $("#save", dlg).addEventListener("click", async ev => {
    ev.preventDefault();
    const f = $<HTMLFormElement>("#cform", dlg);
    const fd = new FormData(f);
    const csv = (k: string) => String(fd.get(k) ?? "").split(",").map(s => s.trim()).filter(Boolean);
    const blocks = [...tbody.querySelectorAll("tr")].map(tr => {
      const ins = tr.querySelectorAll("input"), sels = tr.querySelectorAll("select");
      return { start: ins[0].value.trim(), end: ins[1].value.trim(), kind: sels[0].value, room: sels[1].value };
    });
    const payload: Record<string, unknown> = {
      name: fd.get("name"), department: fd.get("department") || undefined, specialty: fd.get("specialty"),
      personality: fd.get("personality"), communication_style: fd.get("communication_style"), backstory: fd.get("backstory"),
      interests: csv("interests"), work_room: fd.get("work_room"), home_room: fd.get("home_room"),
      appearance: { suit: fd.get("ap_suit"), accent: fd.get("ap_accent"), skin: fd.get("ap_skin"), hair: fd.get("ap_hair"), hair_style: fd.get("ap_hair_style") },
    };
    for (const k of ["skills", "tools", "permissions"]) { const v = csv(k); if (ch || v.length) payload[k] = v; }
    if (blocks.length) payload.schedule = blocks;
    try {
      let saved: Character;
      if (ch) saved = await api.put<Character>(`/api/characters/${ch.id}`, payload);
      else {
        payload.role = fd.get("role");
        if (!fd.get("work_room") || !payload.work_room) delete payload.work_room;
        saved = await api.post<Character>("/api/characters", payload);
      }
      dlg.close();
      toast(`${saved.name} saved.`);
      store.characters.set(saved.id, saved);
      select({ kind: "character", id: saved.id });
    } catch (e) { $("#form-err", dlg).textContent = (e as Error).message; }
  });
  if (!ch) {
    // New resident: work room follows the chosen role until the owner changes it.
    const roleSel = dlg.querySelector<HTMLSelectElement>('select[name="role"]')!;
    const wr = dlg.querySelector<HTMLSelectElement>('select[name="work_room"]')!;
    const roleRoom: Record<string, string> = { researcher: "research", archivist: "archives", engineer: "engineering", inspector: "inspection" };
    const sync = () => { if (roleRoom[roleSel.value]) wr.value = roleRoom[roleSel.value]; };
    roleSel.addEventListener("change", sync); sync();
  }
  dlg.showModal();
}

// ---------------- events ----------------
let oldestEventId: number | null = null;
export function eventLI(e: VaultEvent): string {
  return `<li class="imp${e.importance}"><span class="t">${fmtVaultTime(e.vault_time)}</span> <span class="ty">${esc(e.type)}</span> ${esc(e.summary)}</li>`;
}

export async function loadEvents(reset: boolean) {
  const el = $("#panel-events");
  if (!el.dataset.ready) {
    el.innerHTML = `<div class="toolbar"><select id="e-type"><option value="">All types</option>${["movement", "encounter", "activity", "character", "system", "control", "settings"].map(t => `<option>${t}</option>`).join("")}</select>
      <select id="e-actor"></select><select id="e-room"></select>
      <select id="e-imp"><option value="0">All importance</option><option value="2">Notable+</option><option value="3">Important+</option></select></div>
      <ul id="e-list" class="evlist big"></ul><button id="e-more">Load older</button>`;
    el.dataset.ready = "1";
    ["#e-type", "#e-actor", "#e-room", "#e-imp"].forEach(s => $(s, el).addEventListener("change", () => loadEvents(true)));
    $("#e-more", el).addEventListener("click", () => loadEvents(false));
  }
  const actorSel = $<HTMLSelectElement>("#e-actor", el), roomSel = $<HTMLSelectElement>("#e-room", el);
  if (reset) {
    const a = actorSel.value, r = roomSel.value;
    actorSel.innerHTML = `<option value="">All residents</option>` + [...store.characters.values()].map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
    roomSel.innerHTML = `<option value="">All rooms</option>` + store.layout!.rooms.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join("");
    actorSel.value = a; roomSel.value = r;
  }
  const params = new URLSearchParams({ limit: "60", type: $<HTMLSelectElement>("#e-type", el).value, actor: actorSel.value,
    room: roomSel.value, min_importance: $<HTMLSelectElement>("#e-imp", el).value });
  if (!reset && oldestEventId) params.set("before", String(oldestEventId));
  const events = await api.get<VaultEvent[]>(`/api/events?${params}`);
  const list = $("#e-list", el);
  if (reset) list.innerHTML = "";
  list.insertAdjacentHTML("beforeend", events.map(eventLI).join(""));
  if (events.length) oldestEventId = events[events.length - 1].id;
}

export function onLiveEvent(e: VaultEvent) {
  const ticker = $("#ticker");
  ticker.insertAdjacentHTML("afterbegin", eventLI(e));
  while (ticker.children.length > 6) ticker.lastElementChild!.remove();
  if (activeTab === "events") {
    const el = $("#panel-events");
    const f = (s: string) => (el.querySelector(s) as HTMLSelectElement | null)?.value ?? "";
    const ok = (!f("#e-type") || f("#e-type") === e.type) && (!f("#e-actor") || f("#e-actor") === e.actor_id)
      && (!f("#e-room") || f("#e-room") === e.room_id) && e.importance >= Number(f("#e-imp") || 0);
    if (ok) $("#e-list", el)?.insertAdjacentHTML("afterbegin", eventLI(e));
  }
}

// ---------------- server room ----------------
export async function renderServer() {
  const el = $("#panel-server");
  let s: any;
  try { s = await api.get("/api/system"); } catch (e) { el.innerHTML = `<p class="err">Cannot reach the Vault backend: ${esc((e as Error).message)}</p>`; return; }
  const o = s.ollama, inf = s.inference, h = s.host;
  const gpu = s.gpu?.gpus?.length ? s.gpu.gpus.map((g: any) => `${esc(g.name)}: ${g.mem_used_mb}/${g.mem_total_mb} MB, ${g.util_pct}% busy, ${g.temp_c}°C`).join("<br>")
    : "No NVIDIA GPU detected on the machine running the Vault.";
  el.innerHTML = `
    <h2>Server Room</h2>
    <section><h4>Ollama</h4>
      <div class="kv"><span>Address</span><b>${esc(o.base_url ?? "")}</b></div>
      <div class="kv"><span>Status</span><b class="${o.reachable ? "ok" : "bad"}">${o.reachable === undefined || o.reachable === null ? "checking…" : o.reachable ? `online (v${esc(o.version)}, ${o.latency_ms} ms)` : "offline"}</b></div>
      ${o.error ? `<p class="err small">${esc(o.error)}</p>` : ""}
      ${o.configured ? Object.entries(o.configured).map(([role, c]: [string, any]) => `<div class="kv"><span>${cap(role)} model</span><b class="${c.installed ? "ok" : c.installed === null ? "" : "warn"}">${esc(c.model)} ${c.installed ? "✓ installed" : c.installed === null ? "(unknown while offline)" : "✗ not installed"}</b></div>`).join("") : ""}
      <h5>Installed models</h5>${o.models?.length ? `<table class="mini">${o.models.map((m: any) => `<tr><td>${esc(m.name)}</td><td>${esc(m.parameters ?? "")}</td><td>${esc(m.quantization ?? "")}</td><td>${m.size_gb} GB</td></tr>`).join("")}</table>` : `<span class="muted">none / unknown</span>`}
      <h5>Loaded in memory now</h5>${o.loaded?.length ? o.loaded.map((m: any) => `<div class="kv"><span>${esc(m.name)}</span><b>${m.size_gb} GB (${m.vram_gb} GB on GPU)</b></div>`).join("") : `<span class="muted">none (models load on demand and unload when idle)</span>`}
    </section>
    <section><h4>Model request queue</h4>
      <div class="kv"><span>Running</span><b>${inf.active.length} / ${inf.max_concurrent} (hard cap ${inf.hard_limit})</b></div>
      <div class="kv"><span>Waiting</span><b>${inf.queued}</b></div>
      <div class="kv"><span>Completed / failed</span><b>${inf.completed} / ${inf.failed}</b></div>
      <div class="kv"><span>Inference</span><b class="${inf.paused ? "warn" : "ok"}">${inf.paused ? "paused" : "accepting"}</b></div>
      ${inf.active.map((j: any) => `<div class="kv"><span>${esc(j.requester)}: ${esc(j.purpose)}</span><b>${j.running_s}s</b></div>`).join("")}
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
      <div class="kv"><span>Size</span><b>${s.database.size_mb} MB · schema ${esc(s.database.schema_version)} · ${s.database.events} events</b></div>
      <button id="btn-backup">Back up database now</button>
    </section>`;
  $("#btn-backup", el).addEventListener("click", async () => {
    try { const r = await api.post<{ path: string }>("/api/backup"); toast(`Backup saved: ${r.path}`); } catch (e) { toast((e as Error).message, "err"); }
  });
}

// ---------------- setup & models ----------------
export async function renderSetup() {
  const el = $("#panel-setup");
  el.innerHTML = `<h2>Setup &amp; Models</h2><p class="muted">Checking requirements…</p>`;
  const [checks, cfg] = await Promise.all([api.get<any[]>("/api/setup"), api.get<any>("/api/settings/models")]);
  const sys = await api.get<any>("/api/system");
  const installed: string[] = (sys.ollama.models ?? []).map((m: any) => m.name);
  const icon: Record<string, string> = { ok: "✔", warn: "▲", fail: "✖", unknown: "?", info: "i" };
  el.innerHTML = `<h2>Setup &amp; Models</h2>
    <section><h4>Requirements</h4>${checks.map(c => `<div class="check ${c.status}"><span class="ic">${icon[c.status]}</span>
      <div><b>${esc(c.label)}</b><div class="small">${esc(c.detail)}</div>${c.fix ? `<div class="fix">${esc(c.fix)}</div>` : ""}</div></div>`).join("")}
      <button id="recheck">Re-check</button></section>
    <section><h4>Model configuration</h4>
      <form id="mform">
        <label>Ollama address<input name="ollama_url" value="${esc(cfg.ollama_url)}" placeholder="http://localhost:11434"></label>
        <p class="note">Standalone: http://localhost:11434 · Remote (Windows PC): http://&lt;pc-ip&gt;:11434</p>
        <label>Overseer model<input name="overseer" list="mlist" value="${esc(cfg.models.overseer)}"></label>
        <label>Worker model<input name="worker" list="mlist" value="${esc(cfg.models.worker)}"></label>
        <datalist id="mlist">${installed.map(m => `<option value="${esc(m)}">`).join("")}</datalist>
        <div class="actions"><button class="primary">Save</button></div>
      </form>
      <p class="note">Model jobs at once: ${cfg.max_concurrent} (hard cap 2, enforced by the scheduler).</p></section>
    <section><h4>Test a model</h4>
      <p class="muted">Runs 3 small real requests on your hardware: a basic reply, a structured plan (JSON schema), and a native tool call. Takes from seconds to a few minutes on CPU.</p>
      <div class="toolbar"><input id="probe-model" list="mlist" value="${esc(cfg.models.overseer)}"><button id="probe" class="primary">Run test</button></div>
      <div id="probe-out"></div></section>`;
  $("#recheck", el).addEventListener("click", renderSetup);
  $("#mform", el).addEventListener("submit", async ev => {
    ev.preventDefault();
    const fd = new FormData(ev.target as HTMLFormElement);
    try { await api.put("/api/settings/models", Object.fromEntries(fd)); toast("Model settings saved."); renderSetup(); }
    catch (e) { toast((e as Error).message, "err"); }
  });
  $("#probe", el).addEventListener("click", async () => {
    const out = $("#probe-out", el), btn = $<HTMLButtonElement>("#probe", el);
    btn.disabled = true; out.innerHTML = `<p class="muted">Testing… (waits its turn in the model queue)</p>`;
    try {
      const r = await api.post<any>("/api/inference/probe", { model: $<HTMLInputElement>("#probe-model", el).value });
      out.innerHTML = `<p><b>${esc(r.verdict ?? "")}</b></p>${r.error ? `<p class="err">${esc(r.error)}</p>` : ""}
        ${r.capabilities ? `<p class="small">Ollama-reported capabilities: ${esc(r.capabilities.join(", "))}</p>` : ""}
        ${Object.entries(r.tests ?? {}).map(([k, t]: [string, any]) => `<div class="check ${t.passed ? "ok" : t.skipped ? "info" : "fail"}"><span class="ic">${t.passed ? "✔" : t.skipped ? "–" : "✖"}</span>
        <div><b>${esc(k)}</b> ${t.latency_s != null ? `· ${t.latency_s}s` : ""} ${t.tokens_per_s ? `· ${t.tokens_per_s} tok/s` : ""}
        <div class="small">${esc(t.error ?? t.detail ?? "")}</div>${t.content ? `<pre>${esc(t.content)}</pre>` : ""}${t.tool_calls ? `<pre>${esc(JSON.stringify(t.tool_calls, null, 1))}</pre>` : ""}</div></div>`).join("")}`;
    } catch (e) { out.innerHTML = `<p class="err">${esc((e as Error).message)}</p>`; }
    btn.disabled = false;
  });
}

function cap(s: string) { return s ? s[0].toUpperCase() + s.slice(1) : s; }
