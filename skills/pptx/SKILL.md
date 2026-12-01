---
name: pptx
description: Use when the ask is to read, create, or edit a .pptx in an allowlisted repo.
compatibility: gagoo read_pptx create_pptx edit_pptx
allowed-tools: read_pptx create_pptx edit_pptx
metadata:
  upstream: https://github.com/scanny/python-pptx
  upstream-license: MIT
---

Read or change a .pptx inside an allowlisted repo. The file stays on this machine.

1. read_pptx on a tracked path. Each slide's text is included.
2. create_pptx when the path does not exist. Separate slides with a line of three hyphens. The first line of a slide is the title. A new file cannot be read or edited until it is git-tracked.
3. edit_pptx on a tracked path. find must be exact text on a slide.
4. If nothing matched, say so. Do not invent a slide.
