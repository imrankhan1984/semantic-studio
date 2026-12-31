"""
================================================================================
FILE: backend/app/review.py
================================================================================

SUMMARY
    *Review my model* (model-review 5.1, D-144): one run that answers four
    questions about a project. Is it consistent? Does it answer its
    questions? Is it well designed? Is its data valid?

BASIC IDEA
    Nothing here judges a model itself. The reasoner (reasoning.py with
    contradictions.py), the saved queries and the design checks (checks.py)
    and the shapes (shacl.py) each answer as they do on their own pages; this
    module runs them in turn, gives each a verdict, and lists what to fix
    first. The same answer goes to a person's Review button and to an agent.

    A verdict never says more than was looked at. The reasoner does not find
    every contradiction, so the best answer to the first question is *no
    contradiction found*, with what was left out beside it; and a question
    with nothing to look at (no saved query, no shape) is *not yet*, never
    *passed*.

    One part that cannot run says so in its own verdict and the others still
    answer: a review with three answers is worth more than an error.

INPUTS / INPUT SOURCES
    - editing_service, for the open project: reason, validate and the files
      read together; the project's manifest and saved queries.

EXPECTED OUTPUT
    - run(pid, imports) -> {overall, sentence, parts: [{id, verdict,
      sentence, notes, total, findings}], first, revision, generation,
      imports, ranMs}. Reads; writes nothing.
    - checks_report(ontology) -> the design checks' answer for one document,
      shared with GET /api/ontologies/{id}/checks.
================================================================================
"""

from __future__ import annotations

import time
from typing import Optional

from . import checks, reasoning, requirements, settings
from .editing import NotOpen, editing_service
from .projects import split_document_id
from .sparql_exec import QueryError
from .store import ParseError

# What a part lists, and what *Fix first* does.
FINDINGS = 50
FIRST = 5

FAIL, LOOK, PASS, NOT_YET = "fail", "look", "pass", "notYet"

NOT_ALL = (
    "The reasoner finds the common contradictions, not every one OWL can express."
)
SKIPPED_STAND_INS = "Some “at least one” rules were not tried: the model is large."
NO_QUESTIONS = "No questions yet. Write what the model must answer on the Requirements page, and the review asks it."
NO_SHAPES = "No rules for data yet. Add them on the Shapes tab."


