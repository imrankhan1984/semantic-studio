"""
================================================================================
FILE: backend/app/drafts.py
================================================================================

SUMMARY
    Three ways to start faster, each ending as a proposal the person decides
    on (start-faster 5, D-150): a spreadsheet's columns, a known modeling
    pattern, and texts an agent drafts from.

BASIC IDEA
    A draft made by a rule deserves the same care as one made by an agent:
    each line with its reason, its effect worked out, nothing made until
    accepted. So nothing here edits; it writes the changes of a proposal.

    A spreadsheet gives one class and an attribute per column, its type read
    from every value kept. What a sample cannot prove, that every record has
    a value, or that a list of values is closed, is said in the reason and
    never made a rule.

    A pattern is a shape many models need and most get wrong the first time:
    a part, a role, an event, a measurement, a link with details of its own.

    A source is a text the person adds to the project. An agent's change can
    quote it, and a quote that is not in it, word for word, is refused.

INPUTS / INPUT SOURCES
    - A table from tabular.py; a pattern's names; <project>/sources/*.txt|md.

EXPECTED OUTPUT
    - from_table(), from_pattern() -> a proposal; PATTERNS; the sources.
================================================================================
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import proposals, tabular
from .editing import CommandError, editing_service
from .projects import SOURCES_DIR, segment_error

COLUMNS_MAX = 45
SOURCE_BYTES = 2_000_000
SOURCES_MAX = 50
RETRIES = 6
SHOWN_VALUES = 6


class DraftError(ValueError):
    """A refusal in words (422)."""


def _exists(pid: str, name: str) -> bool:
    try:
        proposals._Names(editing_service, pid).find(name)
        return True
    except CommandError as exc:
        return "More than one" in str(exc)


def _name(value, what: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise DraftError(f"{what} is a name of 1 to 80 characters.")
    return " ".join(value.split())


# --- a spreadsheet ------------------------------------------------------------------


def _words(column: str) -> str:
    """order_total and OrderTotal as *order total*."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", re.sub(r"[_\-.\s]+", " ", column)).strip()
    return spaced if spaced.isupper() and len(spaced) <= 5 else spaced[:1].lower() + spaced[1:].lower()


def _column(table: tabular.Table, index: int) -> tuple[str, str]:
    """(value type, why) for one column, from every value kept."""
    values = [row[index] for row in table.rows]
    present = [v for v in values if v]
    seen = tabular.column_profile(table, index)
    if not present:
        return "text", "The column is empty, so its type is a guess."
    truth = {v.casefold() for v in present} <= {"true", "false"}
    kind, said = (
        ("yes or no", "true or false") if truth else ("whole number", "a whole number") if seen["wholeNumbers"]
        else ("number", "a number") if seen["numbers"] else ("date", "a date") if seen["dates"]
        else ("date and time", "a date and time") if seen["dateTimes"]
        else ("web address", "a web address") if all(re.match(r"https?://\S+$", v) for v in present) else ("text", "")
    )
    if kind == "whole number" and any(len(v) > 1 and v.startswith("0") for v in present):
        # 00412 is a code: as a number it would lose its zeros.
        kind, said = "text", "digits with leading zeros, so a code and not a number"
    why = f"All {len(present):,} values are {said}." if said and kind != "text" else f"The values are {said or 'text'}."
    if seen["empty"]:
        why += f" {seen['empty']:,} of {len(values):,} rows have none."
    different = sorted(set(present))
    if kind == "text" and len(different) <= SHOWN_VALUES and len(present) >= 5 * len(different):
        why += f" Only {len(different)} different: {', '.join(v[:30] for v in different)}. A closed list may suit it better."
    return kind, why


def from_table(pid: str, table: tabular.Table, filename: str, class_name) -> dict:
    name = _name(class_name, "The class")
    if not table.columns:
        raise DraftError("The file has no column.")
    if len(table.columns) > COLUMNS_MAX:
        raise DraftError(f"At most {COLUMNS_MAX} columns; this file has {len(table.columns)}.")
    known = _exists(pid, name)
    changes = [] if known else [{"do": "add_class", "name": name, "why": f"Each row of {filename[:80]} is one {name}."}]
    used: set = set()
    for index, column in enumerate(table.columns):
        kind, why = _column(table, index)
        label = _words(column) or f"column {index + 1}"
        if label.casefold() in used or _exists(pid, label):
            label = f"{name.lower()} {label}"
        used.add(label.casefold())
        changes.append({"do": "add_attribute", "name": label, "of": name, "value_type": kind, "why": f"Column {column}. {why}"[:2000]})
    kept = f" The first {len(table.rows):,} of {table.total:,} rows were read." if table.sample else ""
    reason = f"{table.total:,} rows and {len(table.columns)} columns.{kept} A column that names another thing may be better as a relationship."
    return _submitted(pid, "Your spreadsheet", f"{name} from {filename}"[:120], reason, changes, name)


