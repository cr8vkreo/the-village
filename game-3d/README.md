# THE VAULT – 3D game view (Godot 4.8)

A low-poly 3D cutaway of the Vault. It shows the real Vault: rooms come from the backend's layout,
residents and their movements come from its live stream. It does not run its own simulation.

## Run it (Windows)
1. Start the Vault backend first (`Start Vault.bat`).
2. Open Godot 4.8 → **Import** → choose `game/project.godot` → **Import & Edit**.
   The first import of the art takes a minute.
3. Press **F5** (or the ▶ Play button, top right).

Controls: left-click a resident or room to inspect · right-drag or WASD to pan · mouse wheel to zoom ·
double-click a room to zoom in · Home = overview. Top bar: Pause/Resume, Emergency stop, Dashboard (opens the browser dashboard).

The game connects to `http://127.0.0.1:8420`. To use another address, start it with
`-- --vault=http://192.168.1.50:8420` (or put `[vault] url="..."` in Godot's user://settings.cfg).

## Light on resources
Godot's "Compatibility" renderer (OpenGL 3.3), no real-time shadows, one light per room, 60 fps cap.

## Art (all CC0, free for commercial use)
Kenney Mini Characters, Space Station Kit and Furniture Kit (kenney.nl). `assets/` is filled by
`python tools/import_assets.py <folder-with-the-zips>`.

## Testing without the backend
`python tools/replay_server.py 8420` replays a recorded real session (tools/sample_session.json) so the
game can be checked on any machine. Screenshots for automated checks:
`godot --path . -- --shot=out.png --shot-delay=10 [--select=ada] [--focus=cafeteria]`
