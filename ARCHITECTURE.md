# THE VAULT: Architecture Plan and Roadmap

Status: **Milestone 1 (Foundation) built and tested.** Milestones 2 to 8 are planned below.
Date: 14 December 2026

---

## 1. What I found before building

| Question | Finding |
|---|---|
| Existing project? | None. New project, clean structure created. |
| Machine I could reach | Your **Windows PC** ("aiplayground") through the Claude desktop app. I could read its Ollama folder (read-only). I could **not** reach the MacBook. |
| Models installed on the Windows PC | Only **`qwen2.5-coder:7b`** (4.7 GB). **No Gemma 4 model is installed yet.** |
| Can I talk to your Ollama from here? | No. My build workspace runs in the cloud and cannot reach your home network. So I could not run a real model myself. Instead I built a **Test model** button that runs the checks on your hardware (see section 4). |
| Libraries available to build with | Python 3.13, Starlette, Uvicorn, Pydantic, psutil, SQLite, Node.js + TypeScript + esbuild. No internet package downloads in my workspace. |

## 2. Technology decisions, and why

| Area | Chosen | Instead of | Why |
|---|---|---|---|
| Backend web framework | **Starlette + Uvicorn** (Python) | FastAPI | FastAPI is a layer on top of Starlette. Using Starlette directly gives the same speed and features with one less dependency. Switching to FastAPI later is easy if wanted. |
| Live updates to the browser | **Server-Sent Events (SSE)** | WebSockets | The browser only needs a one-way live feed (positions, events). Commands use normal HTTP. SSE needs no extra library and browsers reconnect automatically. |
| Database | **SQLite** (one file, WAL mode) with numbered **migrations** | Postgres etc. | No server to run, survives restarts, built into Python. Before any schema upgrade the database is copied to `data/backups/`. |
| Vector database | **Not yet (decide at Milestone 6)** | Qdrant now | Qdrant is a separate server using real RAM. On a 16 GB MacBook that matters. Plan: start with SQLite + an embeddings table (`sqlite-vec` or plain cosine search). Move to Qdrant only if the library grows past what that handles (roughly 100k+ chunks). The retrieval code will sit behind one interface so swapping is contained. |
| Game rendering | **Plain HTML Canvas, written in TypeScript** | Phaser | The Vault is a side-view cross-section with simple figures. Canvas does that in ~400 lines with full control, no 1 MB engine, and it was something I could build and test here. If later you want sprite sheets, tile maps, or particle effects, Phaser can be dropped in without touching the backend. |
| Model access | **Ollama HTTP API** through one **gateway** | Direct calls everywhere | One door to the model = one place to enforce the 2-job limit, priorities, pause, emergency stop and error handling. |
| How the Overseer gives structured answers | **JSON-schema structured output** (primary), native tool calls (when proven) | Native tool calls only | Ollama can force any model's output to match a JSON schema. That works even for models without tool support, and every answer is still validated in Python before anything happens. |

**Python dependencies: 4** (`starlette`, `uvicorn`, `pydantic`, `psutil`). No compiler, no Node.js needed to run (the interface ships pre-built).

## 3. How the pieces fit

```
 Browser (optional)                 Backend process (keeps running without the browser)
 ┌───────────────────┐  HTTP + SSE  ┌──────────────────────────────────────────────────────┐
 │ Vault canvas      │◄────────────►│ API (Starlette)                                       │
 │ Inspector, Events │              │  ├─ Simulation engine  (ticks every 0.5 s, no AI)     │
 │ Residents, Server │              │  │    clock · routines · movement · encounters        │
 │ Setup & Models    │              │  ├─ Event bus  → events table + live push            │
 └───────────────────┘              │  ├─ Character repository (profiles, roles as data)   │
                                    │  ├─ Inference gateway  (MAX 2 jobs, priority queue)  │──► Ollama (this machine
                                    │  │    └─ model probe                                 │     or the Windows PC)
                                    │  └─ System monitor (CPU/RAM/GPU, Ollama, DB)         │
                                    │            │                                          │
                                    │        SQLite file (data/vault.db) + backups          │
                                    └──────────────────────────────────────────────────────┘
```

Key rule: **the simulation never waits for the model.** Walking, schedules and encounters are cheap code. The model will only be called for meaningful events (owner instruction, finished task, failure, decision), and those calls wait in the gateway queue while the Vault keeps living.

## 4. Gemma 4 and your hardware

What's published (I have not run it on your machines):
- Ollama's `gemma4` library lists sizes **e2b, e4b, 12b, 26b (MoE) and 31b**, tagged with tools, vision and thinking.
- Download sizes reported: e2b ≈ 7.2 GB, e4b ≈ 9.6 GB (these include vision/audio parts), 12b ≈ 7.6 GB.
- Google states native function-calling support.

