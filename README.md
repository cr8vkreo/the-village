# AI Agent Realms (formerly THE VAULT)

A local-first AI agent operating system, shown as a living pixel-art village. The Overseer plans and
delegates, the Supervisor runs the floor, and the residents brainstorm, work, and live their lives
(gardening, chopping trees, fishing, festivals) on your own computer with local AI models (Ollama).
See `ARCHITECTURE.md` for how it's built.

## Quick start (Mac)

You need **Python 3.11+** (python.org → macOS installer) and **Godot 4.8** (godotengine.org → Download →
macOS; drag Godot into Applications, then right-click it → Open once). `Start Vault.command` opens the
download page for anything that's missing.

1. Double-click the downloaded zip to unzip it, and open the `vault` folder.
2. **Right-click `Start Vault.command` → Open → Open.** (macOS blocks a double-click the first time
   because the file came from the internet. After this once, double-click works.)
3. The first run installs a few small packages (about a minute). Then a second Terminal window,
   "THE VAULT - backend", opens, and the game opens. **Close the backend window to stop the village.**

**Where the AI runs on a Mac:**
- **macOS 14 Sonoma or newer:** install **Ollama** (ollama.com) on the Mac. Apple Silicon (M1–M4) is fast.
- **Older macOS** (a 2013 MacBook Pro stops at Big Sur or Catalina): Ollama doesn't install there, so the
  village uses Ollama on **another computer on your network**, like your Windows PC. The start script asks
  for that computer's address the first time. On the PC: Ollama → Settings → turn on **Expose Ollama to the
  network**, allow it in Windows Firewall on private networks, and find its address with `ipconfig`
  (IPv4 Address). Change it any time in the game: **Accounts → AI computer**.

## Quick start (Ubuntu, including Ubuntu on a Mac)

Ubuntu **24.04 LTS or newer** is best (it has Python 3.12). On a 2013 MacBook, tick "Install third-party
software" when installing Ubuntu so the Wi-Fi works.

1. Double-click the downloaded `.tar.gz` and extract it, for example into your home folder.
2. First time only: **right-click `Start Vault.sh` → Run as a Program** (Ubuntu's Files app never runs
   scripts on a double-click; it opens them in the text editor). A terminal window opens and does the
   rest. If "Run as a Program" is missing: right-click → Properties → turn on "Executable as Program".
   It sets up Python (asks for your password if a package is missing), offers to download Godot
   (about 70 MB), asks where the AI should run, and adds **The Village** to your apps.
3. After that, start it from your apps: press the Super key and type **Village**.

**Where the AI runs on Ubuntu:** choose (1) Ollama on this computer, installed with Ollama's official
installer, or (2) Ollama on another computer on your network (see the Mac notes above). A computer
without a graphics card (like a 2013 MacBook) runs the AI on its processor: it works offline, but slowly.
The Command Center recommends the **tiny** package there: the smallest models (Qwen 3.5 0.8B for the
residents, 2B for the Overseer, about 2 GB in all, downloaded only after you say yes), 3 AI villagers and
one AI request at a time, so the laptop stays cool and the villagers still get through tasks.

**Keeping an old laptop cool:** on a MacBook, `Start Vault.sh` offers to install `mbpfan` (Linux doesn't
speed up Mac fans properly without it). The game runs at 30 frames a second and drops to a few frames when
its window is in the background, and the villagers pause their optional chatter when the processor gets
hot (over 80 °C).

### Plain Linux (server, no desktop)

You need Python 3.11+.

```bash
cd vault
./scripts/run.sh            # add --open to launch the browser too
```

The first run creates a private Python environment (`.venv`) and installs 4 small packages. Then open
**http://localhost:8420**. Stop it with `Ctrl+C` in the terminal; it saves and shuts down cleanly.

## Quick start (Windows PC)

