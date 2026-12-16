"""Prompts and answer formats (JSON schemas) for the Overseer, the Supervisor and the residents.

Every model answer must match a schema (Ollama enforces the shape) and is then
checked again in Python before the Vault acts on it.
"""
from __future__ import annotations

KNOWLEDGE_NOTE = ("You have no internet access and no document library yet: work from your own knowledge, "
                  "say plainly when you are unsure, and never invent sources, statistics or quotes.")


def persona(c: dict) -> str:
    role = "Overseer" if c.get("is_overseer") else c["role"]
    return (f"You are {c['name']}, the {role} of THE VAULT, an underground facility run by AI residents for "
            f"its human owner (the place is now a small village). Chain of command: the Overseer sets goals and signs off the final report; "
            f"the Supervisor hands out tasks and checks the work; specialists do the work.\nSpecialty: {c.get('specialty','')}\nPersonality: {c.get('personality','')}\n"
            f"How you speak: {c.get('communication_style','')}\nInterests: {', '.join(c.get('interests', []))}\n"
            f"Stay in character. Sound like a real colleague, not an assistant: plain everyday words, contractions, "
            f"no corporate jargon or buzzwords, and don't read task titles back in quotes. {KNOWLEDGE_NOTE}")


def plan_schema(roles: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "understanding": {"type": "string", "description": "One or two sentences: what the owner wants."},
            "tasks": {
                "type": "array", "minItems": 1, "maxItems": 5,
                "items": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string", "description": "t1, t2, ..."},
                        "title": {"type": "string"},
                        "role": {"type": "string", "enum": roles},
                        "description": {"type": "string"},
                        "expected_output": {"type": "string"},
                        "depends_on": {"type": "array", "items": {"type": "string"}},
                        "collaborate_with": {"type": "string", "enum": roles + ["none"]},
                    },
                    "required": ["key", "title", "role", "description", "expected_output", "depends_on",
                                 "collaborate_with"],
                },
            },
            "owner_note": {"type": "string", "description": "Short note to the owner about the plan."},
        },
        "required": ["understanding", "tasks", "owner_note"],
    }


def plan_prompt(instruction: str, team: list[dict], memory: str = "") -> str:
    lines = "\n".join(f"- {c['name']} ({c['role']}): {c.get('specialty','')}" for c in team)
    remembered = (f"What the village remembers from earlier work (reuse it; don't redo work that is already good, "
                  f"and plan fewer tasks if most of the answer already exists):\n{memory}\n\n") if memory else ""
    return (f"The owner gave you this instruction:\n\"\"\"{instruction}\"\"\"\n\n{remembered}Your team:\n{lines}\n\n"
            "Break the work into 2-4 focused tasks for the right specialists (one task per person is fine). "
            "Use depends_on with earlier task keys when a task needs another's result. For each task, pick "
            "collaborate_with: a colleague role it would genuinely help to brainstorm with first, or 'none'. "
            "If there is an inspector, the last task should be the inspector checking the combined work. "
            "Keep titles short. Keep the plan realistic for a small team with no internet access.")


TURN_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string", "description": "Your next spoken line, 1-3 sentences."},
        "end_conversation": {"type": "boolean"},
    },
    "required": ["message", "end_conversation"],
}


MAKE_IT_RULE = ("Everything you propose must be something you two can MAKE yourselves, now, as finished files: "
                "writing, plans, templates, checklists, scripts, code, research from your own knowledge. The thing "
                "you write IS the product. Never propose building an app, website, platform, service, API or "
                "\"wrapper\" as the idea, and never say you need one first.")


def _owner(f: dict) -> str:
    return f.get("owner_name") or "the owner"


def _t(f: dict, value: str) -> str:
    name = _owner(f)
    return value.replace("the owner", name).replace("The owner", name) if name != "the owner" else value


