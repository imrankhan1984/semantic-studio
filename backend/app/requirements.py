"""
================================================================================
FILE: backend/app/requirements.py
================================================================================

SUMMARY
    What a project's model is for, and the questions it must answer, each a
    test that passes or fails (requirements 5.1, D-147).

BASIC IDEA
    A model is done when it answers what it was made for. So before any class
    a person writes, in their own words, its purpose, its scope, who it is
    for, and its questions. A question is linked to a saved query and says
    what a right answer is: any answer, no answer (*which orders have no
    customer?*), or the answer it gives today, kept to be compared with.

    A question with no query is not a failure: it is work not done yet, and
    is said so.

    The other way round is asked too: which of the model's own terms no
    question uses. They may be right to be there; they are the first place
    to look when a model has grown past its purpose.

INPUTS / INPUT SOURCES
    - <project folder>/requirements.json, written only here.
    - The project's saved queries, and its files as they stand.

EXPECTED OUTPUT
    - read(), write(), results(), keep_answer(), add_question(). A plain file
      in the project, so it goes with an export, a copy and Git.
================================================================================
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Optional

from rdflib import URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from . import checks, imports as imports_mod, sparql_exec
from .graph_builder import labeler
from .projects import REQUIREMENTS

FIELDS = ("purpose", "scope", "outOfScope", "audience")
FIELD_MAX = 4_000
QUESTION_MAX = 300
QUESTIONS_MAX = 100
ROWS_KEPT = 200
UNUSED_SHOWN = 50
DIFFERENCES_SHOWN = 5
FILE_MAX = 4_000_000
ANSWER, NONE, SAME = "answer", "none", "same"
EXPECTS = (ANSWER, NONE, SAME)
QUESTION_ID = re.compile(r"cq-[0-9a-f]{12}")
QUERY_ID = re.compile(r"q-[0-9a-f]{12}")
PASS, FAIL, NOT_YET = "pass", "fail", "notYet"
_lock = threading.RLock()


class RequirementsError(ValueError):
    """A refusal in words (422)."""


class Moved(Exception):
    """Saved over a version that is no longer the last (409)."""


def _path(projects, pid: str) -> Path:
    return projects.folder(pid) / REQUIREMENTS


def _rows(value: Any) -> list:
    if not isinstance(value, list):
        return []
    return [[str(r[0]), str(r[1])] for r in value[:ROWS_KEPT] if isinstance(r, list) and len(r) == 2]


def _question(value: Any) -> Optional[dict]:
    if not isinstance(value, dict) or not isinstance(value.get("text"), str) or not value["text"].strip():
        return None
    qid, query = value.get("id"), value.get("query")
    expect = value.get("expect") if value.get("expect") in EXPECTS else ANSWER
    return {
        "id": qid if isinstance(qid, str) and QUESTION_ID.fullmatch(qid) else f"cq-{secrets.token_hex(6)}",
        "text": " ".join(value["text"].split())[:QUESTION_MAX],
        "query": query if isinstance(query, str) and QUERY_ID.fullmatch(query) else None,
        "expect": expect, "rows": _rows(value.get("rows")) if expect == SAME else [],
    }


def read(projects, pid: str) -> dict:
    """The requirements, empty when there are none or the file is not ours to
    make sense of: a hand edit gone wrong never stops a project opening."""
    path, found = _path(projects, pid), {}
    try:
        if not path.is_symlink() and path.stat().st_size <= FILE_MAX:
            found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    found = found if isinstance(found, dict) else {}
    version = found.get("version")
    listed = found.get("questions")
    return {
        **{f: found[f][:FIELD_MAX] if isinstance(found.get(f), str) else "" for f in FIELDS},
        "questions": [q for q in map(_question, listed[:QUESTIONS_MAX]) if q] if isinstance(listed, list) else [],
        "version": version if isinstance(version, int) and not isinstance(version, bool) else 0,
    }


def _store(projects, pid: str, data: dict) -> dict:
    data = {**data, "version": data["version"] + 1}
    path = _path(projects, pid)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return data


def write(projects, pid: str, given: dict) -> dict:
    """The whole page saved. What a question expects as its kept answer is
    never taken from the page: keep_answer writes it."""
    with _lock:
        held = read(projects, pid)
        if given.get("version") != held["version"]:
            raise Moved("The requirements were changed elsewhere, perhaps by an accepted proposal. Read them again.")
        for field in FIELDS:
            value = given.get(field, "")
            if not isinstance(value, str) or len(value) > FIELD_MAX:
                raise RequirementsError(f"A part of the requirements is at most {FIELD_MAX:,} characters.")
        listed = given.get("questions")
        if not isinstance(listed, list) or len(listed) > QUESTIONS_MAX:
            raise RequirementsError(f"At most {QUESTIONS_MAX} questions.")
        kept = {q["id"]: q for q in held["questions"]}
        questions = []
        for item in listed:
            if isinstance(item, dict) and isinstance(item.get("text"), str) and len(item["text"]) > QUESTION_MAX:
                raise RequirementsError(f"A question is at most {QUESTION_MAX} characters.")
            question = _question(item)
            if question is None:
                raise RequirementsError("A question needs its words.")
            before = kept.get(question["id"])
            same_query = before is not None and before["query"] == question["query"]
            if question["expect"] == SAME:
                if not same_query or before["expect"] != SAME:
                    raise RequirementsError("Keep today's answer with its button, once the question has its query.")
                question["rows"] = before["rows"]
            questions.append(question)
        if len({q["id"] for q in questions}) != len(questions):
            raise RequirementsError("Two questions have one id.")
        return _store(projects, pid, {
            **{f: given.get(f, "").strip() for f in FIELDS}, "questions": questions, "version": held["version"],
        })


# --- running them --------------------------------------------------------------------


def _said(cell: Optional[dict]) -> str:
    return "" if cell is None else str(cell.get("label") or cell["value"])


def _row(cells: list) -> list:
    """[what is compared, what is read]. A blank node has no name of its own
    that outlives a query, so it is compared as *something*."""
    exact = [None if c is None else ("bnode",) if c["type"] == "bnode" else (c["type"], c["value"], c.get("lang"), c.get("datatype")) for c in cells]
    return [json.dumps(exact, ensure_ascii=False), " · ".join(_said(c) for c in cells)]


def _ask(ontology, graph, text: str, timeout: float) -> dict:
    """{"rows", "total"} or {"yes"}; QueryError and its kin as they come."""
    if sparql_exec.asks_a_service(text):
        raise sparql_exec.QueryError(checks.QUESTION_SERVICE)
    result = sparql_exec.execute_query(
        graph, text, max_rows=ROWS_KEPT, timeout=timeout, key=f"requirements:{ontology.id}", reading=ontology.reading,
        count_all=True,
    )
    if result["form"] == "ASK":
        return {"yes": result["answer"], "rows": [], "total": int(result["answer"])}
    if result.get("turtle"):
        return {"rows": [], "total": result["rowCount"]}
    return {"rows": sorted(_row(r) for r in result["rows"]), "total": result["total"]}


def _listed(rows: list) -> str:
    shown = ", ".join(r[1] for r in rows[:DIFFERENCES_SHOWN])
    return shown + (f" and {len(rows) - DIFFERENCES_SHOWN} more" if len(rows) > DIFFERENCES_SHOWN else "")


def _judged(question: dict, found: dict) -> tuple[str, str]:
    total, yes = found["total"], found.get("yes")
    count = f"{total:,} answer{'' if total == 1 else 's'}"
    if question["expect"] == NONE:
        if yes is not None:
            return (FAIL, "Answered yes; it should be no.") if yes else (PASS, "Answered no, as it should be.")
        return (PASS, "No answer, as it should be.") if not total else (FAIL, f"{count}; there should be none: {_listed(found['rows'])}.")
    if question["expect"] == SAME:
        if yes is not None:
            wanted = bool(question["rows"])
            word = "yes" if yes else "no"
            return (PASS, f"Answered {word}, as before.") if yes == wanted else (FAIL, f"Answered {word}; it used to be the other way.")
        old, new = {r[0] for r in question["rows"]}, {r[0] for r in found["rows"]}
        gone = [r for r in question["rows"] if r[0] not in new]
        more = [r for r in found["rows"] if r[0] not in old]
        if not gone and not more and total == len(question["rows"]):
            return PASS, f"The same {count} as before."
        parts = ([f"missing: {_listed(gone)}"] if gone else []) + ([f"new: {_listed(more)}"] if more else [])
        return FAIL, "The answer has changed" + (f"; {'; '.join(parts)}." if parts else ".")
    if yes is not None:
        return (PASS, "Answered yes.") if yes else (FAIL, "Answered no.")
    return (PASS, f"{count}: {_listed(found['rows'])}." if found["rows"] else f"{count}.") if total else (FAIL, "No answer.")


def _named_in(node: Any, found: set, depth: int = 0) -> None:
    """Every address a parsed query names, property paths included."""
    if depth > 200:
        return
    if isinstance(node, URIRef):
        found.add(node)
    elif isinstance(node, dict):
        for value in node.values():
            _named_in(value, found, depth + 1)
    elif isinstance(node, (list, tuple, set, frozenset)):
        for value in node:
            _named_in(value, found, depth + 1)
    else:
        for part in ("args", "arg", "path"):
            if hasattr(node, part):
                _named_in(getattr(node, part), found, depth + 1)


def results(service, pid: str) -> dict:
    """Each question asked of the model as it stands, and the terms none of
    them uses. NotOpen goes to the caller."""
    primary = service.primary(pid).ontology
    revision = service.project_revision(pid)
    held = read(service.projects, pid)
    saved = {q["id"]: q for q in service.projects.queries(pid).list()}
    graph = imports_mod.view_graph(primary, False)
    ends = time.perf_counter() + checks.QUESTIONS_SECONDS
    out, used, asked = [], set(), 0
    for question in held["questions"]:
        query = saved.get(question["query"] or "")
        item = {k: question[k] for k in ("id", "text", "expect", "query")}
        if query is None:
            out.append({**item, "query": None, "verdict": NOT_YET, "says": "No query yet, so nothing can be asked."})
            continue
        left = ends - time.perf_counter()
        try:
            if left <= 0:
                raise sparql_exec.QueryError(checks.QUESTION_NOT_REACHED)
            _named_in(sparql_exec._gate(query["sparql"], sparql_exec.READ_FORMS)[0].algebra, used)
            asked += 1
            verdict, says = _judged(question, _ask(primary, graph, query["sparql"], min(checks.TIMEOUT_SECONDS, left)))
        except sparql_exec.QueryTimeout:
            verdict, says = FAIL, checks.QUESTION_TIMEOUT
        except (sparql_exec.QueryError, sparql_exec.QueryBusy) as exc:
            verdict, says = FAIL, str(exc)
        out.append({**item, "verdict": verdict, "says": says})
    unused = _unused(service, pid, used) if asked else {"terms": [], "total": 0}
    counts = {v: sum(q["verdict"] == v for q in out) for v in (PASS, FAIL, NOT_YET)}
    return {"questions": out, "counts": counts, "unused": unused, "revision": revision}


def _unused(service, pid: str, used: set) -> dict:
    primary = service.primary(pid)
    rule = checks.own_rule(primary.graph, service.projects.manifest(pid))
    whole = imports_mod.view_graph(primary.ontology, False)
    kinds = (OWL.Class, RDFS.Class, OWL.ObjectProperty, OWL.DatatypeProperty, SKOS.Concept)
    with primary.ontology.reading():
        own = {s for d in service.model_docs(pid) for k in kinds for s in d.graph.subjects(RDF.type, k) if checks.is_own(s, rule)}
        left = own - used
        name = labeler(whole, primary.ontology.label_langs(None))
        named = sorted(({"iri": str(i), "name": name(i)} for i in left), key=lambda t: t["name"].casefold())
    return {"terms": named[:UNUSED_SHOWN], "total": len(named), "of": len(own)}


# --- changes that are not the page's own save ---------------------------------------------


def keep_answer(service, pid: str, question_id: str) -> dict:
    """Today's answer becomes the one expected from now on."""
    primary = service.primary(pid).ontology
    with _lock:
        held = read(service.projects, pid)
        question = next((q for q in held["questions"] if q["id"] == question_id), None)
        if question is None:
            raise RequirementsError("That question is no longer there.")
        query = service.projects.queries(pid).get(question["query"] or "")
        if query is None:
            raise RequirementsError("Give the question its query first.")
        try:
            found = _ask(primary, imports_mod.view_graph(primary, False), query["sparql"], checks.TIMEOUT_SECONDS)
        except sparql_exec.QueryTimeout as exc:
            raise RequirementsError(checks.QUESTION_TIMEOUT) from exc
        except (sparql_exec.QueryError, sparql_exec.QueryBusy) as exc:
            raise RequirementsError(str(exc)) from exc
        if "yes" not in found and not found["total"]:
            raise RequirementsError("There is no answer today to keep. If that is right, choose “There is no answer”.")
        if found["total"] > ROWS_KEPT:
            raise RequirementsError(f"An answer of at most {ROWS_KEPT} rows can be kept; this one has {found['total']:,}.")
        if "yes" not in found and found["total"] != len(found["rows"]):
            raise RequirementsError("Only the answer of a SELECT or an ASK query can be kept.")
        question.update(expect=SAME, rows=[["yes", "yes"]] if found.get("yes") else found["rows"])
        return _store(service.projects, pid, held)


