"""The four type packs and the two modules of PROJECT_CHANNELS_RFC §5.7 as loaded mappings, for the domain tests of
composition, registries, views and the fold. They mirror the RFC's tables; the shipped `template.yaml` and
`module.yaml` files (a later slice) are not read here. Every name in them is an abstract placeholder."""
from typing import Any, Dict, Mapping, Tuple

from src.domain.project_composition import ModuleAttachment, compose_template, parse_module_spec, parse_type_pack
from src.domain.project_template import ProjectTemplate

GOAL: Dict[str, Any] = {
    "type": "goal",
    "max_chars": 12000,
    "notes_folder": "notes",
    "status_values": ["active", "paused", "reached", "dropped"],
    "close_statuses": ["reached", "dropped"],
    "log_tags": ["progress", "milestone", "risk", "waiting", "lesson"],
    "sections": [
        {"heading": "Milestones", "class": "itemised", "id_prefix": "MS", "max_items": 20,
         "fields": ["milestone", "target:date", "status"]},
        {"heading": "Progress", "class": "regenerated"},
        {"heading": "Risks", "class": "itemised", "id_prefix": "RK", "max_items": 7},
        {"heading": "Waiting for", "class": "itemised", "id_prefix": "WF", "max_items": 15,
         "fields": ["who", "what", "since:date", "next_check:date"]},
        {"heading": "Parked", "class": "itemised", "id_prefix": "PK", "max_items": 3},
        {"heading": "Lessons", "class": "itemised", "id_prefix": "LS", "max_items": 15},
        {"heading": "Notes", "class": "itemised", "id_prefix": "N", "max_items": 25, "fields": ["subject", "note"]},
        {"heading": "Agenda", "class": "itemised", "id_prefix": "AG", "max_items": 5,
         "fields": ["move!", "trigger!", "since:date!"]},
    ],
    "catalogues": {"materials": "MA"},
    "start_modules": [{"name": "catalogue", "params": {"kind": "materials", "fields": ["ref", "use"]}}],
}

WORK: Dict[str, Any] = {
    "type": "work",
    "max_chars": 16000,
    "has_due": False,
    "status_values": ["active", "paused", "done"],
    "log_tags": ["draft", "revision", "canon", "thread", "contradiction"],
    "sections": [
        {"heading": "Voice and rules", "class": "owner_only"},
        {"heading": "Canon", "class": "itemised", "id_prefix": "C", "max_items": 60, "fields": ["fact", "established"]},
        {"heading": "Outline", "class": "itemised", "id_prefix": "PT", "max_items": 60,
         "fields": ["unit", "stage:draft|revision|done"]},
        {"heading": "Open threads", "class": "itemised", "id_prefix": "TH", "max_items": 30,
         "fields": ["thread", "introduced", "resolution", "status"]},
    ],
    "catalogues": {"characters": "CH", "places": "PL", "terms": "GL"},
}

AREA: Dict[str, Any] = {
    "type": "area",
    "max_chars": 12000,
    "brief_heading": "Standard",
    "notes_folder": "topics",
    "status_values": ["active", "dormant", "closed"],
    "close_statuses": ["closed"],
    "log_tags": ["note", "check", "idea", "spawn"],
    "sections": [
        {"heading": "Topics", "class": "itemised", "id_prefix": "T", "max_items": 40, "fields": ["topic", "note"]},
        {"heading": "Recurring checks", "class": "itemised", "id_prefix": "RC", "max_items": 20,
         "fields": ["what", "cadence:cadence!", "last_done:date"]},
        {"heading": "Ideas", "class": "itemised", "id_prefix": "ID", "max_items": 3},
        {"heading": "Spawned goals", "class": "itemised", "id_prefix": "SG", "max_items": 20},
        {"heading": "Agenda", "class": "itemised", "id_prefix": "AG", "max_items": 5,
         "fields": ["move!", "trigger!", "since:date!"]},
    ],
    "catalogues": {"glossary": "GL", "materials": "MA"},
    "retired_catalogues": {"sources": "SR"},
    "start_modules": [{"name": "catalogue", "params": {"kind": "materials", "fields": ["ref", "use"]}}],
}