What this means for you:

| Machine | Realistic choice | Notes |
|---|---|---|
| **Windows PC, GTX 1070 8 GB** | **gemma4:e4b** as Overseer, or **gemma4:e2b** if e4b is too slow | e4b is larger than 8 GB, so Ollama will split it between GPU and system RAM (you have 32 GB, fine) and it will be slower than a model that fits fully. e2b should fit on the GPU. 12b would not fit with room to work. |
| | `qwen2.5-coder:7b` (already installed) | Fits fully on the GPU. Good fallback and a natural Engineer model. |
| **MacBook, i7 CPU, 16 GB** | gemma4:e2b at most | Its old NVIDIA chip (GT 750M) is too old for Ollama's GPU support, so it's CPU-only. Expect slow replies; fine for background work, not snappy chat. **Remote inference mode (Vault on the Mac, Ollama on the PC) is the recommended setup.** |

Two important consequences:
1. **Use the same model for Overseer and workers on the 8 GB card.** Two different models would push each other out of GPU memory on every switch.
2. **The Vault's limit is 2 jobs; Ollama may still run them one at a time.** Two truly parallel requests to one model need `OLLAMA_NUM_PARALLEL=2` on the PC and enough memory. The Vault works either way: the second job simply waits.

**To verify on your hardware:** install the model (`ollama pull gemma4:e4b` on the PC), open **Setup & Models → Test a model**. It runs three real requests and reports pass/fail and speed:
1. basic reply, 2. a structured task plan (JSON schema), 3. a native tool call.
If (2) passes, the model can run the Overseer. (3) decides whether native tool calls are used or the JSON method is used instead.

## 5. Risks and limitations (honest list)

| Risk | Impact | Mitigation |
|---|---|---|
| Small local models make planning mistakes | Wrong delegation, poor reviews | Every model answer is schema-checked; the Inspector role reviews work; owner approval gates; tasks never auto-marked done. |
| Slow inference (CPU or split GPU) | Conversations and tasks take minutes | Priority queue (work before chat), short prompts, summarised memory, conversations kept to a few exchanges. |
| 8 GB VRAM | Can't run large models; model swapping is slow | One shared model; `keep_alive` tuning; the Server Room shows what's loaded. |
| Windows PC asleep/off | No AI available | Vault keeps running, shows "Ollama offline", queued work waits and resumes. Never claims to work while the host is off. |
| Computer use (mouse/keyboard) with a local model | Unreliable with small models | Milestone 7 starts with browser + file tools under strict permissions; desktop control only after the probe shows the model handles it, always behind approvals. |
| Web research needs internet | Unavailable offline | Research is optional; the Vault works fully offline with its own library. |

## 6. What is real now vs. not built yet

**Real and tested in Milestone 1**
- Persistent world: 9 rooms on 5 floors, elevator, characters, clock, events. Survives restarts, including unexpected stops (detected and reported).
- 5 residents with distinct identities (Overseer + Researcher, Archivist, Engineer, Inspector), stored as data. Create, edit, remove from the UI. Roles are templates in `data/roles.json`; new roles need no code.
- Daily routines with daily random variation, visible walking (no teleporting, floors change only by elevator), room occupancy with seats/stations, in-room wandering on breaks.
- Encounters: residents who meet sometimes greet each other (not always), recorded with a cooldown and building familiarity. This is the hook where real conversations attach in Milestone 5.
- States: residents only show "Waiting for assignment" during work hours, because no task system exists yet. "Working", "Socializing", etc. are reserved for when real tasks/conversations exist.
- Model gateway with the **hard 2-job cap**, priorities, pause, emergency stop, clear errors. Proven by tests with a stand-in Ollama.
- Server Room: Ollama status, installed/loaded models, queue, CPU/RAM/GPU, database. Setup screen with requirement checks, live model settings, model test.
- Owner controls: pause/resume, emergency stop.

**Not built yet (shown as such in the interface, never faked)**
Overseer chat, tasks, worker execution, conversations, memory, knowledge library, research, computer use, approval center, notifications.

## 6b. Brains, chain of command, pixel view (built December 2026)

- **Brains** (`vault_server/inference/brains.py`): each character can have its own provider + model
  (`characters.provider`, `characters.model`, migration 0003; empty = Vault default). The model call in
  `WorkManager.ask` resolves the speaker's brain. Providers: Local (Ollama) is connected; Claude and ChatGPT
  are listed as **not connected**, the API refuses to save them and `ask` refuses to call them.
- **Model catalog** `GET /api/models`: installed models, a curated recommended list (sizes from ollama.com,
  checked Dec 2026) with GPU fit from the real VRAM, who uses what, live downloads.
  `POST /api/models/pull {name, confirm:true}` downloads in the background with progress events; refused
  without `confirm`. `POST /api/characters/{id}/test` = one line in that character's voice (optionally with
  a model being tried out), through the normal queue (still max 2 at once).
