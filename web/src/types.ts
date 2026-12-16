export interface Room {
  id: string; name: string; floor: number; x0: number; x1: number;
  capacity: number; kind: string; purpose: string; spots: number[];
}
export interface Layout { width: number; floors: number; elevator_x: number; elevator_half_width: number; rooms: Room[]; }
export interface ScheduleBlock { start: string; end: string; kind: string; room: string; }
export interface Appearance { suit: string; accent: string; skin: string; hair: string; hair_style: string; }
export interface Character {
  id: string; name: string; role: string; department: string; is_overseer: boolean;
  appearance: Appearance; personality: string; communication_style: string; specialty: string; backstory: string;
  skills: string[]; tools: string[]; permissions: string[]; interests: string[];
  room_preferences: Record<string, number>; schedule: ScheduleBlock[]; home_room: string; work_room: string;
  created_at: string; updated_at: string;
}
export interface Runtime {
  id: string; floor: number; x: number; room_id: string | null; state: string; activity: string;
  goal_room: string | null; energy: number; facing: number; bubble: string | null; current_task_id: string | null;
}
export interface Clock { minutes: number; day: number; minute_of_day: number; label: string; }
export interface VaultEvent {
  id: number; ts: string; vault_time: number; type: string; actor_id: string | null; room_id: string | null;
  importance: number; summary: string; data: Record<string, unknown>;
}
export interface InferenceStats {
  max_concurrent: number; hard_limit: number; paused: boolean; queued: number; peak_active: number;
  completed: number; failed: number; last_error: string | null;
  active: { id: string; requester: string; purpose: string; model: string; running_s: number }[];
}
