"""Office document tools. Fixtures only. No network and no Ollama."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from catalog import load_catalog
from crew import ROUTER_MAX, open_crew
from domains import ToolFlags
from indexer import IndexError_
from paths import REPO_ROOT
from roots import load_roots
from teams import apply_team_flags, load_team
from tools import ToolDispatcher, enabled_tools, tool_names

from documents import (
    create_docx,
    create_pdf,
    create_pptx,
    create_xlsx,
    edit_docx,
    edit_pdf,
    edit_pptx,
    edit_xlsx,
    read_docx,
    read_pdf,
    read_pptx,
    read_xlsx,
)

SECRET = "ACCOUNT-999-SHOULD-NOT-INDEX"


def _commit(repo: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "docs"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )


def test_document_tools_stay_off_without_the_team_flag():
    names = tool_names(enabled_tools(repo=True, web=False))
    assert "read_docx" not in names
    assert "create_pdf" not in names
    flags = ToolFlags(repo=False)
    flags.enable_assistant()
    assert "read_xlsx" not in tool_names(enabled_tools(flags=flags))
    flags.documents = True
    names = tool_names(enabled_tools(flags=flags))
    assert "read_docx" in names
    assert "edit_pdf" in names
    assert "run_shell" not in names
    assert "query_spend" not in names
    copied = flags.copy()
    assert copied.documents is True
    assert copied.edits is False


def test_general_team_gives_the_documents_seat_only_its_tools(tmp_path: Path):
    catalog = load_catalog(REPO_ROOT)
    general = load_team(REPO_ROOT / "teams" / "general.json", catalog)
    assert "docx" in general.skill_ids()
    flags = ToolFlags(repo=True)
    apply_team_flags(general, flags)
    assert flags.documents is True
    assert flags.edits is True
    crew = open_crew("general", tmp_path / "state")
    seen = {}

    def chat(messages, tools):
        system = messages[0]["content"]
        if system.startswith("Route one ask."):
            seen["router"] = system
            return {"role": "assistant", "content": "ROUTE documents docx"}
        seen["system"] = system
        seen["tools"] = tools
        return {"role": "assistant", "content": "ok"}

    crew.complete("read the docx", [], chat, lambda name, args: "", flags)
    assert len(seen["router"]) <= ROUTER_MAX
    assert "xlsx" in seen["router"]
    assert "table cells" not in seen["router"]
    assert "table cells" in seen["system"]
    assert "Earlier pages" not in seen["system"]
    names = [(tool.get("function") or {}).get("name") for tool in seen["tools"]]
    assert names == ["read_docx", "create_docx", "edit_docx"]


def test_docx_round_trip_and_refusals(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    created = create_docx(roots, "mini", "cedar.docx", "Cedar", "DOCX-CEDAR\nSecond line")
    assert created == "Created cedar.docx."
    with pytest.raises(IndexError_, match="not git-tracked"):
        read_docx(roots, "mini", "cedar.docx")
    with pytest.raises(IndexError_, match="not git-tracked"):
        edit_docx(roots, "mini", "cedar.docx", "DOCX-CEDAR", "DOCX-MAPLE")
    _commit(mini_repo)
    text = read_docx(roots, "mini", "cedar.docx")
    assert "DOCX-CEDAR" in text
    assert "Second line" in text
    assert SECRET not in text
    edited = edit_docx(roots, "mini", "cedar.docx", "DOCX-CEDAR", "DOCX-MAPLE")
    assert edited.startswith("Updated 1 match")
    assert "DOCX-MAPLE" in read_docx(roots, "mini", "cedar.docx")
    with pytest.raises(IndexError_, match="already exists"):
        create_docx(roots, "mini", "cedar.docx", "", "again")
    with pytest.raises(IndexError_, match="not git-tracked"):
        create_docx(roots, "mini", "statements/hidden.docx", "", "nope")
    assert not (mini_repo / "statements" / "hidden.docx").exists()
    with pytest.raises(IndexError_, match="traversal"):
        read_docx(roots, "mini", "../outside.docx")
    with pytest.raises(IndexError_, match="Absolute"):
        read_docx(roots, "mini", "/tmp/outside.docx")


def test_docx_table_cells_are_extracted(roots_file, mini_repo: Path):
    from docx import Document

    roots = load_roots(roots_file)
    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "LeftCell"
    table.rows[0].cells[1].text = "RightCell"
    document.save(str(mini_repo / "table.docx"))
    _commit(mini_repo)
    text = read_docx(roots, "mini", "table.docx")
    assert "LeftCell" in text
    assert "RightCell" in text


def test_pdf_appends_a_page(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    assert create_pdf(roots, "mini", "harbor.pdf", "Harbor", "PDF-HARBOR").startswith("Created")
    _commit(mini_repo)
    assert "PDF-HARBOR" in read_pdf(roots, "mini", "harbor.pdf")
    assert edit_pdf(roots, "mini", "harbor.pdf", "PDF-PIER").startswith("Appended")
    text = read_pdf(roots, "mini", "harbor.pdf")
    assert "PDF-HARBOR" in text
    assert "PDF-PIER" in text
    assert "Page 2" in text
    with pytest.raises(IndexError_, match="not git-tracked"):
        read_pdf(roots, "mini", "statements/secret.pdf")


def test_pptx_slides_round_trip(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    body = "Slate Title\nPPTX-SLATE\n---\nSecond Title\nPPTX-NEXT"
    assert create_pptx(roots, "mini", "slate.pptx", body).startswith("Created")
    _commit(mini_repo)
    text = read_pptx(roots, "mini", "slate.pptx")
    assert "PPTX-SLATE" in text
    assert "PPTX-NEXT" in text
    assert edit_pptx(roots, "mini", "slate.pptx", "PPTX-SLATE", "PPTX-EDITED").startswith("Updated")
    assert "PPTX-EDITED" in read_pptx(roots, "mini", "slate.pptx")


def test_xlsx_keeps_the_formula_text(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    created = create_xlsx(roots, "mini", "rows.xlsx", "Notes", "XLSX-ROW\t=1+1\nBeta\t2")
    assert created.startswith("Created")
    _commit(mini_repo)
    text = read_xlsx(roots, "mini", "rows.xlsx")
    assert "XLSX-ROW" in text
    assert "=1+1" in text
    assert "Sheet: Notes" in text
    assert edit_xlsx(roots, "mini", "rows.xlsx", "Notes", "A1", "XLSX-CELL").startswith("Set")
    updated = read_xlsx(roots, "mini", "rows.xlsx")
    assert "XLSX-CELL" in updated
    assert "=1+1" in updated


def test_dispatcher_refuses_escape_without_reading_secrets(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    dispatcher = ToolDispatcher(embed_fn=lambda text: [1.0], roots_loader=lambda: roots)
    refused = dispatcher.dispatch(
        "read_docx", {"repo": "mini", "path": "statements/secret.csv"}
    )
    secret_text = (mini_repo / "statements" / "secret.csv").read_text(encoding="utf-8")
    assert refused.startswith("Tool error")
    assert SECRET not in refused
    assert secret_text not in refused
