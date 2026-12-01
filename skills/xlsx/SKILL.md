---
name: xlsx
description: Use when the ask is to read, create, or edit a .xlsx in an allowlisted repo.
compatibility: gagoo read_xlsx create_xlsx edit_xlsx
allowed-tools: read_xlsx create_xlsx edit_xlsx
metadata:
  upstream: https://foss.heptapod.net/openpyxl/openpyxl
  upstream-license: MIT
---

Read or change a .xlsx inside an allowlisted repo. The file stays on this machine.

1. read_xlsx on a tracked path. Cells are tab-separated. A formula comes back as written, not as a calculated number.
2. create_xlsx when the path does not exist. rows uses tabs between cells and newlines between rows. A cell that starts with = is stored as a formula. A new file cannot be read or edited until it is git-tracked.
3. edit_xlsx sets one cell on a tracked workbook. cell looks like A1.
4. Do not invent a total. If the tool did not return a number, do not compute one.