def experts_style(f: dict, me: dict, other_names: str, transcript: list, turns_left: int) -> str:
    """Long, curious talks between two experts about online/digital ways to make money: ideas only."""
    boss = _owner(f)
    topic = _t(f, f.get("topic") or "digital and online ways to make money for the owner")
    first = not transcript
    second = len(transcript) == 1
    where = ("You START this conversation: pick ONE specific online money angle that fits YOUR expertise and "
             "hasn't been discussed before (see the ideas already proposed), say it in a sentence, and ask "
             f"{other_names} what they are expert at and how their skills could help with it." if first else
             f"Answer {other_names}'s question first: say plainly what you are expert at (your role and skills), "
             "then react to their angle and ask a follow-up question." if second else
             "Keep it a real conversation: answer what you were just asked, then add something from YOUR "
             "expertise (a twist, how to make it better, what it should be priced at, what makes it stand out) "
             "and ask ONE follow-up question that digs deeper. Combine your two skill sets.")
    wrap = (f" Only {turns_left} lines left: start pulling it together into the single best idea for {boss}."
            if 0 < turns_left <= 2 else "")
    return (f"You are two experts swapping ideas, with no task assigned, about: {topic}. Only digital and online "
            f"ways of making money count (no shops, stock or anything physical). You are NOT going to carry any "
            f"of it out: you are collecting good ideas for {boss}, so describe exactly what the product is, who would "
            f"buy it (a type of buyer, never a list of names), a price, and roughly what it could earn. Never ask "
            f"{boss} who the customers are or for leads, data or lists: estimate it yourselves. "
            + (f"What {boss} is looking for: {_t(f, f['brief'])} " if f.get("brief") else "")
            + (f"Don't get stuck on (that's for {boss} to handle later): {_t(f, f['ignore'])} "
               if f.get("ignore") else "")
            + where + " No small talk, no made-up statistics; say 'I think' when you're guessing." + wrap)


def idea_style(focus: dict | None) -> str:
    f = focus or {}
    topic = _t(f, f.get("topic") or "ways to earn money for the owner")
    return (f"You are brainstorming, with no task assigned, about ONE thing only: {topic}. "
            + (f"What {_owner(f)} is looking for: {_t(f, f['brief'])} " if f.get("brief") else "")
            + (f"Do NOT get stuck on these, {_owner(f)} handles them; never call them blockers, just skip them: "
               f"{_t(f, f['ignore'])} " if f.get("ignore") else "")
            + MAKE_IT_RULE + " Propose or improve ONE concrete idea at a time: what you would make, who it is "
            "for, and the first thing you would produce. Push back only on ideas that are weak or that you "
            "couldn't actually make. No small talk, no hobbies, no made-up facts. Aim to agree on one idea and "
            "its first deliverable.")


def turn_prompt(me: dict, other_names: str, kind: str, topic: str, context: str, transcript: list[tuple[str, str]],
                turns_left: int, focus: dict | None = None) -> str:
    convo = "\n".join(f"{who}: {text}" for who, text in transcript) or "(nobody has spoken yet; you start)"
    style = {
        "work": "This is a quick working chat. Share a concrete idea, build on or push back on what was said, and "
                "work toward an agreed approach.",
        "report": "You are handing in or reviewing finished work. Talk about the actual content: name a specific "
                  "point that is good or weak. Be direct and brief.",
        "casual": "This is a casual chat on a break. Be natural and friendly. It is fine to mention current work "
                  "or swap an idea, but keep it light.",
        "idea": "",
    }[kind]
    experts = kind == "idea" and (focus or {}).get("style") == "experts"
    if kind == "idea":
        style = experts_style(focus or {}, me, other_names, transcript, turns_left) if experts else idea_style(focus)
    hint = " You are running out of time: wrap up now." if turns_left <= 1 else ""
    if experts:
        return (f"You are talking with {other_names}.\n{('Context: ' + context) if context else ''}\n\n"
                f"Conversation so far:\n{convo}\n\n{style} Reply with ONLY your next line (2-4 sentences, no "
                "name prefix, no stage directions). This is meant to be a long conversation: set end_conversation "
                f"to true only when you have truly run out of things to explore.{hint}")
    return (f"You are talking with {other_names}.\nTopic: {topic}\n{('Context: ' + context) if context else ''}\n\n"
            f"Conversation so far:\n{convo}\n\n{style} Reply with ONLY your next line (1-3 sentences, no "
            "name prefix, no stage directions). Set end_conversation to true when you have agreed on something, "
            f"have nothing useful to add, or need to get back to work.{hint}")