1. Right-click the zip → **Extract All...** (don't run anything from inside the zip).
2. Open the extracted `vault` folder and double-click **Start Vault.bat**.
   - If Windows shows "Windows protected your PC", click **More info → Run anyway** (it does this for any downloaded script).
   - If Python isn't installed, the window says so and offers to install it for you (press Y), or opens the download page.
   - The first run downloads 4 small packages (needs internet once, about a minute).
   - If Windows Firewall asks about Python, **Allow on private networks** lets other devices on your home network open the Vault. Cancelling is fine if you only use it on this PC.
3. Your browser opens http://localhost:8420. Keep the black window open; closing it stops the Vault.

(`Start Vault.command` and `Start Vault.sh` are for Mac and Ubuntu. On Windows, ignore them.)

## The game (Godot, pixel art)

`Start Vault.bat` starts the backend and then the game. The game is a top-down pixel-art **village**
(like AI Town / Stardew Valley): houses, a café, a vegetable garden, an orchard, a pond and a town
square. All art is drawn by code inside the backend (`vault_server/art/`), so it is original and yours,
and there are no art packs to download. See `game/README.md`.

### What the residents do
- **With a task:** they plan, brainstorm in pairs, work, report to the Supervisor and get reviewed.
- **Without a task:** everyday village life that changes the village for good (planting fruit trees
  that grow, planting and harvesting vegetables, cooking, fishing, planting flowers, reading) and
  **brainstorming**, always two people at a time, about whatever you set in **Focus** (default: ways to
  earn money for you).
- **Focus** (top bar): choose what they think about with no order (earn money, digital products, help my
  business, content, or write your own), tell them **what you're looking for**, and list problems they must
  **not get stuck on** (payments, accounts, "we need an app/wrapper first"...). Every idea must be something
  they can make themselves as finished files: the thing they write is the product.
- **Expert talks** (Focus → "Online money ideas (talk only)", Talks: "Long expert conversations"): one
  resident picks an online money angle and asks the other what they're expert at; they ask follow-up
  questions and collect ideas for you, without carrying anything out. Set **At once** to let several pairs
  talk at the same time (still 2 people per talk; their AI requests take turns, 2 at a time, so each talk
  gets slower) and **Lines** for how long they talk. Orders always come first: new talks wait while an
  order needs the AI. Add residents (Residents) if you want more pairs: each talk needs two free people.
- **Village Files** (top bar → Files, or the `Village Files` folder next to Start Vault.bat):
  - **Inbox**: drop any file here. **Iris**, the receptionist, reads it, writes a short summary and shelves
    it in the **Library** in a topic folder. Text, Markdown, CSV, JSON, HTML and Word (.docx) files work;
    PDFs need the small `pypdf` package.
  - **Library**: everything the village knows. Add your own files and folders here too.
  - **My Businesses**: one note per business (copy `_TEMPLATE business.md`). **Objectives.md**: your goals.
    Residents read both in every brainstorm.
  - **Finished Work**: every finished order and every daily brief, as files you can open.
  - **Archive**: quests you declined and ideas the Overseer turned down. Not part of the Library.
  - The village never deletes or edits your files: it only shelves Inbox files and writes into Finished
    Work and Archive.
- **Library trips**: a resident with free time goes to the Library alone, searches your files, and comes
  back with ideas (naming the file they came from). Ideas they can make themselves are marked as such.
- **Evening meeting** (18:00 village time by default): everyone gathers in the Town Square, each resident
  tells June their best idea of the day (always two people talking), June hands it all to the Overseer, and
  the Overseer writes one **daily brief**: which ideas go to your quest board, which are turned down and why,
  and what to focus on tomorrow. His big model works once a day instead of after every idea. Files →
  "Hold the evening meeting now" runs it straight away.
- **Starting their own ideas**: with Focus → "Let the village start a first version of 4-5 star ideas"
  on, ideas the Overseer rates 4 or 5 become orders straight away; the result lands in Finished Work.
- **Questions for you:** set **They call you** in Focus (e.g. "The GOD"). Residents send you questions about
  what you want; they appear at the top of the **Quest board**. Your answers are remembered and go into
  every talk from then on. At most 6 open questions at a time, and no repeats.
- **Quests:** when two residents both agree on an idea, the **Overseer reviews it** (stars + notes). Only
  ideas it recommends reach the **Quest board**, with "the village will do" and "you'd do" lists. Approve
  (it becomes a real job) or decline (optionally say why). Ideas the Overseer turns down teach the team.
  Turn on **auto-start** in Focus and the Overseer starts a first version of 4-5 star ideas by itself.
- **Conversations are always two people.** Nobody is ever in two conversations at once.
- **Memory:** finished jobs, lessons from reviews, talks and your decisions are remembered across
  restarts and reused: a similar order starts from earlier work. See and prune it in the Memory tab.
- **PC load:** the top bar shows how hard your PC is working. A warning appears when you're pushing it
  (AI queue too long, model spilling onto the processor, memory full, too many residents), and idle
  brainstorming pauses by itself until the PC catches up.

## Chain of command and "brains"

- **Overseer**: sets goals and signs off the final report for you.
- **Supervisor** (June Okafor): turns each order into tasks, hands them out and checks the work.
- **Specialists**: researcher, archivist, engineer, inspector do the work, brainstorming together.

Every resident has a **brain**: the AI model that thinks for them. Open **Residents** in the game, pick
someone, and choose a model. Models already on your PC are marked ✓; recommended ones you can download are
marked ⬇ with their size and whether they fit your graphics card. Nothing downloads without you confirming.
**Test: hear them talk** asks the resident for one line with that model before you save.

**Claude (Anthropic)** works once you paste an API key (console.anthropic.com, billed per use; a Claude.ai
subscription can't be used) in **Accounts** (top bar). The key stays in `config/secrets.json` on your computer.
ChatGPT (OpenAI) is listed but not built yet. Without a key, **Qwen 3.5 9B** (6.6 GB) is the recommended
local Overseer for an 8 GB card.

On an 8 GB graphics card, giving everyone the same model is fastest: switching models means reloading
from disk.

## Connecting to Ollama

Open **Setup & Models** in the interface. It lists what's missing and how to fix it.

**Standalone** (Ollama on the same machine). Default address `http://localhost:11434`.
Your MacBook runs Ollama in Docker; make sure it was started with `-p 11434:11434`.

**Remote inference** (Vault on the MacBook, Ollama on the Windows PC). Recommended.
1. On the Windows PC, make Ollama listen on the network: Windows Settings → search "environment variables" → add a user variable `OLLAMA_HOST` = `0.0.0.0`. Quit Ollama from the tray and start it again.
2. Allow port 11434 through Windows Firewall when asked (or add an inbound rule for TCP 11434, private networks only).
3. Find the PC's address (`ipconfig` → IPv4 Address, e.g. 192.168.1.50).
4. In the Vault: Setup & Models → Ollama address `http://192.168.1.50:11434` → Save.

**Install a model** (the Vault never downloads big models by itself). On the PC:
```
ollama pull gemma4:e4b
```
Then press **Test a model**. You already have `qwen2.5-coder:7b`, which you can test right away.

## Using it

- Click a resident or room in the Vault to inspect it.
- **Residents** tab: search/filter, create (`+ New resident`), edit, remove.
- **Events**: everything that happened, filterable by type, resident, room, importance.
- **Server Room**: Ollama status, models, model queue (max 2 at once), CPU/RAM/GPU, database, backup button.
- **Pause / Emergency stop** in the top bar. Emergency stop freezes the simulation and cancels waiting model requests.

## Configuration

Copy `config/vault.example.toml` to `config/vault.toml` (the run scripts do this). Every option is explained in the file. The vault clock speed is there too (default: one vault day = 24 real minutes).

## Your data

Everything is in `data/vault.db`. Backups go to `data/backups/` (button in the Server Room, and automatically before any database upgrade). To restore, stop the Vault and copy a backup over `data/vault.db`. Updates never touch the `data/` folder.

## Start automatically on boot (Ubuntu)

See the instructions at the top of `scripts/vault.service`.

## Docker (optional)

`docker-compose.yml` and `Dockerfile` are included. **Not yet tested** (my build environment had no internet for Docker images); the plain Python route above is tested.

## For developers

```bash
pip install -r requirements-dev.txt
python -m pytest            # 39 tests: persistence, movement, schedules, occupancy, recovery,
                            # 2-job cap, Ollama offline/failing, API, live stream, controls
python tests/fake_ollama.py # a stand-in Ollama on port 11435 for demos without a GPU
./scripts/build_web.sh      # rebuild web/dist/app.js after editing web/src/*.ts
```

Layout:
```
vault_server/      backend
  sim/             clock, routines, simulation engine
  world/           rooms + movement rules (layout.json is editable data)
  characters/      profiles; data/roles.json and data/seed_characters.json are data, not code
  inference/       Ollama client, gateway (2-job cap), model probe
  system/          Server Room monitor
  api/             HTTP API + live stream
  migrations/      numbered database changes
web/src/           interface source (TypeScript); web/dist/app.js is the built file
tests/             automated tests + fake Ollama
```

## Playing God (the idle game)

The bar under the top bar shows the village's **Favor, Wood, Food, Mood and population**. Open
**Decisions** (or **Announce**) for Gods Desk:

- **Announce**: speak to the whole village. Everyone follows it in their talks, research trips and the
  evening meeting for the next few village days.
- **Decisions**: every few village hours the villagers bring you a choice: send an expedition into the
  fog, where to put a new building, bless a family, a storm, a festival, a trader, a quarrel, a small
  miracle. Choices cost Favor, Wood or Food. Unanswered cards get the cautious choice after half a day.
- **The world**: the map now reaches into the Whispering Woods, Golden Fields and Riverlands, hidden
  under fog until explorers go out.
- **Buildings**: every idea you approve gets its own building. You pick the spot; villagers gather wood
  and build it in their free time, and it appears on the map when done.
- **Children** play around the village without any AI (no load on the PC) and grow up after three
  village days into a new villager who takes after a parent. The village holds 12 at most.
- A **festival** pauses idle AI talk for two village hours, so the PC gets a rest too.

All of this is plain code: it costs the PC almost nothing.

## Day and night, the economy, tools and the Command Center

- **Night (22:00–06:30):** most villagers go home, go inside and sleep, and use no AI, so the PC rests.
  The night shift stays up: the Overseer, with the strongest model and the PC to itself, reviews the day
  (Finished Work/Night Reports) and writes a plan for one approved idea. The night owl with "eyes" (a model
  that can see pictures) reads the images in your Village Files, and draws pictures with ComfyUI if it's
  running on this PC.
- **Look inside:** click any building to see who's inside and what they're doing. A gold badge on a roof
  shows how many people are in there.
- **Economy:** every villager has coins (◎). They earn them for ideas (more for good ratings, your approval
  and finished work) and pay rent and food every night. 10% goes to the treasury, which pays for buildings,
  festivals and newcomers. Bless = +25 bonus, Rebuke = 25 fine. Village life (expeditions, building,
  weddings, festivals) runs by itself. Only real requests come to you.
- **Many villagers, few AI brains:** the village can grow to 30. Only the most useful villagers keep an AI
  brain (the AI roster, sized for your PC); the rest live as NPCs. The ranking is redone every night, and you
  can pin anyone.
- **Model router:** optional chatter drops to the smallest model when the PC is struggling; villagers with
  plenty of coins can buy a bigger model for important research.
- **Tools** (Command Center → Tools): read-only web research (the Vault downloads pages as plain text: no
  scripts, no downloads, never your home network; optional allowed-sites list), a Workshop folder per
  villager, night pictures. Every use is logged. Email comes later.
- **Command Center:** mission, AI brains, coins, what everyone is doing, requests, tools, the night report,
  this PC's model package (it checks your hardware and recommends one), and the Claude desk (write a digest
  for Claude; drop Claude's guides into Village Files/Claude Desk/From Claude and every villager learns them).
