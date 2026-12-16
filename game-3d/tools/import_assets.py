"""Copy the Kenney CC0 models the game uses out of the downloaded zips.

Usage:  python tools/import_assets.py <folder-with-zips>
        (default: ../../../assets-incoming, i.e. C:\\Vault\\assets-incoming)
Safe to re-run: it only (re)writes files under game/assets/.
"""
import sys
import zipfile
from pathlib import Path

GAME = Path(__file__).resolve().parent.parent
PACKS = {
    "kenney_mini-characters.zip": ("characters", "Models/GLB format/"),
    "kenney_space-station-kit.zip": ("space", "Models/GLB format/"),
    "kenney_furniture-kit.zip": ("furniture", "Models/GLTF format/"),
}


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else GAME.parent.parent.parent / "assets-incoming"
    for zname, (dest, prefix) in PACKS.items():
        zpath = src / zname
        if not zpath.exists():
            print(f"MISSING {zpath}")
            continue
        out = GAME / "assets" / dest
        out.mkdir(parents=True, exist_ok=True)
        n = 0
        with zipfile.ZipFile(zpath) as z:
            for name in z.namelist():
                if name.endswith("/"):
                    continue
                if name.startswith(prefix) and name.lower().endswith((".glb", ".png")):
                    target = out / name[len(prefix):]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(name))
                    n += 1
                elif name == "License.txt":
                    (out / "License.txt").write_bytes(z.read(name))
        print(f"{zname}: {n} files -> assets/{dest}")


if __name__ == "__main__":
    main()
