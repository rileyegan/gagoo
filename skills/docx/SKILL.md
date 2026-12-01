---
name: docx
description: Use when the ask is to read, create, or edit a .docx in an allowlisted repo.
compatibility: gagoo read_docx create_docx edit_docx
allowed-tools: read_docx create_docx edit_docx
metadata:
  upstream: https://github.com/python-openxml/python-docx
  upstream-license: MIT
---

Read or change a .docx inside an allowlisted repo. The file stays on this machine.

1. read_docx on a tracked path. The text is paragraphs and table cells.
2. create_docx when the path does not exist. Put the whole document in title and body. A new file cannot be read or edited until it is git-tracked.
3. edit_docx on a tracked path. find must be exact text. That paragraph is rewritten as plain text.
4. If the tool says the path is not git-tracked, or that nothing matched, say that. Do not invent a paragraph.
