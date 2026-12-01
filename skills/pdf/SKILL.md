---
name: pdf
description: Use when the ask is to read, create, or edit a .pdf in an allowlisted repo.
compatibility: gagoo read_pdf create_pdf edit_pdf
allowed-tools: read_pdf create_pdf edit_pdf
metadata:
  upstream: https://github.com/py-pdf/pypdf
  upstream-license: BSD-3-Clause
---

Read or change a .pdf inside an allowlisted repo. The file stays on this machine.

1. read_pdf on a tracked path. Text comes back one page at a time.
2. create_pdf when the path does not exist. title and body are drawn as plain text. A new file cannot be read or edited until it is git-tracked.
3. edit_pdf appends a page of text onto a tracked PDF. It does not rewrite earlier pages.
4. If the file is encrypted, say it was not read. Do not invent page text.
