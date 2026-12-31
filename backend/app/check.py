"""
================================================================================
FILE: backend/app/check.py
================================================================================

SUMMARY
    *Review my model* with no window open: `python -m app.check <path>`
    (agent-pack 5.5, D1). For a terminal, a script, or every change on GitHub.

BASIC IDEA
    The path is a project's folder or a Turtle file. It is copied to a
    temporary folder and opened there by the same code the application runs,
    so the answer is the one the Review button gives, and the files checked
    are never written.

    It ends with 1 when the review says *Not ready*, so a script can stop
    there; 2 when it could not look. A question not asked yet, or a warning,
    is said and does not stop anything, unless --strict asks for it.

INPUTS / INPUT SOURCES
    - A project folder, or one .ttl file with --shapes for its rules.

EXPECTED OUTPUT
    - The review on standard output: plain text, --markdown or --json.
================================================================================
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Optional

SHOWN = 20
QUESTION = {
    "consistent": "Is it consistent?", "questions": "Does it do what is required?", "design": "Is it well designed?",
    "data": "Is its data valid?",
}
WORD = {"fail": "Needs work", "look": "Look at it", "pass": "Good", "notYet": "Not yet"}
MARK = {"fail": "✕", "look": "▲", "pass": "✓", "notYet": "○"}


class CannotLook(Exception):
    """The path holds nothing this can read."""


def _open(path: Path, shapes: Optional[Path], root: Path):
    """The path copied into `root` and opened: (service, project id)."""
    from .editing import EditingService
    from .projects import ProjectStore
    from .store import OntologyStore, parse_rdf

    projects = ProjectStore(root, aside=True)
    service = EditingService(projects, OntologyStore(root))
    if path.is_dir():
        if not (path / "project.json").is_file():
            raise CannotLook(f"{path} holds no project.json. Name a project's folder, or one Turtle file.")
        pid = "prj-" + "0" * 12
        leave = shutil.ignore_patterns(".git", ".draft", ".trash", ".proposals", ".versions", "node_modules")

        def ignore(where: str, names: list) -> set:
            # Never a link: it would copy, and then read, whatever it leads to.
            return set(leave(where, names)) | {n for n in names if os.path.islink(os.path.join(where, n))}

        shutil.copytree(path, projects.dir / pid, ignore=ignore)
        from .projects import check_manifest

        check_manifest(projects.manifest(pid))
    elif path.is_file():
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace") if path.suffix.lower() in (".ttl", ".turtle") else None
        graph = None if text is not None else parse_rdf(data, _format(path))[0]
        base = _base(text, graph)
        made = projects.create(
            name=path.stem[:100] or "model", base_iri=base, prefix="model", source_text=text, source_graph=graph, source_name=path.name,
        )
        pid = made["id"]
        if shapes is not None:
            (projects.dir / pid / "shapes.ttl").write_bytes(shapes.read_bytes())
    else:
        raise CannotLook(f"There is no {path}.")
    service.open(pid)
    return service, pid


def _format(path: Path) -> str:
    from .store import detect_format

    return detect_format(path.name)


def _base(text: Optional[str], graph) -> str:
    """The namespace most of the file's own terms are in: a file alone has no
    project to say so, and the design checks read only its own terms."""
    from collections import Counter

    from rdflib import OWL, RDF, RDFS, SKOS, Graph, URIRef

    if graph is None:
        graph = Graph().parse(data=text, format="turtle")
    spaces: Counter = Counter()
    for kind in (OWL.Class, RDFS.Class, OWL.ObjectProperty, OWL.DatatypeProperty, SKOS.Concept):
        for s in graph.subjects(RDF.type, kind):
            if isinstance(s, URIRef):
                cut = max(str(s).rfind("#"), str(s).rfind("/"))
                spaces[str(s)[: cut + 1]] += 1
    return spaces.most_common(1)[0][0] if spaces else "http://example.org/model#"


def as_text(result: dict) -> str:
    out = [result["sentence"], ""]
    for part in result["parts"]:
        out.append(f"{MARK[part['verdict']]} {QUESTION[part['id']]} {WORD[part['verdict']]}. {part['sentence']}")
        out += [f"    - {f['sentence']}" for f in part["findings"][:SHOWN]]
        if part["total"] > min(SHOWN, len(part["findings"])):
            out.append(f"    and {part['total'] - min(SHOWN, len(part['findings'])):,} more")
        out += [f"    ({note})" for note in part["notes"]]
    return "\n".join(out)


def as_markdown(result: dict, name: str) -> str:
    # A pipe or a tick from a name would break the table or the list.
    clean = lambda s: str(s).replace("|", "\\|").replace("`", "'").replace("<", "&lt;").replace("@", "@\u200b")  # noqa: E731
    out = [f"### Semantic Studio: {clean(name)}", "", f"**{clean(result['sentence'])}**", "", "| Question | Answer |", "| --- | --- |"]
    out += [f"| {QUESTION[p['id']]} | {MARK[p['verdict']]} {WORD[p['verdict']]}. {clean(p['sentence'])} |" for p in result["parts"]]
    for part in result["parts"]:
        if part["findings"]:
            out += ["", f"<details><summary>{QUESTION[part['id']]}</summary>", ""]
            out += [f"- {clean(f['sentence'])}" for f in part["findings"][:SHOWN]]
            if part["total"] > min(SHOWN, len(part["findings"])):
                out.append(f"- and {part['total'] - min(SHOWN, len(part['findings'])):,} more")
            out += ["", "</details>"]
    return "\n".join(out) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    ask = argparse.ArgumentParser(prog="python -m app.check", description="Review an ontology without opening Semantic Studio.")
    ask.add_argument("path", type=Path, help="a project's folder, or one ontology file")
    ask.add_argument("--shapes", type=Path, help="SHACL rules, with one ontology file")
    ask.add_argument("--strict", action="store_true", help="end with 1 unless every question is answered and good")
    form = ask.add_mutually_exclusive_group()
    form.add_argument("--markdown", action="store_true", help="for a pull request or a page")
    form.add_argument("--json", action="store_true", help="for a program")
    given = ask.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # A Windows terminal may not hold ✓ in its own encoding.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    root = Path(tempfile.mkdtemp(prefix="semantic-studio-check-"))
    # Before anything of the application is imported: its library, its keys
    # and its settings are the person's, and a check reads none of them.
    before = os.environ.get("SEMANTIC_STUDIO_DATA_DIR")
    os.environ["SEMANTIC_STUDIO_DATA_DIR"] = str(root)
    service = None
    try:
        from . import review

        try:
            service, pid = _open(given.path, given.shapes, root)
            result = review.run(pid, service=service)
        except Exception as exc:  # noqa: BLE001 - a terminal gets a sentence
            print(f"Could not review {given.path}: {exc}", file=sys.stderr)
            return 2
        name = service.projects.manifest(pid)["name"]
        print(json.dumps(result, indent=2, ensure_ascii=False) if given.json else as_markdown(result, name) if given.markdown else as_text(result))
        return 1 if result["overall"] == "fail" or (given.strict and result["overall"] != "pass") else 0
    finally:
        if service is not None:
            service.close_all()
        shutil.rmtree(root, ignore_errors=True)
        if before is None:
            os.environ.pop("SEMANTIC_STUDIO_DATA_DIR", None)
        else:
            os.environ["SEMANTIC_STUDIO_DATA_DIR"] = before


if __name__ == "__main__":
    sys.exit(main())