def add_question(service, pid: str, text: str, sparql: Optional[str], expect: str):
    """A question with its query, for an accepted proposal. Returns what
    takes both away again."""
    primary = service.primary(pid).ontology
    if sparql is not None:
        if sparql_exec.asks_a_service(sparql):
            raise sparql_exec.QueryError(checks.QUESTION_SERVICE)
    store = service.projects.queries(pid)
    with _lock:
        held = read(service.projects, pid)
        if len(held["questions"]) >= QUESTIONS_MAX:
            raise RequirementsError(f"At most {QUESTIONS_MAX} questions.")
        if any(q["text"].casefold() == text.casefold() for q in held["questions"]):
            raise RequirementsError("That question is there already.")
        saved = store.save(
            name=text, ontology_id=primary.id, ontology_name=primary.name, state=None, sparql=sparql, mode="text",
        ) if sparql is not None else None
        question = {
            "id": f"cq-{secrets.token_hex(6)}", "text": text, "query": saved["id"] if saved else None, "expect": expect, "rows": [],
        }
        held["questions"].append(question)
        _store(service.projects, pid, held)

    def undo() -> None:
        with _lock:
            now = read(service.projects, pid)
            now["questions"] = [q for q in now["questions"] if q["id"] != question["id"]]
            _store(service.projects, pid, now)
            if saved is not None:
                store.delete(saved["id"])

    return undo