OUTCOME_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "ideas": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
        "agreed_approach": {"type": "string"},
        "open_questions": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
        "outcome_type": {"type": "string", "enum": ["none", "shared_information", "decision_to_collaborate",
                                                    "suggestion_to_overseer", "proposed_task"]},
    },
    "required": ["summary", "ideas", "agreed_approach", "open_questions", "outcome_type"],
}


IDEA_OUTCOME_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "2-3 plain sentences: what they discussed and concluded."},
        "both_agree": {"type": "boolean",
                       "description": "True only if BOTH people clearly said the idea is good and worth doing."},
        "title": {"type": "string", "description": "Short name for the idea (max 8 words), empty if none."},
        "idea": {"type": "string", "description": "The idea in 2-4 sentences: what they would make, who it is for, and how it helps the owner."},
        "why": {"type": "string", "description": "Why it could work, in one or two sentences."},
        "plan_steps": {"type": "array", "items": {"type": "string"}, "maxItems": 6,
                       "description": "Concrete steps the residents themselves can carry out, in order, starting with the first deliverable they will write."},
        "owner_actions": {"type": "array", "items": {"type": "string"}, "maxItems": 5,
                          "description": "Steps only the owner can do (payments, accounts, publishing, contacting people...)."},
        "learned": {"type": "string",
                    "description": "What each person said they are expert at or good at, in one sentence each."},
        "question_for_owner": {"type": "string",
                               "description": "If something about the owner's wishes would have helped this "
                                              "conversation, ONE short question to ask the owner (end with ?). "
                                              "Empty if none."},
        "question_why": {"type": "string", "description": "Why the answer would help, one sentence. Empty if none."},
    },
    "required": ["summary", "both_agree", "title", "idea", "why", "plan_steps", "owner_actions", "learned",
                 "question_for_owner", "question_why"],
}

QUEST_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["forward", "turn_down"],
                    "description": "forward = worth the owner's time; turn_down = not good enough yet."},
        "score": {"type": "integer", "minimum": 1, "maximum": 5},
        "title": {"type": "string", "description": "A clear, short name for the idea (max 8 words)."},
        "notes_for_owner": {"type": "string",
                            "description": "2-3 plain sentences: why it is (or isn't) worth doing and the main risk."},
        "feedback_to_team": {"type": "string", "description": "What the residents should learn or improve."},
        "plan_steps": {"type": "array", "items": {"type": "string"}, "maxItems": 7,
                       "description": "The improved, executable steps the residents will carry out."},
        "owner_actions": {"type": "array", "items": {"type": "string"}, "maxItems": 5,
                          "description": "Concrete things only the owner must do, in order."},
    },
    "required": ["verdict", "score", "title", "notes_for_owner", "feedback_to_team", "plan_steps", "owner_actions"],
}


def quest_review_prompt(q: dict, proposers: str, past: str, focus: dict | None = None) -> str:
    f = focus or {}
    steps = "\n".join(f"- {x}" for x in q["first_steps"]) or "- (none given)"
    owner = "\n".join(f"- {x}" for x in q["needs"]) or "- (none given)"
    return _t(f, f"Two residents ({proposers}) agreed on this idea while thinking about: "
            f"{f.get('topic') or 'ways to earn money for the owner'}. Decide whether to forward it to the owner.\n\n"
            f"Title: {q['title']}\nIdea: {q['idea']}\nWhy: {q['why']}\n"
            f"Their plan:\n{steps}\nWhat the owner would do:\n{owner}\n\n"
            + (f"What the owner is looking for: {f['brief']}\n\n" if f.get("brief") else "")
            + (f"Ideas already proposed and decisions so far:\n{past}\n\n" if past else "")
            + ("Forward it only if it is a realistic digital/online way to make money, fits what the owner is "
               "looking for, is concrete about who pays and how to start, and isn't a repeat. The residents only "
               "propose ideas here; the owner decides what to do with them. "
               if f.get("style") == "experts" else
               "Forward it only if it is realistic, fits what the owner is looking for, and the residents can "
               "produce the main work themselves as finished files (they are AI agents on the owner's PC: they "
               "write, research from their own knowledge, code and check work). ")
              + (f"These are the owner's job and are NOT reasons to turn an idea down: {f['ignore']} "
                 if f.get("ignore") else "Payments, accounts and contacting customers are the owner's job and are "
                 "NOT reasons to turn an idea down. ")
              + ("Turn down repeats of earlier ideas and vague ideas." if f.get("style") == "experts" else
                 "Turn down ideas whose main work is building or running an app, website, platform or 'wrapper', "
                 "repeats of earlier ideas, and vague ideas.") + " If you forward it, tighten the plan into clear "
              "executable steps that start with the first deliverable, and list exactly what the owner must do.")


