# Sources

Procedures in this directory are written for gagoo.

`find-root-cause` follows the root-cause practice in obra/superpowers
`skills/systematic-debugging` (MIT License,
https://github.com/obra/superpowers). The upstream text is not included.

`verify-before-done` follows the check-before-claiming-done practice in
obra/superpowers `skills/verification-before-completion` (MIT License, same
repository). The upstream text is not included.

Folders use the Agent Skills layout (`SKILL.md`, `name`, `description`,
`allowed-tools`) from https://agentskills.io. That specification's code is
Apache-2.0 and its documentation is CC-BY-4.0.

`ROUTE`, `DO`, `TRACE`, `EP`, and `FACT` are a short speech-act vocabulary
in the sense of the FIPA communicative-act library: a verb plus ids. The
IEEE FIPA message envelope is not used.

The historian stores the episode ids it has already folded into facts, so
each episode is read once.

`read_docx`, `create_docx`, and `edit_docx` use python-docx (MIT License,
https://github.com/python-openxml/python-docx).

`read_pdf` and `edit_pdf` use pypdf (BSD-3-Clause,
https://github.com/py-pdf/pypdf) to extract text and append pages.
`create_pdf` writes a PDF 1.4 page with a standard Helvetica font that pypdf
reads back. reportlab (BSD) was not added.

`read_pptx`, `create_pptx`, and `edit_pptx` use python-pptx (MIT License,
https://github.com/scanny/python-pptx). That package also installs Pillow
(MIT-CMU), XlsxWriter (BSD-2-Clause), and lxml (BSD-3-Clause).

`read_xlsx`, `create_xlsx`, and `edit_xlsx` use openpyxl (MIT License,
https://foss.heptapod.net/openpyxl/openpyxl). It installs et-xmlfile (MIT).

The docx, pdf, pptx, and xlsx jobs are the read, create, and edit work
described by anthropics/skills. That text and its scripts are not included.

`run_shell` follows the local terminal in Cursor Agent
(https://cursor.com/docs/agent/overview), VS Code `#execute/runInTerminal`
(https://code.visualstudio.com/docs/agents/reference/tools-reference),
JetBrains `execute_terminal_command`
(https://www.jetbrains.com/help/ai-assistant/mcp.html), Zed `terminal`
(https://zed.dev/docs/ai/tools), and Claude Code `Bash`
(https://code.claude.com/docs/en/tools-reference). It is Python stdlib code
(PSF License) and does not add a package.

`apply_patch` follows JetBrains `apply_patch` on that same MCP page, which
accepts a unified diff. It runs the system `git apply` this repo already
uses for `git ls-files`. Git is GPL-2.0 and is not vendored.

`git_status` follows JetBrains `git_status` and VS Code `#search/changes`
on the pages above. `git_diff` is the patch text for that same status. Both
run system git (GPL-2.0, not vendored) and skip gitignored paths.

`diagnostics` follows Zed `diagnostics`, VS Code `#read/problems`, JetBrains
`get_file_problems`, and Claude Code `LSP` on the pages above. It uses
Python's stdlib `ast` parser (PSF License) and does not ship a language server.

`create_file` follows VS Code `#edit/createFile`, JetBrains `create_new_file`,
Zed `write_file`, and Claude Code `Write` on the pages above. It is Python
stdlib code (PSF License).