CASE: Dict[str, Any] = {
    "type": "case",
    "max_chars": 14000,
    "status_values": ["open", "waiting", "resolved"],
    "log_tags": ["event", "deadline", "issue", "waiting", "status", "contradiction"],
    "sections": [
        {"heading": "Current status", "class": "regenerated"},
        {"heading": "Deadlines", "class": "itemised", "id_prefix": "DL", "max_items": 30,
         "fields": ["date:date", "what", "source", "consequence", "status"]},
        {"heading": "Issues", "class": "itemised", "id_prefix": "IS", "max_items": 20},
        {"heading": "Waiting for", "class": "itemised", "id_prefix": "WF", "max_items": 15},
        {"heading": "Missing documents", "class": "itemised", "id_prefix": "MD", "max_items": 20},
        {"heading": "Gaps", "class": "regenerated", "view": "gaps"},
    ],
    "ledgers": [{"path": "chronology.md", "id_prefix": "EV", "role": "chronology",
                 "fields": ["event_date:date", "entry_date:date", "event", "source",
                            "provenance:owner|document|member|inferred", "significance"]}],
    "catalogues": {"parties": "PA", "documents": "DC"},
}

CATALOGUE: Dict[str, Any] = {
    "name": "catalogue",
    "parameters": [{"name": "kind", "required": True}, {"name": "fields", "list": True}, {"name": "prefix"}],
    "ledgers": [{"path": "{kind}.md", "id_prefix": "{prefix}", "role": "catalogue",
                 "fields": ["name", "aliases", "{fields}", "description", "status:active|inactive|merged",
                            "first_seen:date", "last_updated:date", "provenance"]}],
}

LEARNING: Dict[str, Any] = {
    "name": "learning",
    "brings_due": True,
    "settings": {"review_window_days": 2, "leech_lapses": 4},
    "sections": [{"heading": "Recurring mistakes", "class": "regenerated", "view": "recurring_mistakes"}],
    "ledgers": [
        {"path": "review.md", "id_prefix": "Q", "role": "review",
         "fields": ["item", "key_idea", "topic", "box:int", "due:date", "last_reviewed:date",
                    "last_result:pass|partial|fail", "lapses:int"]},
        {"path": "mistakes.md", "id_prefix": "M", "role": "mistakes",
         "fields": ["date:date", "ref", "topic", "cause:concept|method|careless|misread|time", "what", "why",
                    "correct_approach", "prevention_rule", "times_seen:int", "status:open|fixed"]},
    ],
}

MODULES: Dict[str, Dict[str, Any]] = {"catalogue": CATALOGUE, "learning": LEARNING}


def compose(pack: Mapping[str, Any], *modules: Tuple[str, Mapping[str, Any]]) -> ProjectTemplate:
    """A template composed from a pack mapping and (module name, params) pairs, as the composition layer will."""
    return compose_template("demo-project", parse_type_pack(pack),
                            [ModuleAttachment(parse_module_spec(MODULES[name]), dict(params)) for name, params in modules])


# Goal with a catalogue of characters (one own field, `role`) and Learning: every registry role but the chronology.
GOAL_TEMPLATE = compose(GOAL, ("catalogue", {"kind": "characters", "fields": ("role",)}), ("learning", {}))
AREA_TEMPLATE = compose(AREA, ("catalogue", {"kind": "sources"}))
CASE_TEMPLATE = compose(CASE)
WORK_TEMPLATE = compose(WORK)


def character(number: int, name: str, aliases: str = "-", status: str = "active") -> str:
    """A line of the characters catalogue of GOAL_TEMPLATE."""
    return f"CH{number} · {name} · {aliases} · lead · - · {status} · 2026-11-01 · - · owner"


def review(number: int, item: str, box: str = "1", due: str = "2026-11-02", reviewed: str = "-", result: str = "-",
           lapses: str = "0") -> str:
    """A line of Learning's review file."""
    return f"Q{number} · {item} · - · - · {box} · {due} · {reviewed} · {result} · {lapses}"


def mistake(number: int, what: str, times: str = "1", status: str = "open") -> str:
    """A line of Learning's mistakes file."""
    return f"M{number} · 2026-11-01 · - · - · method · {what} · - · - · Rule one · {times} · {status}"


def event(number: int, day: str, text: str, provenance: str = "owner") -> str:
    """A row of Case's chronology."""
    return f"EV{number} · {day} · {day} · {text} · - · {provenance} · -"