def idea_context(a: dict, b: dict, abilities: str, past: str, memories: str, answers: str = "",
                 owner: str = "the owner", talk_only: bool = False) -> str:  # noqa: D401
    who = "; ".join(f"{p['name']} ({p['role']}"
                    + (f", specialty {p['specialty']}" if p.get("specialty") else "")
                    + f": {', '.join(p.get('skills', [])[:4])})" for p in (a, b))
    return (f"Who is talking: {who}.\n"
            + ("" if talk_only else f"What the village can do today: {abilities}\n")
            + (f"What {owner} has told the village when asked:\n{answers}\n" if answers else "")
            + (f"Ideas already proposed to {owner} (don't repeat them; learn from {owner}'s decisions):\n{past}\n"
               if past else "")
            + (f"Things you remember:\n{memories}\n" if memories else ""))


def outcome_prompt(topic: str, transcript: list[tuple[str, str]], owner: str = "") -> str:
    convo = "\n".join(f"{who}: {text}" for who, text in transcript)
    return (f"Summarise this conversation about \"{topic}\" for the record. Only include what was actually said."
            + (f" The owner of the village is called {owner}; any question for the owner goes to {owner}."
               if owner and owner != "the owner" else "")
            + f"\n\n{convo}")


WORK_SCHEMA = {
    "type": "object",
    "properties": {
        "result": {"type": "string", "description": "The deliverable itself, in plain text or simple markdown."},
        "key_points": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
        "assumptions": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "needs_verification": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["result", "key_points", "assumptions", "needs_verification", "confidence"],
}


def work_prompt(task: dict, mission_instruction: str, ideas: dict | None, inputs: list[dict],
                feedback: str | None, memory: str = "") -> str:
    parts = [f"The owner's overall request: \"{mission_instruction}\"",
             f"Your task: {task['title']}\n{task['description']}\nExpected output: {task['expected_output']}"]
    if memory:
        parts.append("From the village memory (earlier results you can build on, and lessons from past reviews of "
                     "your role; follow the lessons):\n" + memory)
    if ideas:
        parts.append("Ideas from your discussion with a colleague:\n- " + "\n- ".join(ideas.get("ideas", []))
                     + f"\nAgreed approach: {ideas.get('agreed_approach','')}")
    for i in inputs:
        parts.append(f"Result from {i['by']} ({i['title']}):\n{clip(i['result'], 2500)}")
    if inputs:
        parts.append("Use the team results above: combine, correct and rewrite them into your deliverable.")
    if feedback:
        parts.append(f"Your previous version was sent back with this feedback: {feedback}\nFix it.")
    parts.append("If part of the job needs the owner (taking payments, opening accounts, publishing, contacting "
                 "people), don't stop there: do everything else, and finish with a short, exact list of what the owner "
                 "needs to do.")
    parts.append("IMPORTANT: the 'result' field must contain the finished deliverable itself, written out in full "
                 "(for example the whole guide, the whole list, the whole plan). Never describe the work, report "
                 "status, or say that it is done or ready for review: write the actual thing. Be concrete and useful, "
                 "about 150-400 words. List anything that should be double-checked under needs_verification.")
    return "\n\n".join(parts)


REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["accept", "revise"]},
        "feedback": {"type": "string"},
        "score": {"type": "integer", "minimum": 1, "maximum": 5},
    },
    "required": ["verdict", "feedback", "score"],
}


