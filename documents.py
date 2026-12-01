"""Local docx, pdf, pptx, and xlsx tools.

python-docx, pypdf, python-pptx, and openpyxl do the file work. Nothing in
this module contacts the network. Paths go through repo_files.
"""

from __future__ import annotations

import os
import re
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from repo_files import require_new, require_tracked

_OUT = 24000
_TEXT = 80000
_CELL = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")
_SHEET_BAD = re.compile(r"[:\\/?*\[\]]")


def _tool(name: str, description: str, properties: Dict[str, Any], required: Sequence[str]) -> Dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required),
            },
        },
    }


def _repo_path() -> Dict[str, Any]:
    return {
        "repo": {"type": "string", "description": "Root id from roots.json"},
        "path": {"type": "string", "description": "Path relative to that repo root"},
    }


def _with(extra: Dict[str, Any]) -> Dict[str, Any]:
    props = _repo_path()
    props.update(extra)
    return props


_READ = (
    "Read one tracked {0} file in an allowlisted repo. "
    "Refuses a path outside that root, a gitignored path, and an untracked path."
)
_CREATE = (
    "Create one new {0} file in an allowlisted repo. "
    "The path must not exist and must not be gitignored."
)
_EDIT = (
    "Edit one tracked {0} file in an allowlisted repo. "
    "Refuses a path outside that root, a gitignored path, and an untracked path."
)

DOCUMENT_TOOLS: List[Dict[str, Any]] = [
    _tool("read_docx", _READ.format(".docx"), _repo_path(), ["repo", "path"]),
    _tool(
        "create_docx",
        _CREATE.format(".docx"),
        _with(
            {
                "title": {"type": "string", "description": "Heading. May be empty."},
                "body": {"type": "string", "description": "Paragraphs separated by newlines."},
            }
        ),
        ["repo", "path", "body"],
    ),
    _tool(
        "edit_docx",
        _EDIT.format(".docx") + " find is exact text. The paragraph is rewritten as plain text.",
        _with(
            {
                "find": {"type": "string"},
                "replace": {"type": "string"},
            }
        ),
        ["repo", "path", "find", "replace"],
    ),
    _tool("read_pdf", _READ.format(".pdf"), _repo_path(), ["repo", "path"]),
    _tool(
        "create_pdf",
        _CREATE.format(".pdf") + " The page is plain text.",
        _with(
            {
                "title": {"type": "string"},
                "body": {"type": "string"},
            }
        ),
        ["repo", "path", "body"],
    ),
    _tool(
        "edit_pdf",
        _EDIT.format(".pdf") + " Appends a page. Earlier pages are not rewritten.",
        _with({"text": {"type": "string", "description": "Plain text for the new page."}}),
        ["repo", "path", "text"],
    ),
    _tool("read_pptx", _READ.format(".pptx"), _repo_path(), ["repo", "path"]),
    _tool(
        "create_pptx",
        _CREATE.format(".pptx")
        + " Separate slides with a line of three hyphens. The first line of a slide is the title.",
        _with({"body": {"type": "string"}}),
        ["repo", "path", "body"],
    ),
    _tool(
        "edit_pptx",
        _EDIT.format(".pptx") + " find is exact text on a slide.",
        _with({"find": {"type": "string"}, "replace": {"type": "string"}}),
        ["repo", "path", "find", "replace"],
    ),
    _tool(
        "read_xlsx",
        _READ.format(".xlsx") + " Formulas are returned as written, not calculated.",
        _repo_path(),
        ["repo", "path"],
    ),
    _tool(
        "create_xlsx",
        _CREATE.format(".xlsx")
        + " rows uses tabs between cells. A cell that starts with = is stored as a formula.",
        _with(
            {
                "sheet": {"type": "string", "description": "Sheet name. Default Sheet."},
                "rows": {"type": "string"},
            }
        ),
        ["repo", "path", "rows"],
    ),
    _tool(
        "edit_xlsx",
        _EDIT.format(".xlsx") + " Sets one cell. A value that starts with = is a formula.",
        _with(
            {
                "sheet": {"type": "string"},
                "cell": {"type": "string", "description": "A1-style cell"},
                "value": {"type": "string"},
            }
        ),
        ["repo", "path", "sheet", "cell", "value"],
    ),
]

DOCUMENT_NAMES = {
    "read_docx",
    "create_docx",
    "edit_docx",
    "read_pdf",
    "create_pdf",
    "edit_pdf",
    "read_pptx",
    "create_pptx",
    "edit_pptx",
    "read_xlsx",
    "create_xlsx",
    "edit_xlsx",
}