- **Supervisor** role (seed: June Okafor, added once to existing Vaults, never re-added if removed):
  plans missions and reviews tasks. The Overseer writes the final report. Without a Supervisor the
  Overseer does both, as before.
- **Pixel game** (`game/`): Godot 2D, Kenney CC0 roguelike tiles. Map pre-rendered from the layout
  (`tools/render_map.py`), plain fallback if the layout changes. Characters are layered 16×16 parts
  (`assets/pixel/looks.json`), stored in the character's `appearance`. Residents editor for brain,
  personality and look. The 3D view is kept in `game-3d/`.

**Planned next for brains:** cloud providers behind the same `resolve()`; the Overseer on Claude/ChatGPT;
residents escalate jobs a local model can't do (live web research, images) to the cloud brain, each such
request visible and, where it costs money or leaves the PC, approved by the owner (Milestone 7 approvals).

## 6c. The village (December 2026)

- **World:** `vault_server/world/village.json` (50x34 tiles): buildings, water, roads, locations (the old
  room ids, so roles and schedules still work), plots for trees/crops/flowers/meals. `layout.py` builds
  the walkable grid and A* paths; positions are (x, y) tiles (migration 0004 resets positions once).
- **Village life:** `sim/activities.py`, plain code: idle residents pick activities by schedule block;
  results are saved in `world_objects` and grow with vault time.
