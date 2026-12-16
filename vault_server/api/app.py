"""HTTP API + live stream for the Vault interface.

Why Server-Sent Events (SSE) instead of WebSockets: the browser only needs a
one-way live feed (positions, events); commands go through normal HTTP
requests. SSE needs no extra library, reconnects automatically in every
browser, and works through most proxies.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..characters.repo import CharacterError
from ..config import PROJECT_ROOT
from ..vault import Vault

WEB_DIR = PROJECT_ROOT / "web"


def err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def create_app(vault: Vault | None = None, *, start_background: bool = True) -> Starlette:
    vault_holder: dict = {"vault": vault}

    @contextlib.asynccontextmanager
    async def lifespan(app):
        v = vault_holder["vault"] or Vault()
        vault_holder["vault"] = v
        app.state.vault = v
        if start_background:
            await v.start()
        try:
            yield
        finally:
            cur = getattr(app.state, "vault", v)     # the owner may have switched villages meanwhile
            if cur.started:
                await cur.stop()

    def V(request: Request) -> Vault:
        return request.app.state.vault

    async def body(request: Request) -> dict:
        try:
            data = await request.json()
        except Exception:
            raise CharacterError("Request body must be JSON")
        if not isinstance(data, dict):
            raise CharacterError("Request body must be a JSON object")
        return data

    # ---------- pages ----------
    async def index(request):
        if not request.app.state.vault.config["server"].get("web_dashboard"):
            return PlainTextResponse("THE VAULT backend is running. Open the Vault game to see it.\n"
                                     "(The browser dashboard is turned off: [server] web_dashboard = false.)")
        return FileResponse(WEB_DIR / "index.html")

    # ---------- state ----------
    async def state(request):
        v = V(request)
        snap = v.engine.snapshot()
        return JSONResponse({
            "clock": snap["clock"], "paused": snap["paused"], "occupancy": snap["occupancy"], "sky": snap["sky"],
            "village_info": v.village, "npcs": sorted(v.roster.npcs()),
            "runtime": snap["characters"],
            "layout": v.layout.to_dict(),
            "world": v.engine.life.objects(),
            "village": snap["village"],
            "characters": v.repo.list(),
            "roles": v.repo.role_names(),
            "control": v.control_status(),
            "models": v.models(),
            "ollama_url": v.ollama_url(),
        })

    async def stream(request):
        v = V(request)
        q = v.bus.subscribe()
        v.viewer_changed(+1)

        async def gen():
            try:
                yield f"data: {json.dumps({'kind': 'hello', **v.engine.snapshot()})}\n\n"
                while True:
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(msg)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
                    if await request.is_disconnected() or request.app.state.vault is not v:
                        break            # disconnected, or the owner switched to another village
            finally:
                v.bus.unsubscribe(q)
                v.viewer_changed(-1)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------- characters ----------
    async def list_characters(request):
        v = V(request)
        chars = v.repo.list()
        for c in chars:
            c["runtime"] = v.engine.runtime.get(c["id"]).public() if c["id"] in v.engine.runtime else None
        return JSONResponse(chars)

    async def get_character(request):
        v = V(request)
        cid = request.path_params["cid"]
        char = v.repo.get(cid)
        if not char:
            return err("Character not found", 404)
        char["runtime"] = v.engine.runtime[cid].public() if cid in v.engine.runtime else None
        rels = v.db.all("SELECT * FROM relationships WHERE a_id=? OR b_id=? ORDER BY familiarity DESC", (cid, cid))
        char["relationships"] = [{"with": r["b_id"] if r["a_id"] == cid else r["a_id"],
                                  "familiarity": r["familiarity"], "encounters": r["encounters"]} for r in rels]
        char["recent_events"] = v.bus.recent(20, actor_id=cid)
        return JSONResponse(char)

    async def create_character(request):
        v = V(request)
        try:
            char = v.repo.create(await body(request))
        except (CharacterError, ValidationError) as e:
            return err(_msg(e))
        v.engine.sync_characters()
        v.bus.publish("character", f"{char['name']} joined the Vault as {char['role']}.", actor_id=char["id"],
                      importance=3)
        v.bus.broadcast({"kind": "characters_changed"})
        return JSONResponse(char, status_code=201)

    async def update_character(request):
        v = V(request)
        try:
            char = v.repo.update(request.path_params["cid"], await body(request))
        except (CharacterError, ValidationError) as e:
            return err(_msg(e))
        v.engine.sync_characters()
        v.bus.publish("character", f"Owner updated {char['name']}'s profile.", actor_id=char["id"], importance=2)
        v.bus.broadcast({"kind": "characters_changed"})
        return JSONResponse(char)

    async def delete_character(request):
        v = V(request)
        cid = request.path_params["cid"]
        char = v.repo.get(cid)
        try:
            v.repo.delete(cid)
        except CharacterError as e:
            return err(str(e), 404 if "No character" in str(e) else 400)
        v.engine.sync_characters()
        v.bus.publish("character", f"{char['name']} left the Vault (profile archived, history kept).",
                      actor_id=cid, importance=3)
        v.bus.broadcast({"kind": "characters_changed"})
        return JSONResponse({"ok": True})

    # ---------- events ----------
    async def events(request):
        p = request.query_params
        return JSONResponse(V(request).bus.recent(
            int(p.get("limit", 100)), type=p.get("type") or None, actor_id=p.get("actor") or None,
            room_id=p.get("room") or None, before_id=int(p["before"]) if p.get("before") else None,
            min_importance=int(p.get("min_importance", 0))))

    # ---------- system ----------
    async def system(request):
        return JSONResponse(V(request).monitor.snapshot())

    async def setup(request):
        return JSONResponse(await V(request).setup_checks())

    async def models_get(request):
        v = V(request)
        return JSONResponse({"models": v.models(), "ollama_url": v.ollama_url(),
                             "max_concurrent": v.gateway.max_concurrent})

    async def model_assign(request):
        try:
            data = await body(request)
            return JSONResponse(V(request).assign_model(str(data.get("model", "")), str(data.get("group", ""))))
        except (ValueError, CharacterError, ValidationError) as e:
            return err(_msg(e) if not isinstance(e, ValueError) else str(e))

    async def model_placement(request):
        try:
            data = await body(request)
            return JSONResponse(V(request).set_model_placement(str(data.get("model", "")),
                                                               bool(data.get("on_processor"))))
        except ValueError as e:
            return err(str(e))

    async def models_put(request):
        v = V(request)
        try:
            data = await body(request)
            result = v.update_model_settings(data.get("overseer"), data.get("worker"), data.get("ollama_url"))
        except (ValueError, CharacterError) as e:
            return err(str(e))
        await v.monitor.check_ollama()
        return JSONResponse(result)

    async def focus_get(request):
        from ..work import focus as F
        return JSONResponse({"focus": V(request).work.focus(), "presets": F.PRESETS,
                             "defaults": {"brief": F.DEFAULT_BRIEF, "ignore": F.DEFAULT_IGNORE}})

    async def focus_put(request):
        from ..work import focus as F
        try:
            data = await body(request)
            f = V(request).work.set_focus(data if isinstance(data, dict) else {})
        except ValueError as e:
            return err(str(e))
        return JSONResponse({"focus": f, "presets": F.PRESETS,
                             "defaults": {"brief": F.DEFAULT_BRIEF, "ignore": F.DEFAULT_IGNORE}})

    async def world(request):
        v = V(request)
        return JSONResponse({"objects": v.engine.life.objects(), "village": v.engine.life.stats()})

    async def world_chop(request):
        """The GOD, walking in the village, chops the tree on a tile: {x, y}."""
        v = V(request)
        data = await request.json()
        try:
            x, y = int(data["x"]), int(data["y"])
        except (KeyError, TypeError, ValueError):
            return JSONResponse({"error": "Send the tile as {x, y}."}, status_code=400)
        res = v.engine.life.chop(x, y, v.engine.clock.minutes)
        return JSONResponse(res, status_code=200 if res["ok"] else 409)

    async def art_map(request):
        data = await asyncio.to_thread(V(request).art.map_png)
        return Response(data, media_type="image/png", headers={"Cache-Control": "no-cache"})

    async def art_wild(request):
        data = await asyncio.to_thread(V(request).art.wild_png)
        return Response(data, media_type="image/png")

    async def art_objects(request):
        png, meta = await asyncio.to_thread(V(request).art.objects)
        if request.url.path.endswith(".json"):
            return JSONResponse(meta)
        return Response(png, media_type="image/png")

    async def art_looks(request):
        from ..art import characters as looks
        return JSONResponse(looks.options())

    async def art_character(request):
        v = V(request)
        cid = request.path_params["cid"]
        c = v.repo.get(cid)
        if not c:
            return err("No such resident", 404)
        data = await asyncio.to_thread(v.art.character_png, c.get("appearance"), cid)
        return Response(data, media_type="image/png", headers={"Cache-Control": "no-cache"})

    async def art_preview(request):
        v = V(request)
        data = {}
        with contextlib.suppress(Exception):
            data = await request.json() or {}
        appearance = data.get("appearance") if isinstance(data.get("appearance"), dict) else {}
        png = await asyncio.to_thread(v.art.character_png, appearance, str(data.get("id", "")))
        return Response(png, media_type="image/png")

    async def providers_get(request):
        return JSONResponse(V(request).cloud.status())

    async def providers_put(request):
        v = V(request)
        try:
            data = await body(request)
            res = v.cloud.update(request.path_params["provider"],
                                 api_key=data.get("api_key") if "api_key" in data else None,
                                 remove_key=bool(data.get("remove_key")),
                                 daily_cap=data.get("daily_cap"))
        except ValueError as e:
            return err(str(e))
        v.bus.broadcast({"kind": "characters_changed"})
        return JSONResponse(res)

    async def providers_test(request):
        v = V(request)
        data = {}
        with contextlib.suppress(Exception):
            data = await request.json() or {}
        try:
            res = await v.cloud.test(str(data.get("model") or "claude-sonnet-5-5"))
        except Exception as e:  # noqa: BLE001 - shown to the owner as-is
            return err(str(e), 502)
        return JSONResponse(res)

    async def catalog(request):
        return JSONResponse(await V(request).model_catalog())

    async def pull(request):
        v = V(request)
        try:
            data = await body(request)
            return JSONResponse(v.start_download(data.get("name", ""), bool(data.get("confirm"))))
        except ValueError as e:
            return err(str(e))

    async def test_character(request):
        v = V(request)
        data = {}
        with contextlib.suppress(Exception):
            data = await request.json() or {}
        try:
            return JSONResponse(await v.test_character(request.path_params["cid"], data.get("provider"),
                                                       data.get("model")))
        except ValueError as e:
            return err(str(e), 404)
        except Exception as e:  # noqa: BLE001 - model offline, not connected, bad answer: say so plainly
            return err(_msg(e), 503)

    async def probe(request):
        v = V(request)
        data = {}
        with contextlib.suppress(Exception):
            data = await request.json()
        return JSONResponse(await v.probe((data or {}).get("model")))

    async def backup(request):
        path = V(request).db.backup()
        V(request).bus.publish("system", f"Database backup saved to {path}", importance=2)
        return JSONResponse({"path": path})

    # ---------- missions, tasks, conversations ----------
    async def missions_list(request):
        return JSONResponse(V(request).work.list_missions(int(request.query_params.get("limit", 30))))

    async def missions_create(request):
        v = V(request)
        try:
            data = await body(request)
            m = v.work.submit_mission(str(data.get("instruction", "")))
        except (ValueError, CharacterError) as e:
            return err(str(e))
        return JSONResponse(m, status_code=201)

    async def mission_get(request):
        m = V(request).work.get_mission(request.path_params["mid"])
        return JSONResponse(m) if m else err("Mission not found", 404)

    async def conversations_list(request):
        p = request.query_params
        between = [x for x in (p.get("between") or "").split(",") if x][:2] or None
        return JSONResponse(V(request).work.list_conversations(int(p.get("limit", 40)), p.get("mission") or None,
                                                               between, p.get("character") or None))

    async def quests_list(request):
        return JSONResponse(V(request).work.list_quests(request.query_params.get("status") or None))

    async def files_info(request):
        v = V(request)
        folder = request.query_params.get("folder") or None
        return JSONResponse({**v.library.stats(), "documents": v.library.list(folder),
                             "receptionist": (v.work.jobs.receptionist() or {}).get("name")})

    async def files_scan(request):
        v = V(request)
        r = await asyncio.to_thread(v.library.scan)
        v.bus.broadcast({"kind": "files_changed"})
        return JSONResponse(r)

    async def files_doc(request):
        d = V(request).library.read(request.path_params["did"], 20000)
        return JSONResponse(d) if d else err("No such file", 404)

    async def briefs_list(request):
        return JSONResponse(V(request).work.jobs.list_briefs())

    async def meeting_now(request):
        v = V(request)
        if "meeting" in v.work.running:
            return err("A meeting is already going on", 409)
        day = int(v.engine.clock.minutes // 1440) + 1
        v.work._spawn("meeting", v.work.jobs.meeting(day, force=True))
        return JSONResponse({"started": True, "day": day})

    async def trip_now(request):
        v = V(request)
        cid = request.path_params["cid"]
        c = v.work.chars().get(cid)
        if not c or c["is_overseer"]:
            return err("No such resident", 404)
        if not v.work._free_for_talk(cid, v.work.chars()):
            return err(f"{c['name']} is busy right now", 409)
        v.work._spawn("trip:" + cid, v.work.jobs.trip(c))
        return JSONResponse({"started": True})

    async def god_info(request):
        v = V(request)
        return JSONResponse({**v.god.summary(), "decisions": v.god.list_events(12),
                             "announcements": v.god.list_announcements(10), "honors": v.god.honors(),
                             "opinions": v.god.opinions(), "sky": v.engine.sky.describe(v.engine.clock.minutes),
                             "economy": v.economy.summary()})

    async def god_judge(request):
        v = V(request)
        data = await body(request) or {}
        act = request.path_params["act"]
        try:
            fn = {"bless": v.god.bless, "rebuke": v.god.rebuke}[act]
            return JSONResponse(fn(request.path_params["cid"], str(data.get("reason", ""))))
        except KeyError:
            return err("No such villager", 404)
        except ValueError as e:
            return err(str(e), 409)

    async def owner_chat(request):
        v = V(request)
        cid = request.path_params["cid"]
        data = await body(request) or {}
        if data.get("end"):
            v.work.end_owner_chat(cid)
            return JSONResponse({"ended": True})
        try:
            return JSONResponse(await v.work.owner_chat(cid, str(data.get("text", ""))))
        except KeyError:
            return err("No such villager", 404)
        except ValueError as e:
            return err(str(e))
        except Exception as e:  # noqa: BLE001  (AI offline etc.)
            return err(f"{type(e).__name__}: {e}", 503)

    async def owner_chat_history(request):
        v = V(request)
        return JSONResponse({"history": (v.db.get_kv("world_state", "owner_chat:" + request.path_params["cid"], []) or [])[-20:]})

    async def relationships(request):
        v = V(request)
        return JSONResponse({"relationships": v.god.relationships()})

    # ---------- several villages ----------
    async def villages_list(request):
        from .. import villages
        v = V(request)
        reg = villages.load()
        return JSONResponse({"current": v.village.get("slug", "home"), "villages": reg["villages"],
                             "themes": villages.THEMES})

    async def villages_create(request):
        from .. import villages
        data = await body(request) or {}
        try:
            return JSONResponse(villages.create(data.get("name", ""), data.get("theme", "village"),
                                                data.get("purpose", "")))
        except ValueError as e:
            return err(str(e))

    async def villages_switch(request):
        """Save this village and wake another one up, without restarting anything else."""
        from .. import villages
        data = await body(request) or {}
        slug = str(data.get("slug", ""))
        old = V(request)
        if not villages.get(slug):
            return err("No such village", 404)
        if slug == old.village.get("slug"):
            return JSONResponse({"current": slug})
        base = getattr(old, "base_config", None) or old.config
        cfg = villages.config_for(base, slug)
        old.bus.broadcast({"kind": "village_switching", "to": slug})
        await asyncio.sleep(0.3)
        await old.stop()
        new = Vault(cfg)
        new.base_config = base
        new.console = old.console
        new.bus.listeners.extend(l for l in old.bus.listeners if getattr(l, "__name__", "") == "print_event")
        await new.start()
        request.app.state.vault = new
        vault_holder["vault"] = new
        villages.set_current(slug)
        return JSONResponse({"current": slug, "village": new.village})

    async def villages_envoy(request):
        from .. import villages
        data = await body(request) or {}
        try:
            return JSONResponse(villages.send_envoy(V(request), str(data.get("cid", "")), str(data.get("to", ""))))
        except KeyError:
            return err("No such village", 404)
        except (ValueError, Exception) as e:  # noqa: BLE001
            return err(str(e))

    async def tools_get(request):
        v = V(request)
        comfy = await asyncio.to_thread(v.tools.comfy_available)
        return JSONResponse({"settings": v.tools.settings(), "log": v.tools.log(60), "comfyui": comfy,
                             "vision_model": v.work.jobs.night.vision_model(),
                             "vision_agent": (v.work.jobs.night.vision_agent() or {}).get("name")})

    async def tools_put(request):
        v = V(request)
        return JSONResponse(v.tools.update_settings(await body(request) or {}))

    # ---------- the Command Center: everything in one view ----------
    async def command(request):
        from .. import villages
        v = V(request)
        npcs = v.roster.npcs()
        pins = v.db.get_kv("settings", "roster_pins", {}) or {}
        coins = v.economy.wallets()
        honors = {h["id"]: h for h in v.god.honors()}
        rts = {rt.character_id: rt for rt in v.engine.runtime.values()}
        people = []
        for c in v.repo.list():
            rt = rts.get(c["id"])
            provider, model = v.work.brain(c)
            people.append({"id": c["id"], "name": c["name"], "role": c["role"], "model": model, "provider": provider,
                           "own_model": c.get("model") or "", "coins": coins.get(c["id"]),
                           "npc": c["id"] in npcs, "pin": pins.get(c["id"]), "is_overseer": c["is_overseer"],
                           "state": rt.state if rt else "", "activity": rt.activity if rt else "",
                           "inside": rt.inside if rt else None, "badge": v.god.badge(c["id"]),
                           "score": (honors.get(c["id"]) or {}).get("score", 0),
                           "task": (v.work.directives.get(c["id"]) or {}).get("activity", "")})
        nr = sorted((Path(v.library.root) / "Finished Work" / "Night Reports").glob("*.md"))
        return JSONResponse({
            "village": v.village, "villages": villages.load()["villages"], "focus": v.work.focus(),
            "people": people, "roster_size": v.roster.size(), "economy": v.economy.summary(),
            "resources": v.resources.latest, "requests": [e for e in v.god.list_events(20) if e["status"] == "open"],
            "pending_quests": v.db.one("SELECT COUNT(*) n FROM quests WHERE status='pending'")["n"],
            "night_report": nr[-1].read_text(encoding="utf-8", errors="replace")[:2500] if nr else "",
            "hardware": v.hardware.report(v.work._installed or None), "tools": v.tools.settings(),
            "tool_log": v.tools.log(15), "models": v.models(),
        })

    async def roster_put(request):
        v = V(request)
        data = await body(request) or {}
        if "size" in data:
            try:
                v.roster.set_size(int(data["size"]))
            except (TypeError, ValueError):
                return err("size must be a number")
        if "pin" in data:
            v.roster.pin(str(data.get("cid", "")), data.get("pin"))
        return JSONResponse({"size": v.roster.size(), "npcs": sorted(v.roster.npcs())})

    async def hardware_get(request):
        v = V(request)
        return JSONResponse(v.hardware.report(v.work._installed or None))

    async def hardware_apply(request):
        v = V(request)
        data = await body(request) or {}
        if not data.get("confirm"):
            return err("Applying a package downloads models (several GB). Send confirm: true.")
        try:
            return JSONResponse(v.hardware.apply(str(data.get("package", ""))))
        except ValueError as e:
            return err(str(e))

    async def claude_export(request):
        v = V(request)
        return JSONResponse({"file": await asyncio.to_thread(v.claude_desk.export)})

    async def time_mode(request):
        v = V(request)
        data = await body(request) or {}
        try:
            mode = v.engine.sky.set_time_mode(str(data.get("mode", "")))
        except ValueError as e:
            return err(str(e))
        v.engine._mode_checked = 0
        return JSONResponse({"time_mode": mode})

    async def god_decide(request):
        v = V(request)
        data = await body(request)
        try:
            return JSONResponse(v.god.decide(request.path_params["eid"], str((data or {}).get("option", ""))))
        except KeyError:
            return err("No such decision", 404)
        except ValueError as e:
            return err(str(e), 409)

    async def announce(request):
        v = V(request)
        data = await body(request)
        try:
            a = v.god.announce(str((data or {}).get("text", "")))
        except ValueError as e:
            return err(str(e))
        v.work._spawn("react:" + a["id"], v.work.react_to_announcement(a["text"]))
        return JSONResponse(a)

    async def questions_list(request):
        return JSONResponse(V(request).work.list_questions())

    async def question_answer(request):
        v = V(request)
        action = request.path_params["action"]
        if action not in ("answer", "dismiss"):
            return err("Use answer or dismiss", 404)
        data = {}
        with contextlib.suppress(Exception):
            data = await request.json() or {}
        try:
            return JSONResponse(v.work.answer_question(request.path_params["qid"], str(data.get("answer", "")),
                                                       dismiss=action == "dismiss"))
        except KeyError:
            return err("No such question", 404)
        except ValueError as e:
            return err(str(e), 409)

    async def quest_decide(request):
        v = V(request)
        action = request.path_params["action"]
        if action not in ("approve", "decline"):
            return err("Use approve or decline", 404)
        data = {}
        with contextlib.suppress(Exception):
            data = await request.json() or {}
        try:
            return JSONResponse(v.work.decide_quest(request.path_params["qid"], action == "approve",
                                                    str(data.get("note", ""))))
        except KeyError:
            return err("No such quest", 404)
        except ValueError as e:
            return err(str(e), 409)

    async def memories_list(request):
        v = V(request)
        p = request.query_params
        if p.get("q"):
            items = v.work.memory.search(p["q"], limit=int(p.get("limit", 20)))
        else:
            items = v.work.memory.recent(kind=p.get("kind") or None, character_id=p.get("character") or None,
                                         limit=int(p.get("limit", 60)))
        return JSONResponse({"items": items, "counts": v.work.memory.counts(), "search": "fts5" if v.work.memory.fts
                             else "words"})

    async def memory_forget(request):
        v = V(request)
        if not v.work.memory.forget(request.path_params["mid"]):
            return err("No such memory", 404)
        v.bus.publish("memory", "Owner removed a memory.", importance=2)
        return JSONResponse({"forgotten": request.path_params["mid"]})

    async def resources(request):
        return JSONResponse(V(request).resources.assess())

    async def conversation_get(request):
        c = V(request).work.get_conversation(request.path_params["cid"])
        return JSONResponse(c) if c else err("Conversation not found", 404)

    # ---------- control ----------
    async def control(request):
        v = V(request)
        action = request.path_params["action"]
        if action == "pause":
            v.pause()
        elif action == "resume":
            v.resume()
        elif action == "emergency-stop":
            return JSONResponse({**v.emergency_stop(), **v.control_status()})
        elif action != "status":
            return err("Unknown control action", 404)
        return JSONResponse(v.control_status())

    routes = [
        Route("/", index),
        Route("/api/state", state),
        Route("/api/stream", stream),
        Route("/api/characters", list_characters, methods=["GET"]),
        Route("/api/characters", create_character, methods=["POST"]),
        Route("/api/characters/{cid}", get_character, methods=["GET"]),
        Route("/api/characters/{cid}", update_character, methods=["PUT", "PATCH"]),
        Route("/api/characters/{cid}", delete_character, methods=["DELETE"]),
        Route("/api/events", events),
        Route("/api/system", system),
        Route("/api/setup", setup),
        Route("/api/settings/models", models_get, methods=["GET"]),
        Route("/api/settings/models", models_put, methods=["PUT"]),
        Route("/api/inference/probe", probe, methods=["POST"]),
        Route("/api/models", catalog, methods=["GET"]),
        Route("/api/providers", providers_get, methods=["GET"]),
        Route("/api/providers/{provider}", providers_put, methods=["PUT"]),
        Route("/api/providers/{provider}/test", providers_test, methods=["POST"]),
        Route("/api/world", world, methods=["GET"]),
        Route("/api/world/chop", world_chop, methods=["POST"]),
        Route("/api/art/map.png", art_map, methods=["GET"]),
        Route("/api/art/wild.png", art_wild, methods=["GET"]),
        Route("/api/art/objects.png", art_objects, methods=["GET"]),
        Route("/api/art/objects.json", art_objects, methods=["GET"]),
        Route("/api/art/looks", art_looks, methods=["GET"]),
        Route("/api/art/character/{cid}.png", art_character, methods=["GET"]),
        Route("/api/art/preview.png", art_preview, methods=["POST"]),
        Route("/api/quests", quests_list, methods=["GET"]),
        Route("/api/questions", questions_list, methods=["GET"]),
        Route("/api/god", god_info, methods=["GET"]),
        Route("/api/god/decide/{eid}", god_decide, methods=["POST"]),
        Route("/api/announce", announce, methods=["POST"]),
        Route("/api/god/{act}/{cid}", god_judge, methods=["POST"]),
        Route("/api/time_mode", time_mode, methods=["PUT"]),
        Route("/api/chat/{cid}", owner_chat, methods=["POST"]),
        Route("/api/chat/{cid}", owner_chat_history, methods=["GET"]),
        Route("/api/relationships", relationships, methods=["GET"]),
        Route("/api/tools", tools_get, methods=["GET"]),
        Route("/api/command", command, methods=["GET"]),
        Route("/api/roster", roster_put, methods=["PUT"]),
        Route("/api/hardware", hardware_get, methods=["GET"]),
        Route("/api/hardware/apply", hardware_apply, methods=["POST"]),
        Route("/api/claude_desk/export", claude_export, methods=["POST"]),
        Route("/api/tools", tools_put, methods=["PUT"]),
        Route("/api/villages", villages_list, methods=["GET"]),
        Route("/api/villages", villages_create, methods=["POST"]),
        Route("/api/villages/switch", villages_switch, methods=["POST"]),
        Route("/api/villages/envoy", villages_envoy, methods=["POST"]),
        Route("/api/files", files_info, methods=["GET"]),
        Route("/api/files/scan", files_scan, methods=["POST"]),
        Route("/api/files/doc/{did}", files_doc, methods=["GET"]),
        Route("/api/briefs", briefs_list, methods=["GET"]),
        Route("/api/meeting", meeting_now, methods=["POST"]),
        Route("/api/trips/{cid}", trip_now, methods=["POST"]),
        Route("/api/questions/{qid}/{action}", question_answer, methods=["POST"]),
        Route("/api/focus", focus_get, methods=["GET"]),
        Route("/api/focus", focus_put, methods=["PUT"]),
        Route("/api/quests/{qid}/{action}", quest_decide, methods=["POST"]),
        Route("/api/memories", memories_list, methods=["GET"]),
        Route("/api/memories/{mid}", memory_forget, methods=["DELETE"]),
        Route("/api/resources", resources, methods=["GET"]),
        Route("/api/models/pull", pull, methods=["POST"]),
        Route("/api/models/placement", model_placement, methods=["PUT"]),
        Route("/api/models/assign", model_assign, methods=["POST"]),
        Route("/api/characters/{cid}/test", test_character, methods=["POST"]),
        Route("/api/backup", backup, methods=["POST"]),
        Route("/api/control/{action}", control, methods=["GET", "POST"]),
        Route("/api/missions", missions_list, methods=["GET"]),
        Route("/api/missions", missions_create, methods=["POST"]),
        Route("/api/missions/{mid}", mission_get, methods=["GET"]),
        Route("/api/conversations", conversations_list, methods=["GET"]),
        Route("/api/conversations/{cid}", conversation_get, methods=["GET"]),
    ]
    if WEB_DIR.exists():  # the browser dashboard is optional; the backend never needs it
        routes.append(Mount("/static", StaticFiles(directory=WEB_DIR), name="static"))
    return Starlette(routes=routes, lifespan=lifespan)


def _msg(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
    return str(e)