def review_prompt(task: dict, output: dict, allow_revision: bool) -> str:
    return (f"Review this deliverable.\nTask: {task['title']}\nExpected: {task['expected_output']}\n\n"
            "First check: does the result actually CONTAIN the deliverable, or does it only describe the work or "
            "claim it is finished? If it only describes it, the verdict must be 'revise'.\n\n"
            f"Result:\n{clip(output.get('result', ''), 3000)}\n\nConfidence claimed: {output.get('confidence')}\n"
            f"Needs verification: {output.get('needs_verification')}\n\n"
            + ("Accept it if it meets the expectation well enough to be useful; otherwise choose 'revise' with "
               "specific, actionable feedback." if allow_revision else
               "This is the final revision: accept it, and note remaining weaknesses in the feedback."))


REPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "highlights": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
        "caveats": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "next_steps": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
        "deliverable": {"type": "string",
                        "description": "The complete final document or answer for the owner, written out in full."},
    },
    "required": ["summary", "deliverable", "highlights", "caveats", "next_steps"],
}


def clip(text: str, limit: int) -> str:
    """Shorten long text for a prompt at a paragraph or sentence break, and say so plainly, so the
    model never mistakes our shortening for a colleague's mistake ("the draft was cut off")."""
    text = str(text or "")
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in ("\n\n", "\n", ". "):
        at = cut.rfind(sep)
        if at > limit * 0.6:
            cut = cut[:at + len(sep)].rstrip()
            break
    return cut + f"\n[... shortened here only to save space; the full text ({len(text)} characters) is complete]"


def report_prompt(instruction: str, results: list[dict]) -> str:
    # the last result is usually the checked, combined version: give it the most room
    body = "\n\n".join(f"{r['title']} (by {r['by']}, {r['status']}):\n"
                       f"{clip(r['result'], 3500 if i == len(results) - 1 else 1500)}" for i, r in enumerate(results))
    return (f"Write the final report to the owner for this instruction: \"{instruction}\"\n\nTeam results:\n{body}"
            "\n\nPut the complete final document in 'deliverable': combine the team's results into exactly what the "
            "owner asked for, written out in full so they can use it directly. The summary is 2-3 plain sentences. "
            "Be honest: mention anything unverified, failed or uncertain under caveats.")


# ---------------------------------------------------------------- the receptionist (filing the Inbox)
FILE_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "description": "The Library folder it belongs in: reuse an existing one if it "
                                                      "fits, otherwise a short new topic name (1-3 words)."},
        "title": {"type": "string", "description": "A clear file name for it (max 8 words), without the extension."},
        "summary": {"type": "string", "description": "2-3 plain sentences: what this file is and what's useful in it."},
        "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
    },
    "required": ["category", "title", "summary", "tags"],
}


def file_prompt(name: str, text: str, categories: list[str], owner: str = "") -> str:
    return (f"The owner dropped a file in the village Inbox: \"{name}\". Read the start of it and file it in the "
            f"Library.\nExisting Library folders: {', '.join(categories) or '(none yet)'}\n"
            + (f"About the owner: {owner}\n" if owner else "")
            + f"\nStart of the file:\n{text[:3500]}\n\nSummarise only what the file actually says.")


def summary_prompt(title: str, folder: str, text: str) -> str:
    return (f"Write a short summary of this file from the owner's {folder} folder, titled \"{title}\", so the "
            f"residents know what's in it. Only what the file actually says.\n\n{text[:3500]}")


# ---------------------------------------------------------------- solo research trips to the Library
TRIP_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "looking_for": {"type": "string", "description": "In one sentence, what you're going to look for."},
        "search_words": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4,
                         "description": "Short search terms (1-3 words each) to look up in the Library."},
    },
    "required": ["looking_for", "search_words"],
}

TRIP_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {"type": "string", "description": "2-3 sentences: what you learned from the files you read."},
        "ideas": {"type": "array", "maxItems": 2, "items": {"type": "object", "properties": {
            "title": {"type": "string"},
            "idea": {"type": "string", "description": "2-4 sentences: exactly what it is, who would buy it, the "
                                                      "price, how the village could make it."},
            "why": {"type": "string", "description": "Why it could work, pointing at what you read."},
            "source": {"type": "string", "description": "Which file(s) it came from."},
            "doable_now": {"type": "boolean", "description": "True if the village could make a first version "
                                                             "itself, as files, from what's in the Library."},
            "first_deliverable": {"type": "string", "description": "What the first file would be. Empty if none."},
        }, "required": ["title", "idea", "why", "source", "doable_now", "first_deliverable"]}},
        "question_for_owner": {"type": "string", "description": "One question for the owner, or empty."},
    },
    "required": ["findings", "ideas", "question_for_owner"],
}