- **Idle brainstorming:** `WorkManager._idea_talk`, money ideas only, two people, one at a time, paused
  when the PC is strained. Outcome schema `IDEA_OUTCOME_SCHEMA`; both must agree → `quests` row (pending)
  → owner approves (becomes a mission) or declines (remembered with the owner's note).
- **Two-person rule:** `converse()` refuses anything but two different people and takes a per-person
  lock, so a reviewer can't be in two report conversations at once; the second waits.
- **Memory:** `work/memory.py`, table `memories` + SQLite FTS5 index (word matching fallback). Written on
  mission completion, review revisions (lessons per role), conversation end (per person), quest decisions.
  Read when planning, working and brainstorming.
- **PC load:** `system/resources.py`, levels ok/busy/strained/overloaded with plain warnings and fixes;
  `GET /api/resources`, live `resources` stream messages, notifications on worsening.
- **Art:** `vault_server/art/` draws the map, objects and 16x24 4-direction walking sprites with the
  standard library (PNG writer in `canvas.py`), cached in `data/art/`.

## 6d. Claude, Overseer review, Village focus, Mac (December 2026)

- **Claude brains** (`inference/anthropic_client.py`, `inference/cloud.py`, `secrets_store.py`): any resident
  can think with Claude once an API key is saved in AI accounts. The key lives only in
  `config/secrets.json` (never in the database, events or logs; shown masked). A daily request cap and
  usage counter guard the bill. Any Claude error falls back to the local model, with a notice.
- **Overseer review of ideas** (`WorkManager._review_quest`, migration 0005): an idea both residents agree
  on goes to the Overseer, who forwards it (stars, notes, a tightened plan, the owner's steps) or turns it
  down with feedback that is saved as a memory. Only forwarded ideas notify the owner.
- **Village focus** (`work/focus.py`, `/api/focus`, game `focus_panel.gd`): the owner sets what idle pairs
  brainstorm about, a "what I'm looking for" brief, and a "don't get stuck on" list. These go into the idea
  prompts and the Overseer's review. Both prompts carry a fixed rule: an idea must be something the
  residents can make themselves as finished files, never "build an app/wrapper/platform first".
  Optional auto-start: the Overseer starts a FIRST VERSION of a 4-5 star idea without waiting. That only
  creates an ordinary mission (writing files inside the village); nothing is published, sent or paid, and
  it is recorded as the Overseer's decision, not the owner's.
- **Mac** (`Start Vault.command`, `scripts/backend.command`, `launcher.find_godot_mac`,
  `monitor.apple_silicon_gpu`): same flow as Windows. Apple Silicon's shared memory is counted as about
  two thirds graphics memory for "does this model fit".

## 6e. Expert talks, several talks at once, questions for the owner

- Focus gained `style` (brainstorm | experts), `talks_at_once` (1-4), `talk_length`, `owner_name`,
  `ask_owner`. Expert talks use `prompts.experts_style`: the opener picks an angle from their own expertise
  and asks the partner's; later lines answer, add their own expertise, and ask one follow-up question.
- `WorkManager.fill_idle_talks` (called by the scheduler each second) pairs free residents when more than
  one talk is allowed, preferring pairs who haven't talked, daytime only. Every talk is still exactly two
  people (talk locks). `_idle_talk_allowed` holds new talks while any request more important than SOCIAL is
  queued, while the PC is strained, and caps the number of idle talks. The 2-request hard limit is unchanged.
- `owner_questions` (migration 0006): the talk outcome may carry one question for the owner; deduplicated,
  max 6 open. Answers become owner_feedback memories and `owner_answers_digest()` is injected into every
  idle-talk context. API: GET /api/questions, POST /api/questions/{id}/answer|dismiss.

## 6f. Village Files, Library, receptionist, trips, evening meeting

- `work/library.py`: the owner's folder (`files.root`, default `Village Files`): Inbox, Library, My Businesses,
  Objectives.md, Finished Work, Archive. `documents` table (+ FTS5 when available) indexes Library, My
  Businesses, Objectives and Finished Work every 30 s. Text extraction is stdlib-only (txt/md/csv/json/html/
  docx; pdf with optional pypdf). The village writes only into Finished Work and Archive and only moves files
  out of the Inbox; `Library.write` refuses anything else and never overwrites.
- `work/jobs.py` (`VillageJobs.tick` from the scheduler): the receptionist's desk (files the Inbox with
  FILE_SCHEMA, summarises new owner files), solo Library trips (TRIP_PLAN → search → TRIP_RESULT → ideas with
  sources via `WorkManager.store_idea`), and the evening meeting: residents report one by one to the
  supervisor (two-person exchanges), the supervisor hands over to the Overseer, and one BRIEF_SCHEMA call
  decides every collected idea (`_apply_review`), saves `Finished Work/Daily Briefs/Day N brief.md`, and sets
  tomorrow's direction (injected into idea talks).
- Ideas now default to status `collected` (focus `overseer_review: daily`); `each` keeps the old per-idea review.
- Finished missions are saved to Finished Work (`missions.result_file`); declined / turned-down quests to
  Archive (`quests.archived_file`). Migration 0007.
- Talk robustness: cut-off JSON lines are rescued to the last full sentence; near-duplicate lines get one
  retry, then the talk ends. Resource warnings: the Overseer's own requests show "The Overseer is thinking";
  residents' requests only warn after 120 s.
- Village life: activities across the whole map (wild trees/flowers on open grass with spacing and caps,
  walks, berries, firewood, workshop, machines, café...).

## 7. Roadmap

Each milestone ends with automated tests and a working demo. Nothing moves forward on an untested base.

**Milestone 2: Overseer**
- Overseer chat panel (owner ↔ Overseer), conversation stored.
- Task tables + state machine (Proposed → … → Approved/Rejected/Failed), with dependencies and audit trail.
- Overseer turns an owner request into a plan via JSON schema; plan shown to owner before tasks are created (configurable).
- Overseer reasons only on events (new instruction, task done/failed/blocked, approval needed). Decision log.
- Tests: plan validation, bad model output handled, task state transitions, restart mid-plan.

**Milestone 3: Workers**
- Task provider plugs into the simulation: an assignment outranks routines, the worker walks to the right room, state becomes Working/Researching, returns to routine after.
- Workers execute via the model with role prompts built from personality + communication style.
- Results submitted to the Overseer for review; revision loop; nothing auto-accepted.
- "Waiting for model" state shown while queued in the gateway.
- Tests: interruption of a break/greeting by an urgent task, failed model call leaves task resumable.

**Milestone 4: Living simulation (deepening)**
- Energy affects break choices, interest-driven room picks, Overseer meetings in the office, configurable schedules per department, night shift option.

**Milestone 5: Communications**
- Conversation scheduler on the encounter hook: decides if a meeting becomes a conversation (shared interests, relevant work, recent discoveries), queues it at social priority.
- Short exchanges (2–6 turns) that end for a reason; interruptible; transcript stored; outcome extracted (none / memory / suggestion / proposed task).
- Communications Room feed, transcripts, speech bubbles with real lines, casual vs operational filter.

**Milestone 6: Memory and knowledge**
- Short-term / long-term memory per resident, summarisation after conversations and tasks, retrieval by relevance.
- Document ingestion (PDF, text; OCR for scans), chunking, embeddings via Ollama, search with citations.
- Source labels: approved document / external research / model suggestion / verified / owner-approved. Nothing enters the trusted library without approval.

**Milestone 7: Tools, automation and permissions**
- Permission engine in code (roles, tools, file paths, approvals). Audit log of every tool call.
- Approval Center (approve/reject with full details).
- Web search + page extraction for the Researcher (optional, offline-safe).
- Sandboxed file/code tools for the Engineer; no arbitrary shell without approval.
- Computer use investigated via MCP-compatible servers, gated by the probe and approvals.

**Milestone 8: Reliability and installation**
- Scheduled backups + one-click restore, notifications (browser, optional Telegram), installer with dependency checks, auto-start (systemd file already included), update path that never touches `data/`.
