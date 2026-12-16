"""Model capability probe.

Answers, on YOUR hardware with YOUR model, the question "can this model do
what the Overseer needs?" by running three small real tests through the
gateway (so they respect the 2-job limit):

  1. basic   - does the model answer at all, and how fast?
  2. json    - can it fill a JSON schema (Ollama structured outputs)?  The
               Vault's primary way of getting plans/decisions from the model.
  3. tools   - does it make a correct native tool call? Used only if reliable.

Nothing here is trusted blindly: every answer is parsed and checked in code.
"""
from __future__ import annotations

import json
import time

from .gateway import InferenceGateway
from .ollama_client import OllamaClient, OllamaError, OllamaUnavailable

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "objective": {"type": "string"},
        "tasks": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "role": {"type": "string", "enum": ["researcher", "archivist", "engineer", "inspector"]},
                    "priority": {"type": "string", "enum": ["critical", "high", "normal", "low"]},
                },
                "required": ["title", "role", "priority"],
            },
        },
    },
    "required": ["objective", "tasks"],
}

ASSIGN_TOOL = {
    "type": "function",
    "function": {
        "name": "assign_task",
        "description": "Assign a task to a worker in the Vault.",
        "parameters": {
            "type": "object",
            "properties": {
                "worker_role": {"type": "string", "enum": ["researcher", "archivist", "engineer", "inspector"]},
                "title": {"type": "string", "description": "Short task title"},
                "priority": {"type": "string", "enum": ["critical", "high", "normal", "low"]},
            },
            "required": ["worker_role", "title", "priority"],
        },
    },
}


async def probe_model(client: OllamaClient, gateway: InferenceGateway, model: str, priority: int = 5) -> dict:
    report: dict = {"model": model, "started_at": time.time(), "tests": {}, "capabilities": None}

    try:
        info = await client.show(model)
        report["capabilities"] = info.get("capabilities")
        report["details"] = info.get("details", {})
    except OllamaUnavailable as e:
        report["error"] = str(e)
        report["verdict"] = "Ollama is not reachable, so the model could not be tested."
        return report
    except OllamaError as e:
        report["error"] = str(e)
        report["verdict"] = f"Model '{model}' is not available on this Ollama server. Pull it first (ollama pull {model})."
        return report

    think = False if "thinking" in (report["capabilities"] or []) else None

    async def run(name, coro_fn):
        fut = gateway.submit(coro_fn, priority=priority, requester="setup", purpose=f"probe:{name}", model=model)
        try:
            res = await fut
            return res, None
        except Exception as e:  # recorded, not hidden
            return None, f"{type(e).__name__}: {e}"

    # 1. basic
    res, err = await run("basic", lambda: client.chat(model, [
        {"role": "user", "content": "Reply with exactly one word: READY"}], options={"temperature": 0}, think=think))
    report["tests"]["basic"] = _result(res, err, lambda r: "READY" in r["message"].get("content", "").upper())

    # 2. structured JSON
    res, err = await run("json", lambda: client.chat(model, [
        {"role": "system", "content": "You are the Overseer of an underground facility. You plan work for specialists."},
        {"role": "user", "content": "Objective: produce a short verified report on how to store potatoes long-term. "
                                    "Break it into 2-4 tasks for the right specialists."}],
        format=PLAN_SCHEMA, options={"temperature": 0}, think=think))
    report["tests"]["json"] = _result(res, err, _valid_plan)

    # 3. native tool call
    if report["capabilities"] is not None and "tools" not in report["capabilities"]:
        report["tests"]["tools"] = {"passed": False, "skipped": True,
                                    "detail": "Ollama reports this model has no native tool support."}
    else:
        res, err = await run("tools", lambda: client.chat(model, [
            {"role": "system", "content": "You manage workers. Use the assign_task tool to delegate."},
            {"role": "user", "content": "Have the researcher look up the boiling point of water at high altitude. Normal priority."}],
            tools=[ASSIGN_TOOL], options={"temperature": 0}))
        report["tests"]["tools"] = _result(res, err, _valid_tool_call)

    t = report["tests"]
    if t["basic"]["passed"] and t["json"]["passed"]:
        report["verdict"] = ("Suitable as the Overseer: structured planning works"
                             + (" and native tool calls work." if t["tools"]["passed"] else
                                ". Native tool calls did not pass, so the Vault will use structured JSON (which works)."))
    elif t["basic"]["passed"]:
        report["verdict"] = "The model answers but could not fill a plan schema reliably. Try a larger model for the Overseer."
    else:
        report["verdict"] = "The model did not answer correctly. See the errors below."
    report["finished_at"] = time.time()
    return report


def _result(res, err, check) -> dict:
    if err:
        return {"passed": False, "error": err}
    msg = res.get("message", {})
    out = {"latency_s": res.get("_latency_s"), "content": (msg.get("content") or "")[:600],
           "tool_calls": msg.get("tool_calls")}
    try:
        out["passed"] = bool(check(res))
    except Exception as e:
        out["passed"] = False
        out["detail"] = f"Response did not match what was expected: {e}"
    if res.get("eval_count") and res.get("eval_duration"):
        out["tokens_per_s"] = round(res["eval_count"] / (res["eval_duration"] / 1e9), 1)
    return out


def _valid_plan(res) -> bool:
    plan = json.loads(res["message"]["content"])
    tasks = plan["tasks"]
    return isinstance(plan["objective"], str) and 1 <= len(tasks) <= 8 and all(
        t["role"] in ("researcher", "archivist", "engineer", "inspector") and t["title"].strip() for t in tasks)


def _valid_tool_call(res) -> bool:
    calls = res["message"].get("tool_calls") or []
    if not calls:
        return False
    fn = calls[0]["function"]
    args = fn["arguments"] if isinstance(fn["arguments"], dict) else json.loads(fn["arguments"])
    return fn["name"] == "assign_task" and args.get("worker_role") == "researcher" and bool(args.get("title"))
