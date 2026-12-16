"""The owner's files, on disk, in one folder next to the village ("Village Files"):

    Inbox/           drop anything here: the receptionist reads it, sorts it into the Library, and indexes it
    Library/         everything the village knows, sorted into topic folders (yours to add to as well)
    My Businesses/   one note per business: what it is, who it serves, what it sells, what's working
    Objectives.md    what you want the village to work towards
    Finished Work/   everything the village completes (order results, daily briefs)
    Archive/         quests you declined and other retired things (not part of the Library)

The village only ever adds files, moves files out of the Inbox into the Library, and writes into Finished
Work and Archive. It never deletes or edits your files. Nothing here is sent anywhere.
"""
from __future__ import annotations

import hashlib
import html
import logging
import re
import sqlite3
import time
import uuid
import zipfile
from pathlib import Path

from ..db import utcnow

log = logging.getLogger("vault.library")

INBOX, LIBRARY, BUSINESSES, FINISHED, ARCHIVE = "Inbox", "Library", "My Businesses", "Finished Work", "Archive"
OBJECTIVES = "Objectives.md"
INDEXED = (LIBRARY, BUSINESSES, FINISHED)          # what the residents can search (not Inbox, not Archive)
READABLE = {".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm", ".docx", ".pdf", ".log", ".tsv"}
MAX_FILE_MB = 25
MAX_BODY = 120_000

README = """THE VILLAGE - your files
========================

Inbox          Drop files here (notes, documents, PDFs, spreadsheets saved as CSV...).
               The village receptionist reads each one, writes a short summary, and moves it into the
               Library, into a topic folder. You'll see a note in the village feed.
Library        Everything the village knows. Residents go here on research trips to look for ideas.
               You can add files and folders here yourself too.
My Businesses  One note per business you run. Copy "_TEMPLATE business.md" to start one.
Objectives.md  What you want the village to work towards. Residents read it every day.
Finished Work  Everything the village completes: results of orders and the Overseer's daily briefs.
Archive        Quests you declined and other retired ideas. Not part of the Library.

The village never deletes or edits your files. It only adds files, files the Inbox into the Library,
and writes into Finished Work and Archive. Files whose name starts with _ are ignored.
"""

OBJECTIVES_TEMPLATE = """# My objectives

Write what you want the village to work towards. The residents read this every day.

## This month
- (example) Find 3 online income ideas I could start with under $100 and a few hours a week.

## Things I'm good at / have
- (example) I repair PCs and laptops; I have a Facebook page with local followers.

## Things I don't want
- (example) No cold calling. Nothing that needs me on camera.
"""

BUSINESS_TEMPLATE = """# Business name

## What it is
One or two sentences.

## Who it serves
Your customers, and where they find you.

## What it sells and for how much

## What's working / what isn't

## Accounts and channels you already have
(website, social pages, marketplace shops, email list...)
"""


def safe_name(text: str, limit: int = 80) -> str:
    """A file or folder name Windows, macOS and Linux all accept."""
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(text or ""))
    t = re.sub(r"\s+", " ", t).strip(" .")
    return (t[:limit].strip(" .") or "Untitled")


def extract_text(path: Path) -> tuple[str, str | None]:
    """(text, problem). Reads common document types with no extra software, and PDFs if pypdf is installed."""
    ext = path.suffix.lower()
    try:
        if ext in (".txt", ".md", ".markdown", ".csv", ".json", ".log", ".tsv"):
            return path.read_text(encoding="utf-8", errors="replace"), None
        if ext in (".html", ".htm"):
            raw = path.read_text(encoding="utf-8", errors="replace")
            raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
            return html.unescape(re.sub(r"<[^>]+>", " ", raw)), None
        if ext == ".docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", errors="replace")
            xml = re.sub(r"</w:p>", "\n", xml)
            return html.unescape(re.sub(r"<[^>]+>", "", xml)), None
        if ext == ".pdf":
            try:
                import pypdf  # optional
            except ImportError:
                return "", "PDF reading isn't installed yet (it needs the small 'pypdf' package)."
            reader = pypdf.PdfReader(str(path))
            return "\n".join((p.extract_text() or "") for p in reader.pages[:200]), None
    except Exception as e:  # noqa: BLE001
        return "", f"Couldn't read it: {e}"
    return "", "This kind of file can't be read yet."