def _submitted(pid: str, by: str, title: str, reason: str, changes: list, prefix: Optional[str] = None) -> dict:
    """The proposal; a column named as a standard term (*type*, *label*) is
    given the class's name before it, as a person would."""
    for _ in range(RETRIES):
        try:
            return proposals.submit(pid, by, title, reason, changes)
        except proposals.ProposalError as exc:
            at = re.search(r"Change (\d+) is refused", str(exc))
            change = changes[int(at.group(1)) - 1] if at else None
            if prefix is None or change is None or change["do"] != "add_attribute" or change["name"].startswith(prefix.lower() + " "):
                raise DraftError(str(exc)) from exc
            change["name"] = f"{prefix.lower()} {change['name']}"
    raise DraftError("Too many columns have names that cannot be used. Rename them in the file first.")


# --- patterns ---------------------------------------------------------------------------

# id -> what it is, when, an example, and its names with what each stands for.
PATTERNS: dict[str, dict] = {
    "part": {
        "name": "Part and whole", "when": "One thing is made of others.", "example": "An engine is part of a car.",
        "names": [("part", "The part", "Engine"), ("whole", "The whole", "Car")],
        "warns": "A part is not a kind: an engine is not a kind of car.",
    },
    "role": {
        "name": "Role", "when": "Somebody is something for a time, or for someone.", "example": "A person is a customer of a shop.",
        "names": [("player", "Who has the role", "Person"), ("role", "The role", "Customer"), ("context", "For whom, or where", "Shop")],
        "warns": "As a kind of person, a customer would be one for ever and for everyone.",
    },
    "event": {
        "name": "Event", "when": "Something happens at a time, with people or things.", "example": "A delivery of an order, on a date.",
        "names": [("event", "What happens", "Delivery"), ("subject", "What it happens to", "Order")],
        "warns": "A date put on the order cannot tell two deliveries of it apart.",
    },
    "measurement": {
        "name": "Measurement", "when": "A value is measured more than once, or its unit matters.", "example": "The temperature of a room, each hour.",
        "names": [("quantity", "What is measured", "Temperature"), ("subject", "Of what", "Room")],
        "warns": "A number alone does not say its unit or when it was true.",
    },
    "link": {
        "name": "Link with details", "when": "A relationship has facts of its own.", "example": "A person works for a company since a date.",
        "names": [("link", "The link, as a thing", "Employment"), ("from", "From", "Person"), ("to", "To", "Company")],
        "warns": "A relationship cannot hold a date; a thing in the middle can.",
    },
}


