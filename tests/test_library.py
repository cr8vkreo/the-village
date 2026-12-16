"""Village Files: the Library, the receptionist, research trips, the evening meeting, finished work, archive."""
import time
from pathlib import Path

from fake_ollama import FakeOllama
from test_api import Running
from test_work import calm_pc, fast, wait_for  # noqa: F401  (fixture)

from vault_server.work.library import Library, extract_text, safe_name


def root(v) -> Path:
    return Path(v.library.root)


def test_folders_are_made_and_the_library_is_indexed_and_searchable(fast):
    with FakeOllama() as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            r = root(v)
            for sub in ("Inbox", "Library", "My Businesses", "Finished Work", "Archive"):
                assert (r / sub).is_dir()
            assert (r / "Objectives.md").exists() and (r / "READ ME.txt").exists()
            (r / "Library" / "Ideas").mkdir()
            (r / "Library" / "Ideas" / "etsy notes.md").write_text("Printable planners sell well on Etsy for $5.")
            (r / "Library" / "_private.md").write_text("ignored")
            code, n = srv.req("POST", "/api/files/scan")
            assert code == 200 and n["added"] >= 1
            _, info = srv.req("GET", "/api/files")
            titles = [d["title"] for d in info["documents"]]
            assert "etsy notes" in titles and "_private" not in titles
            hits = v.library.search("printable planners")
            assert hits and hits[0]["title"] == "etsy notes" and hits[0]["category"] == "Ideas"
            # the owner's example objectives aren't passed off as real goals
            assert "example" not in v.library.owner_context()
            (r / "Objectives.md").write_text("# My objectives\nEarn $500 a month from digital products by summer.")
            srv.req("POST", "/api/files/scan")
            assert "$500 a month" in v.library.owner_context()


def test_receptionist_files_the_inbox_into_the_library(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            r = root(v)
            (r / "Inbox" / "my notes.txt").write_text("How to price templates: freelancers pay $9-15.")
            moved = wait_for(lambda: list((r / "Library").rglob("Pricing notes for templates.txt")), timeout=30)
            assert moved[0].parent.name == "Marketing" and not (r / "Inbox" / "my notes.txt").exists()
            doc = wait_for(lambda: v.db.one("SELECT * FROM documents WHERE title='Pricing notes for templates' "
                                            "AND status='indexed'"), timeout=10)
            assert "price digital templates" in doc["summary"]
            _, ev = srv.req("GET", "/api/events?type=files")
            assert any("Iris filed" in e["summary"] for e in ev)


def test_a_research_trip_brings_ideas_back_for_the_evening_meeting(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.db.set_kv("settings", "focus", {**v.work.focus(), "overseer_review": "daily"})
            r = root(v)
            (r / "Library" / "Marketing").mkdir(parents=True)
            (r / "Library" / "Marketing" / "pricing.md").write_text("Freelancers buy budget templates for $9-15.")
            srv.req("POST", "/api/files/scan")
            code, _ = srv.req("POST", "/api/trips/ada")
            assert code == 200
            q = wait_for(lambda: v.db.one("SELECT * FROM quests WHERE status='collected'"), timeout=30)
            assert q["title"] == "Freelancer budget template pack" and "Source" in q["why"]
            assert "First version" in q["first_steps"]
            assert v.db.one("SELECT 1 FROM owner_questions WHERE question LIKE '%digital product store%'")
            mem = v.db.one("SELECT * FROM memories WHERE character_id='ada' AND title LIKE 'Library trip%'")
            assert mem and "Marketing/pricing.md" in mem["text"]


def test_evening_meeting_june_collects_and_the_overseer_writes_one_brief(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.db.set_kv("settings", "focus", {**v.work.focus(), "overseer_review": "daily"})
            chars = v.work.chars()

            def add(title, idea, who):
                fut = __import__("asyncio").run_coroutine_threadsafe(
                    __import__("asyncio").sleep(0, v.work.store_idea(title, idea, "why", ["step"], [], who, None)),
                    v.loop)
                return fut.result(5)
            a = add("Freelancer template pack", "Budget spreadsheets for new freelancers, sold for $12 each online.",
                    [chars["ada"], chars["milo"]])
            b = add("Generic social media tips", "Post tips about social media to make money somehow, maybe ads.",
                    [chars["rosa"], chars["theo"]])
            assert a["status"] == b["status"] == "collected"
            n_before = fake.calls
            code, _ = srv.req("POST", "/api/meeting")
            assert code == 200
            wait_for(lambda: v.db.one("SELECT 1 FROM daily_briefs"), timeout=60)
            qa, qb = v.work.get_quest(a["id"]), v.work.get_quest(b["id"])
            assert qa["status"] == "pending" and qa["overseer_score"] == 4 and "daily brief" in qa["reviewed_by"]
            assert qb["status"] == "turned_down" and qb["archived_file"].startswith("Archive/Turned down")
            assert (root(v) / qb["archived_file"]).exists()
            brief = v.db.one("SELECT * FROM daily_briefs")
            assert brief["file"].startswith("Finished Work/Daily Briefs/") and (root(v) / brief["file"]).exists()
            assert "Freelancer template pack" in brief["body"] and "Tomorrow" in brief["body"]
            # every report was a two-person exchange, and the Overseer was asked exactly once
            meetings = v.db.all("SELECT participants FROM conversations WHERE kind='meeting'")
            assert meetings and all(len(__import__("json").loads(m["participants"])) == 2 for m in meetings)
            brief_calls = [p for p in fake.prompts[n_before:] if "End of day" in p]
            assert len(brief_calls) == 1
            assert v.db.get_kv("settings", "overseer_direction", "").startswith("Look for more template ideas")
            # declining a quest files it in the Archive too
            code, d = srv.req("POST", f"/api/quests/{a['id']}/decline", {"note": "not now"})
            assert code == 200 and d["archived_file"].startswith("Archive/Declined quests/")


def test_reading_common_file_types(tmp_path):
    import zipfile
    (tmp_path / "a.html").write_text("<html><style>x{}</style><p>Hello &amp; welcome</p></html>")
    assert "Hello & welcome" in extract_text(tmp_path / "a.html")[0]
    with zipfile.ZipFile(tmp_path / "b.docx", "w") as z:
        z.writestr("word/document.xml", "<w:document><w:p><w:t>Plan A</w:t></w:p><w:p><w:t>Plan B</w:t></w:p></w:document>")
    assert extract_text(tmp_path / "b.docx")[0].split() == ["Plan", "A", "Plan", "B"]
    (tmp_path / "c.xyz").write_text("?")
    assert extract_text(tmp_path / "c.xyz")[1]
    assert safe_name('My: "best" idea?/') == "My best idea"


def test_the_village_never_writes_outside_finished_work_and_archive(tmp_path):
    import pytest
    from vault_server.db import Database
    db = Database(str(tmp_path / "v.db"))
    db.migrate()
    lib = Library(db, tmp_path / "files")
    lib.ensure()
    with pytest.raises(ValueError):
        lib.write("Library", "x", "y")
    p = lib.write("Finished Work", "Report", "body")
    p2 = lib.write("Finished Work", "Report", "body")
    assert p != p2 and (tmp_path / "files" / p2).exists()          # never overwrites
    with pytest.raises(ValueError):
        lib.file_from_inbox(tmp_path / "files" / "Objectives.md", "x")  # only Inbox files get moved