def _s(n: int, one: str, many: Optional[str] = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def checks_report(ontology, service=None) -> dict:
    """One document's design checks; a project's read all its files together
    (multi-file-projects 5.3 item 6). Raises UnknownProject."""
    service = service or editing_service
    split = split_document_id(ontology.id)
    project = inferred = questions = whole = None
    kind = "model"
    if split is not None:
        project = service.projects.manifest(split[0])
        try:
            whole = service.whole_for_checks(split[0], split[1])
        except NotOpen:
            whole = None
        kind = whole["kind"] if whole is not None else ("shapes" if split[1] == "shapes" else "model")
        if kind == "model":
            # The project's saved queries are its competency questions
            # (5.8), each run by the report: they are saved on the project's
            # first ontology file, as they always were on model.ttl.
            primary = whole["primary"] if whole is not None else ontology.id
            questions = [q for q in service.projects.queries(split[0]).list() if q.get("ontologyId") == primary]
            inferred = _current_inferred(split[0], service)
    return checks.run(
        ontology, project=project, doc=kind, namespace=settings.namespace(),
        inferred=inferred, questions=questions, whole=whole,
    )


def _current_inferred(pid: str, service) -> Optional[list]:
    """The types the project's last reasoning run concluded, while that run
    is current for the model as it stands (with the imports view it ran on),
    for hints H2 and H3; None when there is no such run. Reasoning keeps its
    last result per open project (reasoning.service), never on disk."""
    for imports in (False, True):
        try:
            outcome = service.current_inferred(pid, imports)
        except NotOpen:
            # A result outlives no project: a closed one has none to read.
            return None
        if outcome is not None:
            return [(str(s), str(o)) for s, _, o in outcome.inferred_members()]
    return None


def _part(pid: str, verdict: str, sentence: str, findings: list, total: Optional[int] = None, notes=()) -> dict:
    return {
        "id": pid, "verdict": verdict, "sentence": sentence, "notes": [n for n in notes if n],
        "total": len(findings) if total is None else total, "findings": findings[:FINDINGS],
    }


def _consistent(result: dict, stood_in: bool) -> dict:
    if result["status"] != "done":
        return _part("consistent", NOT_YET, result["sentence"] or "The reasoner did not finish.", [])
    findings = [{"iri": p["subject"], "sentence": p["sentence"], "from": "reasoning"} for p in result["problems"]]
    if findings:
        return _part("consistent", FAIL, f"{_s(len(findings), 'contradiction')} found.", findings)
    unused = (result.get("unused") or {}).get("total", 0)
    notes = [
        NOT_ALL,
        f"Reasoning draws no new facts from {_s(unused, 'rule')}; the Reason panel lists them." if unused else None,
        None if stood_in else SKIPPED_STAND_INS,
    ]
    return _part("consistent", PASS, "No contradiction found.", [], notes=notes)


def _answers(questions: Optional[list]) -> dict:
    if not questions:
        return _part("questions", NOT_YET, NO_QUESTIONS, [])
    findings = []
    for q in questions:
        if q.get("error"):
            findings.append({"iri": None, "sentence": f"“{q['name']}”: {q['error']}", "query": q["id"], "from": "questions"})
        elif not q.get("total"):
            said = "is answered no." if "answer" in q else "has no answer."
            findings.append({"iri": None, "sentence": f"“{q['name']}” {said}", "query": q["id"], "from": "questions"})
    n = len(questions)
    if findings:
        sentence = f"{len(findings)} of {_s(n, 'question')} {'has' if len(findings) == 1 else 'have'} no answer."
        return _part("questions", FAIL, sentence, findings)
    return _part("questions", PASS, f"{'The question is' if n == 1 else f'All {n} questions are'} answered.", [])


def _asked(result: dict) -> dict:
    """The Requirements page's questions (requirements 5.4): each against
    what a right answer is, so *none* can be the right one."""
    counts, total = result["counts"], len(result["questions"])
    findings = [
        {"iri": None, "sentence": f"“{q['text']}”: {q['says']}", "query": q["query"], "from": "requirements"}
        for verdict in (FAIL, NOT_YET) for q in result["questions"] if q["verdict"] == verdict
    ]
    waiting = f"{counts[NOT_YET]} of {_s(total, 'question')} {'has' if counts[NOT_YET] == 1 else 'have'} no query yet."
    if counts[FAIL]:
        sentence = f"{counts[FAIL]} of {_s(total, 'question')} {'is' if counts[FAIL] == 1 else 'are'} not answered as {'it' if counts[FAIL] == 1 else 'they'} should be."
        return _part("questions", FAIL, sentence, findings, notes=[waiting if counts[NOT_YET] else None])
    if counts[NOT_YET]:
        return _part("questions", NOT_YET, waiting, findings)
    said = "The question is" if total == 1 else f"All {total} questions are"
    return _part("questions", PASS, f"{said} answered as {'it' if total == 1 else 'they'} should be.", [])


def _designed(report: dict) -> dict:
    if report.get("overCap"):
        cap = report["overCap"]
        return _part("design", NOT_YET, (
            f"Too large for the design checks: {cap['statements']:,} statements, and they read at most {cap['cap']:,}."
        ), [])
    if report["empty"]:
        return _part("design", NOT_YET, report["emptySentence"], [])
    counts = {"Problem": 0, "Worth a look": 0, "Hint": 0}
    findings: dict = {"Problem": [], "Worth a look": []}
    notes = []
    for group in report["groups"]:
        counts[group["level"]] += group["total"]
        if group.get("error"):
            notes.append(f"{group['heading']}: {group['error']}")
        for f in group["findings"]:
            level = f.get("level", group["level"])
            if level in findings:
                findings[level].append({**f, "check": group["id"], "heading": group["heading"], "from": "checks"})
    aside = sum(len(g.get("aside", [])) for g in report["groups"])
    if aside:
        notes.append(f"{_s(aside, 'finding')} set aside, with your reasons, on the Checks page.")
    if counts["Hint"]:
        notes.append(f"{_s(counts['Hint'], 'hint')} on the Checks page.")
    problems, look = counts["Problem"], counts["Worth a look"]
    if problems:
        sentence = _s(problems, "problem") + (f", and {look:,} worth a look." if look else ".")
        verdict = FAIL
    elif look:
        sentence, verdict = f"No problem; {look:,} worth a look.", LOOK
    else:
        sentence, verdict = "No problem found.", PASS
    return _part("design", verdict, sentence, findings["Problem"] + findings["Worth a look"], problems + look, notes)


def _valid(result: dict) -> dict:
    if result["stopped"]:
        return _part("data", NOT_YET, "Validation took too long and was stopped.", [])
    if not result["shapeCount"]:
        return _part("data", NOT_YET, NO_SHAPES, [])
    states = [p["state"] for p in result["shapes"]]
    findings = []
    for state in ("error", "fails", "warnings"):
        for panel in result["shapes"]:
            if panel["state"] != state:
                continue
            if state == "error":
                findings.append({
                    "iri": None, "sentence": f"“{panel['name']}” could not be checked: {panel['error']}", "from": "shapes",
                })
            findings += [
                {"iri": p["focus"], "sentence": p["sentence"], "from": "shapes"} for p in panel["problems"]
            ]
    problems = sum(p["problemCount"] for p in result["shapes"] if "problemCount" in p)
    warnings = sum(p["warningCount"] for p in result["shapes"] if "warningCount" in p)
    if problems or "error" in states:
        sentence = f"{_s(problems, 'value')} {'breaks' if problems == 1 else 'break'} a rule." if problems else "A rule could not be checked."
        return _part("data", FAIL, sentence, findings, max(problems + warnings, len(findings)))
    if warnings:
        return _part("data", LOOK, f"No rule is broken; {_s(warnings, 'warning')}.", findings, max(warnings, len(findings)))
    if all(s == "nothing" for s in states):
        return _part("data", NOT_YET, "There are rules, but no data for them yet.", [])
    return _part("data", PASS, "Every rule holds.", [])


def run(pid: str, imports: bool = False, service=None) -> dict:
    """The review of an open project. NotOpen and AlreadyRunning go to the
    caller, as they do for Reason and Validate. `service` is another
    EditingService when the project is a copy (proposals.py)."""
    service = service or editing_service
    started = time.perf_counter()
    primary = service.primary(pid).ontology
    # First: what every part below is about. A change made meanwhile makes
    # the answer stale, never wrong.
    revision = service.project_revision(pid)
    shapes_revision = service.shapes_revision(pid, service.shapes_docs(pid))
    generation = service.snapshots.generation(pid)
    result = service.reason(pid, False, imports)
    outcome = reasoning.service.result(pid)
    parts = [_consistent(result, outcome.all_stood_in if outcome is not None else True)]
    try:
        report = checks_report(primary, service)
        asked = requirements.results(service, pid) if requirements.read(service.projects, pid)["questions"] else None
        answers = _asked(asked) if asked is not None else _answers((report.get("aids") or {}).get("questions"))
        parts += [answers, _designed(report)]
        if report.get("overCap") and asked is None:
            parts[1] = _part("questions", NOT_YET, "Not run: the model is too large for the checks.", [])
    except (QueryError, ParseError) as exc:
        parts += [_part("questions", NOT_YET, str(exc), []), _part("design", NOT_YET, str(exc), [])]
    parts.append(_valid(service.validate(pid)))
    # A contradiction makes every other answer doubtful, and a broken rule or
    # an unanswered question matters more than a design habit.
    by = {p["id"]: p for p in parts}
    first = [
        f for part in ("consistent", "data", "questions", "design") if by[part]["verdict"] == FAIL
        for f in by[part]["findings"] if part != "design" or f.get("level", "Problem") == "Problem"
    ][:FIRST]
    failed = sum(p["verdict"] == FAIL for p in parts)
    not_yet = sum(p["verdict"] == NOT_YET for p in parts)
    if failed:
        overall, sentence = FAIL, f"Not ready: {'one answer' if failed == 1 else f'{failed} answers'} of 4 need{'s' if failed == 1 else ''} work."
    elif not_yet:
        overall, sentence = LOOK, f"Nothing wrong found, and {'one question' if not_yet == 1 else f'{not_yet} questions'} of 4 could not be answered yet."
    else:
        overall, sentence = PASS, "Ready: nothing wrong found."
    return {
        "overall": overall, "sentence": sentence, "parts": parts, "first": first,
        "revision": revision, "shapesRevision": shapes_revision, "generation": generation, "imports": imports,
        "ranMs": round((time.perf_counter() - started) * 1000),
    }