class Library:
    def __init__(self, db, root: Path):
        self.db = db
        self.root = Path(root)
        self.fts = False
        self.last_scan = 0.0
        try:
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(doc_id UNINDEXED, title, summary, "
                       "tags, body)")
            self.fts = True
        except sqlite3.OperationalError as e:
            log.info("Full-text search not available (%s); using simple word matching for the Library", e)

    # ------------------------------------------------------------------ folders
    def ensure(self) -> None:
        for sub in (INBOX, LIBRARY, BUSINESSES, FINISHED, ARCHIVE):
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        for rel, text in (("READ ME.txt", README), (OBJECTIVES, OBJECTIVES_TEMPLATE),
                          (f"{BUSINESSES}/_TEMPLATE business.md", BUSINESS_TEMPLATE)):
            p = self.root / rel
            if not p.exists():
                p.write_text(text, encoding="utf-8")

    def path(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if self.root.resolve() not in p.parents and p != self.root.resolve():
            raise ValueError("Outside the Village Files folder")
        return p

    def rel(self, p: Path) -> str:
        return p.resolve().relative_to(self.root.resolve()).as_posix()

    @staticmethod
    def _skip(p: Path) -> bool:
        return p.name.startswith((".", "_", "~$")) or any(part.startswith(".") for part in p.parts)

    def _unique(self, folder: Path, name: str) -> Path:
        dest = folder / name
        stem, ext = dest.stem, dest.suffix
        n = 2
        while dest.exists():
            dest = folder / f"{stem} ({n}){ext}"
            n += 1
        return dest

    # ------------------------------------------------------------------ indexing
    def inbox_files(self) -> list[Path]:
        box = self.root / INBOX
        if not box.exists():
            return []
        return sorted((p for p in box.rglob("*") if p.is_file() and not self._skip(p.relative_to(box))),
                      key=lambda p: p.stat().st_mtime)

    def scan(self) -> dict:
        """Index new or changed files in the Library, My Businesses, Objectives and Finished Work.
        Runs in a worker thread every half minute; cheap when nothing changed."""
        self.ensure()
        seen, added, changed = set(), 0, 0
        targets = [self.root / OBJECTIVES] + [p for sub in INDEXED for p in (self.root / sub).rglob("*")]
        for p in targets:
            if not p.is_file():
                continue
            rel = self.rel(p)
            if self._skip(Path(rel)) or (p.suffix.lower() not in READABLE):
                continue
            seen.add(rel)
            st = p.stat()
            row = self.db.one("SELECT id, mtime, size FROM documents WHERE path=?", (rel,))
            if row and abs(row["mtime"] - st.st_mtime) < 1 and row["size"] == st.st_size:
                continue
            self._index(p, rel, st, row)
            added += 0 if row else 1
            changed += 1 if row else 0
        gone = [r for r in self.db.all("SELECT id, path FROM documents") if r["path"] not in seen]
        for r in gone:            # the owner moved or removed it: forget the index entry (never the file)
            self.db.execute("DELETE FROM documents WHERE id=?", (r["id"],))
            if self.fts:
                self.db.execute("DELETE FROM documents_fts WHERE doc_id=?", (r["id"],))
        self.last_scan = time.time()
        return {"added": added, "changed": changed, "removed": len(gone)}

    def _index(self, p: Path, rel: str, st, row=None) -> str:
        folder = rel.split("/", 1)[0] if "/" in rel else "Objectives"
        if st.st_size > MAX_FILE_MB * 1024 * 1024:
            text, problem = "", f"Bigger than {MAX_FILE_MB} MB: skipped."
        else:
            text, problem = extract_text(p)
        text = re.sub(r"[ \t]+", " ", text or "").strip()[:MAX_BODY]
        category = rel.split("/")[1] if folder == LIBRARY and rel.count("/") >= 2 else (
            p.stem if folder == BUSINESSES else None)
        did = row["id"] if row else "d" + uuid.uuid4().hex[:10]
        now = utcnow()
        status = "unreadable" if problem else "new"
        if row:
            self.db.execute("UPDATE documents SET title=?, kind=?, size=?, mtime=?, category=COALESCE(category, ?), "
                            "body=?, status=?, note=?, summary=NULL, updated_at=? WHERE id=?",
                            (p.stem, p.suffix.lower().lstrip("."), st.st_size, st.st_mtime, category, text, status,
                             problem, now, did))
        else:
            self.db.execute("INSERT INTO documents(id, path, folder, title, kind, size, mtime, category, body, status, "
                            "note, added_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (did, rel, folder, p.stem, p.suffix.lower().lstrip("."), st.st_size, st.st_mtime,
                             category, text, status, problem, now, now))
        self._fts(did)
        return did

    def _fts(self, did: str) -> None:
        if not self.fts:
            return
        r = self.db.one("SELECT title, summary, tags, body FROM documents WHERE id=?", (did,))
        self.db.execute("DELETE FROM documents_fts WHERE doc_id=?", (did,))
        if r:
            self.db.execute("INSERT INTO documents_fts(doc_id, title, summary, tags, body) VALUES (?,?,?,?,?)",
                            (did, r["title"], r["summary"] or "", r["tags"] or "", (r["body"] or "")[:60_000]))

    def needs_summary(self, limit: int = 3) -> list[dict]:
        return [dict(r) for r in self.db.all(
            "SELECT id, path, folder, title, category, substr(body, 1, 4000) AS body FROM documents "
            "WHERE status='new' AND length(COALESCE(body,'')) > 0 ORDER BY added_at LIMIT ?", (limit,))]

    def set_summary(self, did: str, summary: str, tags: list[str], category: str | None = None) -> None:
        import json
        self.db.execute("UPDATE documents SET summary=?, tags=?, category=COALESCE(?, category), status='indexed', "
                        "updated_at=? WHERE id=?",
                        (summary[:1200], json.dumps([str(t)[:40] for t in tags][:8]), category, utcnow(), did))
        self._fts(did)

    # ------------------------------------------------------------------ the receptionist's filing
    def categories(self) -> list[str]:
        lib = self.root / LIBRARY
        return sorted(p.name for p in lib.iterdir() if p.is_dir() and not self._skip(Path(p.name))) if lib.exists() else []

    def file_from_inbox(self, src: Path, category: str, title: str | None = None) -> str:
        """Move one Inbox file into Library/<category>/ (never overwriting) and index it. Returns its new path."""
        src = Path(src)
        if (self.root / INBOX).resolve() not in src.resolve().parents:
            raise ValueError("Only files in the Inbox are filed")
        folder = self.root / LIBRARY / safe_name(category or "General", 60)
        folder.mkdir(parents=True, exist_ok=True)
        name = safe_name(title, 90) + src.suffix.lower() if title else src.name
        dest = self._unique(folder, name)
        src.replace(dest)
        st = dest.stat()
        self._index(dest, self.rel(dest), st)
        return self.rel(dest)

    def retire(self, did: str) -> str:
        """Move a Library file the owner agreed is irrelevant into Archive/Removed from Library/ (never deleted;
        the owner can move it back any time). Returns the new path."""
        r = self.db.one("SELECT path, folder FROM documents WHERE id=?", (did,))
        if not r or r["folder"] != LIBRARY:
            raise ValueError("Only Library files can be moved out")
        src = self.path(r["path"])
        folder = self.root / ARCHIVE / "Removed from Library"
        folder.mkdir(parents=True, exist_ok=True)
        dest = self._unique(folder, src.name)
        src.replace(dest)
        self.db.execute("DELETE FROM documents WHERE id=?", (did,))
        if self.fts:
            self.db.execute("DELETE FROM documents_fts WHERE doc_id=?", (did,))
        return self.rel(dest)

    # ------------------------------------------------------------------ reading
    def search(self, query: str, limit: int = 5, folders: tuple[str, ...] = INDEXED + ("Objectives",)) -> list[dict]:
        words = [w for w in re.findall(r"[A-Za-z0-9]{3,}", query.lower())][:12]
        if not words:
            return []
        rows = []
        if self.fts:
            q = " OR ".join(f'"{w}"' for w in words)
            try:
                rows = self.db.all(
                    "SELECT d.id, d.path, d.folder, d.title, d.category, d.summary, "
                    "snippet(documents_fts, 4, '', '', ' … ', 40) AS snippet FROM documents_fts f "
                    "JOIN documents d ON d.id = f.doc_id WHERE documents_fts MATCH ? ORDER BY rank LIMIT ?",
                    (q, limit * 3))
            except sqlite3.OperationalError:
                rows = []
        if not rows:
            like = " OR ".join("(lower(title) LIKE ? OR lower(COALESCE(summary,'')) LIKE ? OR lower(body) LIKE ?)"
                               for _ in words)
            args = [a for w in words for a in (f"%{w}%",) * 3]
            rows = self.db.all(f"SELECT id, path, folder, title, category, summary, substr(body, 1, 300) AS snippet "
                               f"FROM documents WHERE {like} LIMIT ?", (*args, limit * 3))
        out = [dict(r) for r in rows if r["folder"] in folders]
        return out[:limit]

    def read(self, did: str, chars: int = 3000) -> dict | None:
        r = self.db.one("SELECT id, path, folder, title, category, summary, substr(body, 1, ?) AS body FROM documents "
                        "WHERE id=?", (chars, did))
        return dict(r) if r else None

    def list(self, folder: str | None = None, limit: int = 200) -> list[dict]:
        sql = ("SELECT id, path, folder, title, kind, size, category, summary, status, note, updated_at FROM documents"
               + (" WHERE folder=?" if folder else "") + " ORDER BY folder, category, title LIMIT ?")
        return [dict(r) for r in self.db.all(sql, ((folder, limit) if folder else (limit,)))]

    def owner_context(self, chars: int = 1800) -> str:
        """What the owner has written about himself: objectives and businesses. Goes into idea prompts."""
        parts = []
        obj = self.db.one("SELECT body FROM documents WHERE path=?", (OBJECTIVES,))
        if obj and obj["body"] and "(example)" not in obj["body"]:
            parts.append("Objectives: " + re.sub(r"\s+", " ", obj["body"])[:900])
        for b in self.db.all("SELECT title, summary, substr(body, 1, 600) AS body FROM documents WHERE folder=? "
                             "ORDER BY title LIMIT 6", (BUSINESSES,)):
            parts.append(f"Business '{b['title']}': " + re.sub(r"\s+", " ", b["summary"] or b["body"] or "")[:350])
        text = "\n".join(parts)
        return text[:chars]

    def stats(self) -> dict:
        c = {r["folder"]: r["n"] for r in self.db.all("SELECT folder, COUNT(*) n FROM documents GROUP BY folder")}
        return {"root": str(self.root), "inbox": len(self.inbox_files()), "folders": c,
                "waiting_summary": self.db.one("SELECT COUNT(*) n FROM documents WHERE status='new'")["n"],
                "unreadable": self.db.one("SELECT COUNT(*) n FROM documents WHERE status='unreadable'")["n"],
                "categories": self.categories()}

    # ------------------------------------------------------------------ writing results
    def write(self, folder: str, title: str, body: str, sub: str | None = None, ext: str = ".md") -> str:
        if folder not in (FINISHED, ARCHIVE):
            raise ValueError("The village only writes into Finished Work and Archive")
        base = self.root / folder / (safe_name(sub, 60) if sub else "")
        base.mkdir(parents=True, exist_ok=True)
        dest = self._unique(base, safe_name(title, 90) + ext)
        dest.write_text(body, encoding="utf-8")
        return self.rel(dest)

    @staticmethod
    def fingerprint(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]
