import type { Character, Clock, InferenceStats, Layout, Runtime, VaultEvent } from "./types";

export interface Motion { fromFloor: number; fromX: number; toFloor: number; toX: number; t0: number; }

/** Single shared state object for the interface. The backend is the source of truth. */
export const store = {
  layout: null as Layout | null,
  characters: new Map<string, Character>(),
  runtime: new Map<string, Runtime>(),
  motion: new Map<string, Motion>(),
  occupancy: {} as Record<string, string[]>,
  clock: null as Clock | null,
  paused: false,
  inferencePaused: false,
  inference: null as InferenceStats | null,
  ollamaReachable: null as boolean | null,
  events: [] as VaultEvent[],
  roles: [] as string[],
  selected: null as { kind: "character" | "room"; id: string } | null,
  hover: null as { kind: "character" | "room"; id: string } | null,
  connected: false,
  tickInterval: 500,
  listeners: new Set<(what: string) => void>(),
};

export function emit(what: string): void {
  for (const fn of store.listeners) fn(what);
}

/** Current interpolated position, so movement looks smooth between server ticks. */
export function displayPos(id: string, now: number): { floor: number; x: number; moving: boolean } {
  const m = store.motion.get(id);
  const rt = store.runtime.get(id);
  if (!m || !rt) return { floor: rt?.floor ?? 0, x: rt?.x ?? 0, moving: false };
  const a = Math.min(1, Math.max(0, (now - m.t0) / store.tickInterval));
  const floor = m.fromFloor + (m.toFloor - m.fromFloor) * a;
  const x = m.fromX + (m.toX - m.fromX) * a;
  const moving = Math.abs(m.toX - m.fromX) > 1e-3 || Math.abs(m.toFloor - m.fromFloor) > 1e-3;
  return { floor, x, moving };
}

export function applyRuntime(list: Runtime[], now: number): void {
  const seen = new Set<string>();
  for (const rt of list) {
    seen.add(rt.id);
    const cur = displayPos(rt.id, now);
    const had = store.runtime.has(rt.id);
    store.motion.set(rt.id, {
      fromFloor: had ? cur.floor : rt.floor, fromX: had ? cur.x : rt.x, toFloor: rt.floor, toX: rt.x, t0: now,
    });
    store.runtime.set(rt.id, rt);
  }
  for (const id of [...store.runtime.keys()]) if (!seen.has(id)) { store.runtime.delete(id); store.motion.delete(id); }
}

export function roomName(id: string | null | undefined): string {
  if (!id) return "Hallway";
  if (id === "elevator") return "Elevator";
  return store.layout?.rooms.find(r => r.id === id)?.name ?? id;
}

export function charName(id: string | null | undefined): string {
  if (!id) return "";
  return store.characters.get(id)?.name ?? id;
}

export const STATE_LABEL: Record<string, string> = {
  idle: "Idle", walking: "Walking", socializing: "Socializing", working: "Working", researching: "Researching",
  waiting_for_assignment: "Waiting for assignment", waiting_for_model: "Waiting for model", blocked: "Blocked",
  taking_break: "Taking a break", reporting: "Reporting to Overseer", awaiting_approval: "Awaiting approval",
};
