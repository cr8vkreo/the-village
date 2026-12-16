import { api } from "./api";
import { draw, hitTest } from "./render";
import { applyRuntime, store } from "./store";
import type { Character } from "./types";
import { currentTab, initTabs, onLiveEvent, refreshActive, renderServer, select, showTab, toast } from "./ui";

const canvas = document.getElementById("vault") as HTMLCanvasElement;

async function loadState() {
  const s = await api.get<any>("/api/state");
  store.layout = s.layout;
  store.roles = s.roles;
  store.characters = new Map((s.characters as Character[]).map(c => [c.id, c]));
  store.clock = s.clock;
  store.paused = s.control.simulation_paused;
  store.inferencePaused = s.control.inference_paused;
  store.occupancy = s.occupancy;
  applyRuntime(s.runtime, performance.now());
  updateHeader();
}

function updateHeader() {
  const pb = document.getElementById("btn-pause")!;
  pb.textContent = store.paused ? "▶ Resume" : "❚❚ Pause";
  const inf = store.inference;
  document.getElementById("pill-model")!.textContent = inf ? `Model jobs ${inf.active.length}/${inf.max_concurrent}${inf.queued ? ` · ${inf.queued} waiting` : ""}${inf.paused ? " · paused" : ""}` : "Model jobs –";
  const op = document.getElementById("pill-ollama")!;
  op.textContent = store.ollamaReachable === null ? "Ollama ?" : store.ollamaReachable ? "Ollama online" : "Ollama offline";
  op.className = "pill " + (store.ollamaReachable ? "ok" : store.ollamaReachable === false ? "bad" : "");
  const cp = document.getElementById("pill-conn")!;
  cp.textContent = store.connected ? "Live" : "Reconnecting…";
  cp.className = "pill " + (store.connected ? "ok" : "bad");
}

function connect() {
  const es = new EventSource("/api/stream");
  es.onopen = () => { store.connected = true; updateHeader(); };
  es.onerror = () => { store.connected = false; updateHeader(); }; // EventSource retries automatically
  es.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    const now = performance.now();
    switch (msg.kind) {
      case "hello":
      case "tick":
        store.clock = msg.clock; store.paused = msg.paused; store.occupancy = msg.occupancy;
        applyRuntime(msg.characters, now);
        updateHeader();
        if (currentTab() === "inspector" || currentTab() === "workers") refreshActive(false);
        break;
      case "event":
        onLiveEvent(msg.event);
        if (msg.event.type === "control") pollControl();
        break;
      case "inference":
        store.inference = msg.stats; updateHeader(); break;
      case "characters_changed":
      case "resync":
        loadState().then(() => refreshActive(true));
        break;
    }
  };
}

async function pollControl() {
  const c = await api.get<any>("/api/control/status");
  store.paused = c.simulation_paused; store.inferencePaused = c.inference_paused; updateHeader();
}

async function pollSystem() {
  try {
    const s = await api.get<any>("/api/system");
    store.ollamaReachable = s.ollama.reachable ?? null;
    store.inference = s.inference;
    updateHeader();
    if (currentTab() === "server") renderServer();
  } catch { /* backend unreachable: connection pill already shows it */ }
}

function resize() {
  const r = canvas.parentElement!.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
  canvas.style.width = `${r.width}px`; canvas.style.height = `${r.height}px`;
}

function frame(now: number) {
  draw(canvas, now);
  requestAnimationFrame(frame);
}

function canvasPoint(ev: MouseEvent) {
  const r = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  return { x: (ev.clientX - r.left) * dpr, y: (ev.clientY - r.top) * dpr };
}

async function main() {
  initTabs();
  resize();
  window.addEventListener("resize", resize);
  canvas.addEventListener("mousemove", ev => {
    const p = canvasPoint(ev);
    store.hover = hitTest(canvas, p.x, p.y, performance.now());
    canvas.style.cursor = store.hover ? "pointer" : "default";
  });
  canvas.addEventListener("click", ev => {
    const p = canvasPoint(ev);
    select(hitTest(canvas, p.x, p.y, performance.now()));
  });
  document.getElementById("btn-pause")!.addEventListener("click", async () => {
    await api.post(`/api/control/${store.paused ? "resume" : "pause"}`); pollControl();
  });
  document.getElementById("btn-stop")!.addEventListener("click", async () => {
    if (!confirm("EMERGENCY STOP: freeze the simulation and cancel all waiting model requests?")) return;
    const r = await api.post<any>("/api/control/emergency-stop");
    toast(`Emergency stop: ${r.cancelled_requests} request(s) cancelled. Press Resume to continue.`, "err");
    pollControl();
  });
  await loadState();
  connect();
  pollSystem();
  setInterval(pollSystem, 4000);
  showTab("inspector");
  requestAnimationFrame(frame);
}

main().catch(e => { document.body.insertAdjacentHTML("afterbegin", `<div class="fatal">Could not start the Vault interface: ${String(e)}</div>`); });
