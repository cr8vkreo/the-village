# THE VILLAGE – pixel game view (Godot 4.8)

A top-down pixel-art village. The map, the residents' sprites and the things they plant are all drawn by
the backend (`vault_server/art/`, pure Python, no art files), so the game itself holds no assets.

## Run it
`Start Vault.bat` does everything: backend first, then this game (never two copies of either).

## Controls
- Left-click a resident or a place to inspect it. Double-click a resident to edit them.
- Right-drag or WASD to pan, mouse wheel to zoom, Home = whole village, N = show/hide place names.
- Top bar: **Orders**, **Comms** (filter "Between" any two residents), **Memory**, **Quests**,
  **Residents** (editor), **PC load**, Pause, Emergency stop.

## Residents editor
Brain (model per resident, downloads with confirmation, test line), personality, and look: 12 presets,
then skin, hair, hair colour, beard, glasses, hat, hat colour, outfit, outfit colour, trousers and shoes.
The preview walks through all four directions.

## Testing without the backend
`python tools/replay_server.py 8420` replays `tools/sample_session.json` (recorded with
`tools/record_session.py`). Screenshots: `godot --path . -- --shot=out.png --shot-delay=10
[--select=ada] [--focus=garden] [--zoom=3] [--ops=Comms] [--between=ada,milo] [--edit=rosa]
[--panel=quests|load]`.