def from_pattern(pid: str, pattern, given) -> dict:
    if pattern not in PATTERNS:
        raise DraftError("Choose one of the patterns.")
    found = PATTERNS[pattern]
    given = given if isinstance(given, dict) else {}
    n = {key: _name(given.get(key), label) for key, label, _ in found["names"]}
    if len({v.casefold() for v in n.values()}) < len(n):
        raise DraftError("Give each part of the pattern a name of its own.")
    changes: list[dict] = []

    def thing(key: str, why: str) -> None:
        if not _exists(pid, n[key]):
            changes.append({"do": "add_class", "name": n[key], "why": why})

    def link(name: str, start: str, end: str, why: str) -> None:
        changes.append({"do": "add_relationship", "name": name, "from": start, "to": end, "why": why})

    def fact(name: str, of: str, kind: str, why: str) -> None:
        changes.append({"do": "add_attribute", "name": name, "of": of, "value_type": kind, "why": why})

    low = {k: v[:1].lower() + v[1:] for k, v in n.items()}
    if pattern == "part":
        thing("whole", "The whole.")
        thing("part", "The part.")
        link(f"is part of {low['whole']}", n["part"], n["whole"], "From the part to the whole.")
        link(f"has {low['part']}", n["whole"], n["part"], "The same link, from the whole.")
        changes.append({"do": "set_opposite", "term": f"has {low['part']}", "other": f"is part of {low['whole']}", "why": "Stating one then gives the other."})
    elif pattern == "role":
        thing("player", "Who has the role.")
        thing("context", "For whom, or where, the role holds.")
        thing("role", found["warns"])
        link(f"is {low['role']}", n["player"], n["role"], "Who has the role.")
        link(f"{low['role']} of", n["role"], n["context"], "For whom it holds.")
        fact(f"{low['role']} since", n["role"], "date", "A role begins.")
        fact(f"{low['role']} until", n["role"], "date", "And may end.")
    elif pattern == "event":
        thing("subject", "What it happens to.")
        thing("event", found["warns"])
        link(f"{low['event']} of", n["event"], n["subject"], "What it happened to.")
        fact(f"{low['event']} time", n["event"], "date and time", "When it happened.")
    elif pattern == "measurement":
        thing("subject", "What is measured.")
        n["m"] = f"{n['quantity']} measurement"
        changes.append({"do": "add_class", "name": n["m"], "why": found["warns"]})
        link(f"{low['quantity']} measured on", n["m"], n["subject"], "What was measured.")
        fact(f"{low['quantity']} value", n["m"], "number", "The number read.")
        fact(f"{low['quantity']} unit", n["m"], "text", "Without a unit the number means nothing. QUDT, in Vocabularies, names units.")
        fact(f"{low['quantity']} measured at", n["m"], "date and time", "When it was read.")
    else:
        thing("from", "One end.")
        thing("to", "The other end.")
        thing("link", found["warns"])
        link(f"{low['link']} of", n["link"], n["from"], f"Whose {low['link']} it is.")
        link(f"{low['link']} with", n["link"], n["to"], "The other end.")
        fact(f"{low['link']} since", n["link"], "date", "A detail the link holds.")
    return _submitted(pid, "A pattern", f"{found['name']}: {', '.join(n.values())}"[:120], f"{found['when']} {found['warns']}", changes)


# --- sources -------------------------------------------------------------------------------


def _folder(pid: str) -> Path:
    return editing_service.projects.folder(pid) / SOURCES_DIR


def _path(pid: str, name) -> Path:
    if not isinstance(name, str) or segment_error(name) or Path(name).suffix.lower() not in (".txt", ".md"):
        raise DraftError("A text is a .txt or .md file with an ordinary name.")
    return _folder(pid) / name


def sources(pid: str) -> list[dict]:
    root = _folder(pid)
    if not root.is_dir() or root.is_symlink():
        return []
    found = [p for p in sorted(root.iterdir()) if p.is_file() and not p.is_symlink() and p.suffix.lower() in (".txt", ".md")]
    return [{"name": p.name, "characters": p.stat().st_size} for p in found[:SOURCES_MAX] if not segment_error(p.name)]


def read_source(pid: str, name) -> str:
    path = _path(pid, name)
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file() or path.stat().st_size > SOURCE_BYTES:
        raise DraftError(f"There is no text named {str(name)[:80]} in this project.")
    return path.read_text(encoding="utf-8", errors="replace")


def add_source(pid: str, name, text) -> dict:
    path = _path(pid, name)
    if not isinstance(text, str) or not text.strip():
        raise DraftError("The text is empty.")
    if len(text.encode("utf-8")) > SOURCE_BYTES:
        raise DraftError("A text is at most 2 MB.")
    if path.exists():
        raise DraftError(f"There is a text named {name} already. Remove it first, or give this one another name.")
    if len(sources(pid)) >= SOURCES_MAX:
        raise DraftError(f"At most {SOURCES_MAX} texts.")
    if path.parent.is_symlink():
        raise DraftError("The sources folder is a link, so nothing is written there.")
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return {"name": name}


def remove_source(pid: str, name) -> None:
    read_source(pid, name)
    _path(pid, name).unlink()


def _plain(text: str) -> str:
    """The words alone: a line break, a curly quote or a long dash is no
    difference a reader would see."""
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("–", "-"), ("—", "-")):
        text = text.replace(a, b)
    return " ".join(text.split()).casefold()


def quoted(pid: str, name, quote: str) -> bool:
    return bool(_plain(quote)) and _plain(quote) in _plain(read_source(pid, name))
