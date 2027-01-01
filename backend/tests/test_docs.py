"""
================================================================================
FILE: backend/tests/test_docs.py
================================================================================

SUMMARY
    The documents a person reads are complete and lead somewhere: README.md,
    the user guide, AI agents, and the other files under docs/ it links to.

BASIC IDEA
    A feature added without its words is found here rather than by a reader.
    The names are read out of the application's own source, so a new Settings
    tab, agent tool, project page or project menu item fails this file until
    the guide says it. It cannot judge whether the words are good: that stays
    with whoever writes them.

INPUTS / INPUT SOURCES
    - README.md, docs/*.md, and the sources the names are defined in.

EXPECTED OUTPUT
    - Green when every name is in its document and every link resolves.
================================================================================
"""

import re
from pathlib import Path

import pytest

from app import agent_tools

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs" / "user-guide.md"
AGENTS = ROOT / "docs" / "agents.md"
READ = [ROOT / "README.md", GUIDE, AGENTS, ROOT / "docs" / "settings-and-data.md", ROOT / "docs" / "development.md"]
COMPONENTS = ROOT / "frontend" / "src" / "components"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def headings(path: Path) -> list[tuple[int, str]]:
    prose = re.sub(r"^```.*?^```", "", text(path), flags=re.M | re.S)
    return [(len(m[1]), m[2].strip()) for m in re.finditer(r"^(#+) (.+)$", prose, re.M)]


def anchor(heading: str) -> str:
    """GitHub's: lower case, punctuation gone, spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


@pytest.mark.parametrize("path", READ, ids=lambda p: p.name)
def test_every_link_inside_the_repository_resolves(path):
    links = [link for link in re.findall(r"\]\(([^)\s]+)\)", text(path)) if not link.startswith(("http:", "https:"))]
    assert links, "the document loaded and links somewhere"
    for link in links:
        name, _, part = link.partition("#")
        target = (path.parent / name).resolve() if name else path
        assert target.exists(), link
        if part:
            assert part in {anchor(h) for _, h in headings(target)}, link


def test_the_contents_of_the_guide_are_whole_there_and_in_the_readme():
    parts = headings(GUIDE)[1:]
    assert len(parts) > 8
    for level, heading in parts:
        assert f"[{heading}](#{anchor(heading)})" in text(GUIDE), heading
        if level == 2 and heading != "Not supported yet":
            assert f"[{heading}](docs/user-guide.md#{anchor(heading)})" in text(ROOT / "README.md"), heading


def test_every_agent_tool_is_told():
    assert len(agent_tools.TOOLS) >= 15
    missing = [name for name in agent_tools.TOOLS if f"| `{name}` |" not in text(AGENTS)]
    assert not missing


def test_every_settings_tab_is_told():
    tabs = re.findall(r'\{ id: "\w+", label: "(\w+)" \}', text(COMPONENTS / "SettingsDialog.tsx"))
    assert len(tabs) >= 5
    told = " ".join(text(path) for path in READ)
    assert not [tab for tab in tabs if not re.search(rf"Settings\W+{tab}\b", told)]


def test_every_page_of_a_projects_view_is_in_the_guide():
    panes = set(re.findall(r'projectPane [!=]== "(\w+)"', text(ROOT / "frontend" / "src" / "App.tsx")))
    assert {"proposals", "versions", "requirements"} <= panes, panes
    guide = text(GUIDE).lower()
    assert not [pane for pane in panes if pane not in guide]


def test_every_item_of_the_projects_menu_is_told():
    items = re.findall(r"^\s+([A-Z][a-z]+(?: [a-z.]+)*…)$", text(COMPONENTS / "ProjectHeader.tsx"), re.M)
    assert "Change addresses…" in items
    guide = text(GUIDE)
    assert not [item for item in items if item.rstrip("…") not in guide]