def trip_plan_prompt(me: dict, focus_text: str, owner: str, known: str, shelves: str) -> str:
    return (f"You have some free time and go on a research trip to the village Library, where the owner keeps his "
            f"files. You are looking for ideas about: {focus_text}\n"
            + (f"About the owner: {owner}\n" if owner else "")
            + (f"Library shelves: {shelves}\n" if shelves else "")
            + (f"Ideas the village already has (look for something different):\n{known}\n" if known else "")
            + "Pick what to look for, from your own expertise.")


def trip_result_prompt(me: dict, looking_for: str, excerpts: str, owner_name: str, focus_text: str) -> str:
    return (f"In the Library you looked for: {looking_for}. These are the files you found (owner's files, "
            f"trustworthy as far as they go):\n\n{excerpts}\n\nWhat did you learn, and what ideas does it give you "
            f"for {owner_name} about {focus_text}? Base them on what you actually read and say which file. "
            "Mark an idea doable_now only if the village could make a first version itself, as files. If nothing "
            "useful was there, say so and give no ideas.")


# ---------------------------------------------------------------- the evening meeting
def meeting_report_prompt(me: dict, today: str) -> str:
    return (f"It's the evening meeting. June is collecting everyone's best idea of the day for the Overseer. "
            f"What you did and talked about today:\n{today or '(nothing much)'}\n\nTell June your single best idea "
            "from today in 2-3 sentences (what, who pays, first step), or say plainly that you don't have one.")


BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string", "description": "One sentence: the most important thing from today."},
        "conclusions": {"type": "array", "items": {"type": "string"}, "maxItems": 5,
                        "description": "What the day's ideas add up to: patterns, the strongest direction."},
        "decisions": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string", "description": "The idea's id, exactly as given."},
            "verdict": {"type": "string", "enum": ["forward", "turn_down"]},
            "score": {"type": "integer", "minimum": 1, "maximum": 5},
            "title": {"type": "string"},
            "notes_for_owner": {"type": "string"},
            "feedback_to_team": {"type": "string"},
            "plan_steps": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
            "owner_actions": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        }, "required": ["id", "verdict", "score", "title", "notes_for_owner", "feedback_to_team", "plan_steps",
                        "owner_actions"]}},
        "tomorrow": {"type": "string", "description": "What the residents should focus on tomorrow."},
    },
    "required": ["headline", "conclusions", "decisions", "tomorrow"],
}


def brief_prompt(day: int, items: list[dict], reports: str, past: str, focus: dict, owner_context: str,
                 answers: str) -> str:
    listing = "\n\n".join(f"[{q['id']}] {q['title']} (from {q['by']})\nIdea: {q['idea']}\nWhy: {q.get('why') or ''}"
                          + (f"\nPlan: {'; '.join(q['first_steps'])}" if q.get("first_steps") else "")
                          for q in items) or "(no ideas were agreed today)"
    f = focus or {}
    return _t(f, (f"End of day {day}. June has collected the residents' ideas for you. Go through ALL of them and "
                  "decide which are worth the owner's time. Forward only realistic, concrete ideas that fit what the "
                  "owner wants; turn down repeats and vague ones, with one helpful sentence for the team. Give one "
                  "decision per idea id. Then say what today's ideas add up to and what to focus on tomorrow.\n\n"
                  f"The owner's goal for the village: {f.get('topic', '')}\n"
                  + (f"What the owner is looking for: {f['brief']}\n" if f.get("brief") else "")
                  + (f"About the owner: {owner_context}\n" if owner_context else "")
                  + (f"What the owner has answered before:\n{answers}\n" if answers else "")
                  + (f"Earlier ideas and decisions:\n{past}\n" if past else "")
                  + f"\nWhat each resident told June tonight:\n{reports or '(no reports)'}\n\nToday's ideas:\n{listing}"))