def _suffix(rel_path: str, expected: str) -> None:
    from indexer import IndexError_

    name = rel_path.replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(expected):
        raise IndexError_("Path must end with {0}.".format(expected))


def _text(value: str, label: str) -> str:
    from indexer import IndexError_

    text = "" if value is None else str(value)
    if "\0" in text:
        raise IndexError_("{0} must be plain text.".format(label))
    if len(text) > _TEXT:
        raise IndexError_("{0} is too large.".format(label))
    return text


def _need_text(value: str, label: str) -> str:
    from indexer import IndexError_

    text = _text(value, label)
    if not text.strip():
        raise IndexError_("{0} is required.".format(label))
    return text


def _clip(text: str) -> str:
    if len(text) <= _OUT:
        return text
    return text[:_OUT] + "\n…"


def _import(name: str):
    from indexer import IndexError_

    try:
        return __import__(name, fromlist=["_"])
    except ImportError as exc:
        raise IndexError_("Missing Python package {0}.".format(name)) from exc


def _atomic(path: Path, save: Callable[[Path], None]) -> None:
    tmp = path.with_name(path.name + ".gagoo-tmp")
    try:
        save(tmp)
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _replace_paragraph(paragraph: Any, find: str, replace: str) -> int:
    current = paragraph.text or ""
    count = current.count(find)
    if count < 1:
        return 0
    updated = current.replace(find, replace)
    runs = list(paragraph.runs)
    if runs:
        runs[0].text = updated
        for run in runs[1:]:
            run.text = ""
    else:
        paragraph.add_run(updated)
    return count


def _count_label(count: int, rel: str) -> str:
    if count < 1:
        return "No matches in {0}.".format(rel)
    noun = "match" if count == 1 else "matches"
    return "Updated {0} {1} in {2}.".format(count, noun, rel)


def read_docx(roots: List[Dict[str, str]], repo_id: str, rel_path: str) -> str:
    _suffix(rel_path, ".docx")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    docx = _import("docx")
    document = docx.Document(str(candidate))
    lines: List[str] = []
    for paragraph in document.paragraphs:
        text = (paragraph.text or "").strip()
        if text:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [(cell.text or "").strip() for cell in row.cells]
            if any(cells):
                lines.append("\t".join(cells))
    body = "\n".join(lines) if lines else "(no text)"
    return _clip("{0}\n{1}".format(rel, body))


def create_docx(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str, title: str, body: str
) -> str:
    _suffix(rel_path, ".docx")
    text = _need_text(body, "Body")
    heading = _text(title, "Title").strip()
    _root, candidate, rel = require_new(roots, repo_id, rel_path)
    docx = _import("docx")

    def save(tmp: Path) -> None:
        local = docx.Document()
        if heading:
            local.add_heading(heading, level=1)
        for line in text.replace("\r\n", "\n").split("\n"):
            local.add_paragraph(line)
        local.save(str(tmp))

    _atomic(candidate, save)
    return "Created {0}.".format(rel)


def edit_docx(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str, find: str, replace: str
) -> str:
    _suffix(rel_path, ".docx")
    needle = _need_text(find, "Find")
    replacement = _text(replace, "Replace")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    docx = _import("docx")
    document = docx.Document(str(candidate))
    count = 0
    for paragraph in document.paragraphs:
        count += _replace_paragraph(paragraph, needle, replacement)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    count += _replace_paragraph(paragraph, needle, replacement)
    if count:
        _atomic(candidate, lambda tmp: document.save(str(tmp)))
    return _count_label(count, rel)


