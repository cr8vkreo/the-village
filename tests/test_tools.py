"""Tools: the permission check is code, the web is read-only, private addresses and downloads are refused."""
import http.server
import threading

import pytest

from fake_ollama import FakeOllama
from test_api import Running
from test_work import fast  # noqa: F401
from vault_server import tools as tools_mod


class Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/page":
            body = (b"<html><head><title>Etsy template sellers</title><script>evil()</script></head>"
                    b"<body><h1>Selling templates</h1><p>Budget templates sell for $5-$15.</p></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            body = b"MZ\x90\x00binary"
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_permissions_private_addresses_downloads_and_the_sandbox(fast, monkeypatch):
    srv_http = http.server.HTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=srv_http.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv_http.server_port}"
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            t = v.tools
            t.update_settings({"web": True})
            ada, theo = v.engine.characters["ada"], v.engine.characters["theo"]     # researcher, inspector
            assert t.allowed(ada, "web_fetch") and not t.allowed(theo, "web_fetch")
            with pytest.raises(tools_mod.ToolError):
                t.web_fetch(theo, base + "/page")                                   # not their tool
            with pytest.raises(tools_mod.ToolError, match="Private"):
                t.web_fetch(ada, base + "/page")                                    # this PC is off limits
            monkeypatch.setattr(tools_mod, "_public_host", lambda h: True)          # pretend it's a public site
            page = t.web_fetch(ada, base + "/page")
            assert page["title"] == "Etsy template sellers" and "$5-$15" in page["text"] and "evil" not in page["text"]
            with pytest.raises(tools_mod.ToolError, match="downloads"):
                t.web_fetch(ada, base + "/file.exe")
            t.update_settings({"allowlist": ["example.com"]})
            with pytest.raises(tools_mod.ToolError, match="allowed sites"):
                t.web_fetch(ada, base + "/page")
            t.update_settings({"web": False, "allowlist": []})
            assert not t.allowed(ada, "web_fetch")
            rel = t.workshop_write(ada, "../../evil.md", "notes")
            assert rel.startswith("Workshop/") and ".." not in rel
            assert any(e["tool"] == "web_fetch" and e["result"].startswith("refused") for e in t.log())
            code, info = srv.req("GET", "/api/tools")
            assert code == 200 and info["settings"]["web"] is False and info["log"]


def test_pick_checkpoint_prefers_turbo():
    from vault_server.tools import Tools
    pick = Tools.pick_checkpoint
    assert pick(["sd_xl_base_1.0.safetensors", "sd_xl_turbo_1.0_fp16.safetensors"])[:3] == \
        ("sd_xl_turbo_1.0_fp16.safetensors", 512, 4)
    assert pick(["sd_xl_base_1.0.safetensors", "v1-5-pruned.safetensors"])[0] == "v1-5-pruned.safetensors"
    assert pick(["sd_xl_base_1.0.safetensors"])[1] == 768