def _escape_pdf(text: str) -> str:
    encoded = text.encode("latin-1", "replace").decode("latin-1")
    return encoded.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(text: str, width: int = 90) -> List[str]:
    lines: List[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw == "":
            lines.append("")
            continue
        while len(raw) > width:
            lines.append(raw[:width])
            raw = raw[width:]
        lines.append(raw)
    return lines or [""]


def _page_stream(lines: Sequence[str]) -> bytes:
    parts = ["BT", "/F1 11 Tf"]
    y = 740
    for line in lines:
        parts.append("1 0 0 1 72 {0} Tm ({1}) Tj".format(y, _escape_pdf(line)))
        y -= 14
    parts.append("ET")
    return "\n".join(parts).encode("latin-1")


def _literal_obj(num: int, body: str) -> bytes:
    return "{0} 0 obj\n{1}\nendobj\n".format(num, body).encode("latin-1")


def _stream_obj(num: int, stream: bytes) -> bytes:
    head = "{0} 0 obj\n<< /Length {1} >>\nstream\n".format(num, len(stream)).encode("ascii")
    return head + stream + b"\nendstream\nendobj\n"


def _pdf_document(pages: Sequence[bytes]) -> bytes:
    objects: Dict[int, bytes] = {}
    next_id = 4
    page_ids: List[int] = []
    for stream in pages:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)
        objects[content_id] = _stream_obj(content_id, stream)
        objects[page_id] = _literal_obj(
            page_id,
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Contents {0} 0 R /Resources << /Font << /F1 3 0 R >> >> >>".format(
                content_id
            ),
        )
    objects[3] = _literal_obj(3, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = " ".join("{0} 0 R".format(page_id) for page_id in page_ids)
    objects[2] = _literal_obj(
        2,
        "<< /Type /Pages /Kids [{0}] /Count {1} >>".format(kids, len(page_ids)),
    )
    objects[1] = _literal_obj(1, "<< /Type /Catalog /Pages 2 0 R >>")
    max_id = next_id - 1
    chunks = [b"%PDF-1.4\n"]
    offsets: Dict[int, int] = {}
    cursor = len(chunks[0])
    for num in range(1, max_id + 1):
        offsets[num] = cursor
        blob = objects[num]
        chunks.append(blob)
        cursor += len(blob)
    xref = ["xref\n0 {0}\n".format(max_id + 1), "0000000000 65535 f \n"]
    for num in range(1, max_id + 1):
        xref.append("{0:010d} 00000 n \n".format(offsets[num]))
    trailer = "trailer\n<< /Size {0} /Root 1 0 R >>\nstartxref\n{1}\n%%EOF\n".format(
        max_id + 1, cursor
    )
    return b"".join(chunks) + "".join(xref).encode("ascii") + trailer.encode("ascii")


def _pdf_bytes(title: str, body: str) -> bytes:
    text = (title or "").strip()
    rest = (body or "").strip()
    if rest:
        text = text + "\n\n" + rest if text else rest
    lines = _wrap_lines(text)[: 30 * 42]
    page_lines: List[List[str]] = []
    for start in range(0, len(lines), 42):
        page_lines.append(lines[start : start + 42])
    if not page_lines:
        page_lines = [[""]]
    return _pdf_document([_page_stream(chunk) for chunk in page_lines[:30]])


def _write_bytes(path: Path, data: bytes) -> None:
    def save(tmp: Path) -> None:
        tmp.write_bytes(data)

    _atomic(path, save)


def _read_pdf_text(path: Path) -> str:
    from indexer import IndexError_

    pypdf = _import("pypdf")
    try:
        reader = pypdf.PdfReader(str(path))
    except Exception as exc:
        raise IndexError_("PDF could not be read.") from exc
    if getattr(reader, "is_encrypted", False):
        raise IndexError_("PDF is encrypted and was not read.")
    chunks: List[str] = []
    for index, page in enumerate(reader.pages, start=1):
        if index > 40:
            chunks.append("(further pages omitted)")
            break
        extracted = page.extract_text() or ""
        chunks.append("Page {0}\n{1}".format(index, extracted.strip()))
    return "\n\n".join(chunks) if chunks else "(no text)"


def read_pdf(roots: List[Dict[str, str]], repo_id: str, rel_path: str) -> str:
    _suffix(rel_path, ".pdf")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    return _clip("{0}\n{1}".format(rel, _read_pdf_text(candidate)))


def create_pdf(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str, title: str, body: str
) -> str:
    _suffix(rel_path, ".pdf")
    text = _need_text(body, "Body")
    heading = _text(title, "Title")
    _root, candidate, rel = require_new(roots, repo_id, rel_path)
    _write_bytes(candidate, _pdf_bytes(heading, text))
    return "Created {0}.".format(rel)


def edit_pdf(roots: List[Dict[str, str]], repo_id: str, rel_path: str, text: str) -> str:
    from indexer import IndexError_

    _suffix(rel_path, ".pdf")
    extra_text = _need_text(text, "Text")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    pypdf = _import("pypdf")
    try:
        writer = pypdf.PdfWriter()
        writer.append(pypdf.PdfReader(str(candidate)))
        writer.append(pypdf.PdfReader(BytesIO(_pdf_bytes("", extra_text))))
        buffer = BytesIO()
        writer.write(buffer)
    except IndexError_:
        raise
    except Exception as exc:
        raise IndexError_("PDF could not be edited.") from exc
    _write_bytes(candidate, buffer.getvalue())
    return "Appended a page to {0}.".format(rel)


def _slide_blocks(body: str) -> List[str]:
    from indexer import IndexError_

    blocks: List[str] = []
    current: List[str] = []
    for line in body.replace("\r\n", "\n").split("\n"):
        if line.strip() == "---":
            blocks.append("\n".join(current).strip())
            current = []
        else:
            current.append(line)
    blocks.append("\n".join(current).strip())
    cleaned = [block for block in blocks if block]
    if not cleaned:
        raise IndexError_("Body is required.")
    if len(cleaned) > 40:
        raise IndexError_("Too many slides.")
    return cleaned


def _blank_layout(presentation: Any) -> Any:
    for layout in presentation.slide_layouts:
        if "blank" in (layout.name or "").lower():
            return layout
    return presentation.slide_layouts[len(presentation.slide_layouts) - 1]


def read_pptx(roots: List[Dict[str, str]], repo_id: str, rel_path: str) -> str:
    _suffix(rel_path, ".pptx")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    pptx = _import("pptx")
    presentation = pptx.Presentation(str(candidate))
    chunks: List[str] = []
    for index, slide in enumerate(presentation.slides, start=1):
        lines = ["Slide {0}".format(index)]
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            text = (shape.text_frame.text or "").strip()
            if text:
                lines.append(text)
        if slide.has_notes_slide:
            notes = (slide.notes_slide.notes_text_frame.text or "").strip()
            if notes:
                lines.append("Notes: {0}".format(notes))
        chunks.append("\n".join(lines))
    body = "\n\n".join(chunks) if chunks else "(no text)"
    return _clip("{0}\n{1}".format(rel, body))


def create_pptx(roots: List[Dict[str, str]], repo_id: str, rel_path: str, body: str) -> str:
    _suffix(rel_path, ".pptx")
    blocks = _slide_blocks(_need_text(body, "Body"))
    _root, candidate, rel = require_new(roots, repo_id, rel_path)
    pptx = _import("pptx")
    util = _import("pptx.util")

    def save(tmp: Path) -> None:
        presentation = pptx.Presentation()
        layout = _blank_layout(presentation)
        for block in blocks:
            rows = block.split("\n")
            title = rows[0]
            rest = "\n".join(rows[1:]).strip()
            slide = presentation.slides.add_slide(layout)
            title_box = slide.shapes.add_textbox(
                util.Inches(0.7), util.Inches(0.4), util.Inches(8.6), util.Inches(1.0)
            )
            title_box.text_frame.text = title
            if rest:
                body_box = slide.shapes.add_textbox(
                    util.Inches(0.7), util.Inches(1.6), util.Inches(8.6), util.Inches(4.8)
                )
                body_box.text_frame.word_wrap = True
                body_box.text_frame.text = rest
        presentation.save(str(tmp))

    _atomic(candidate, save)
    return "Created {0}.".format(rel)


def edit_pptx(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str, find: str, replace: str
) -> str:
    _suffix(rel_path, ".pptx")
    needle = _need_text(find, "Find")
    replacement = _text(replace, "Replace")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    pptx = _import("pptx")
    presentation = pptx.Presentation(str(candidate))
    count = 0
    for slide in presentation.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for paragraph in shape.text_frame.paragraphs:
                count += _replace_paragraph(paragraph, needle, replacement)
        if slide.has_notes_slide:
            for paragraph in slide.notes_slide.notes_text_frame.paragraphs:
                count += _replace_paragraph(paragraph, needle, replacement)
    if count:
        _atomic(candidate, lambda tmp: presentation.save(str(tmp)))
    return _count_label(count, rel)


def _sheet_name(name: str) -> str:
    from indexer import IndexError_

    cleaned = (name or "").strip() or "Sheet"
    if len(cleaned) > 31 or _SHEET_BAD.search(cleaned):
        raise IndexError_("Sheet name is not valid.")
    return cleaned


def _parse_rows(text: str) -> List[List[str]]:
    from indexer import IndexError_

    raw = text.replace("\r\n", "\n")
    if raw.endswith("\n"):
        raw = raw[:-1]
    rows = []
    for line in raw.split("\n"):
        cells = line.split("\t")
        if len(cells) > 40:
            raise IndexError_("Too many columns.")
        for cell in cells:
            if len(cell) > 8000 or "\0" in cell:
                raise IndexError_("A cell is too large.")
        rows.append(cells)
    if not rows or not any(any(cell.strip() for cell in row) for row in rows):
        raise IndexError_("Rows are required.")
    if len(rows) > 200:
        raise IndexError_("Too many rows.")
    return rows


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def read_xlsx(roots: List[Dict[str, str]], repo_id: str, rel_path: str) -> str:
    _suffix(rel_path, ".xlsx")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    openpyxl = _import("openpyxl")
    workbook = openpyxl.load_workbook(str(candidate), data_only=False, read_only=True)
    try:
        chunks: List[str] = []
        truncated = False
        for sheet in workbook.worksheets:
            lines = ["Sheet: {0}".format(sheet.title)]
            row_count = 0
            for row in sheet.iter_rows(values_only=True):
                row_count += 1
                if row_count > 200:
                    truncated = True
                    break
                cells = [_cell_text(value) for value in row[:40]]
                if len(row) > 40:
                    truncated = True
                if any(cell.strip() for cell in cells):
                    lines.append("\t".join(cells))
            chunks.append("\n".join(lines))
        if truncated:
            chunks.append("(truncated)")
    finally:
        workbook.close()
    body = "\n\n".join(chunks) if chunks else "(no text)"
    return _clip("{0}\n{1}".format(rel, body))


def create_xlsx(
    roots: List[Dict[str, str]],
    repo_id: str,
    rel_path: str,
    sheet: str,
    rows: str,
) -> str:
    _suffix(rel_path, ".xlsx")
    title = _sheet_name(sheet)
    parsed = _parse_rows(_need_text(rows, "Rows"))
    _root, candidate, rel = require_new(roots, repo_id, rel_path)
    openpyxl = _import("openpyxl")

    def save(tmp: Path) -> None:
        workbook = openpyxl.Workbook()
        grid = workbook.active
        grid.title = title
        for row_index, row in enumerate(parsed, start=1):
            for col_index, value in enumerate(row, start=1):
                grid.cell(row_index, col_index, value)
        workbook.save(str(tmp))

    _atomic(candidate, save)
    return "Created {0}.".format(rel)


def _cell_ref(text: str) -> str:
    from indexer import IndexError_

    ref = (text or "").strip().upper()
    if not _CELL.match(ref):
        raise IndexError_("Cell must look like A1.")
    return ref


def edit_xlsx(
    roots: List[Dict[str, str]],
    repo_id: str,
    rel_path: str,
    sheet: str,
    cell: str,
    value: str,
) -> str:
    from indexer import IndexError_

    _suffix(rel_path, ".xlsx")
    title = _sheet_name(sheet)
    ref = _cell_ref(cell)
    stored = _text(value, "Value")
    _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
    openpyxl = _import("openpyxl")
    workbook = openpyxl.load_workbook(str(candidate))
    try:
        if title not in workbook.sheetnames:
            raise IndexError_("No sheet {0}.".format(title))
        workbook[title][ref] = stored
        _atomic(candidate, lambda tmp: workbook.save(str(tmp)))
    finally:
        workbook.close()
    return "Set {0}!{1} in {2}.".format(title, ref, rel)


def run_document_tool(
    name: str, arguments: Optional[Dict[str, Any]], roots: List[Dict[str, str]]
) -> str:
    args = arguments or {}
    repo = str(args.get("repo") or "")
    path = str(args.get("path") or "")
    if name == "read_docx":
        return read_docx(roots, repo, path)
    if name == "create_docx":
        return create_docx(roots, repo, path, str(args.get("title") or ""), str(args.get("body") or ""))
    if name == "edit_docx":
        return edit_docx(roots, repo, path, str(args.get("find") or ""), str(args.get("replace") or ""))
    if name == "read_pdf":
        return read_pdf(roots, repo, path)
    if name == "create_pdf":
        return create_pdf(roots, repo, path, str(args.get("title") or ""), str(args.get("body") or ""))
    if name == "edit_pdf":
        return edit_pdf(roots, repo, path, str(args.get("text") or ""))
    if name == "read_pptx":
        return read_pptx(roots, repo, path)
    if name == "create_pptx":
        return create_pptx(roots, repo, path, str(args.get("body") or ""))
    if name == "edit_pptx":
        return edit_pptx(roots, repo, path, str(args.get("find") or ""), str(args.get("replace") or ""))
    if name == "read_xlsx":
        return read_xlsx(roots, repo, path)
    if name == "create_xlsx":
        return create_xlsx(
            roots, repo, path, str(args.get("sheet") or ""), str(args.get("rows") or "")
        )
    if name == "edit_xlsx":
        return edit_xlsx(
            roots,
            repo,
            path,
            str(args.get("sheet") or ""),
            str(args.get("cell") or ""),
            str(args.get("value") or ""),
        )
    from indexer import IndexError_

    raise IndexError_("Unknown tool: {0}".format(name))
