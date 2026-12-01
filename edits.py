"""Local edit tools: shell, unified diff, git status and diff, diagnostics, create file.

These run on this machine. They do not call a hosted API. Paths go through
repo_files, so a gitignored path is refused the same way read_repo_file refuses it.
"""

from __future__ import annotations

import ast
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from indexer import IndexError_, git_ls_files
from paths import SKIP_SUFFIXES
from repo_files import NOT_TRACKED, locate, require_new, require_tracked, screen_existing_file

_OUT = 8000
_DIFF_OUT = 20000
_PATCH_MAX = 100000
_FILE_MAX = 100000
_SHELL_MAX = 1000
_NUMBER = re.compile(r"^[+-]?\d+$")
_SECRET_NAMES = {
    ".env",
    ".env.local",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
}
_SECRET_SUFFIXES = {".pem", ".p12", ".pfx", ".key"}
_OFFICE = {".docx", ".doc", ".dotx", ".pptx", ".ppt", ".potx", ".xlsx", ".xls", ".xlsm"}
_NETWORK = {
    "curl",
    "wget",
    "ssh",
    "scp",
    "sftp",
    "nc",
    "ncat",
    "telnet",
    "ftp",
    "ping",
    "dig",
    "nslookup",
    "pip",
    "pip3",
    "npm",
    "npx",
    "yarn",
    "pnpm",
    "brew",
    "aria2c",
    "lftp",
    "rsync",
}
_INTERPRETERS = {"python", "python3", "perl", "ruby", "node", "bash", "sh", "zsh", "osascript"}
_GIT = ("status", "diff", "log", "show", "blame", "rev-parse")
_READS = {"cat", "head", "tail", "wc"}
_OPERATORS = ("|", "&", ";", "<", ">", "`", "$(", "\n", "\\")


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


_REPO = {"type": "string", "description": "Root id from roots.json"}
_PATH = {"type": "string", "description": "Path relative to that repo root"}

EDIT_TOOLS: List[Dict[str, Any]] = [
    _tool(
        "run_shell",
        "Run one local command in an allowlisted repo. "
        "Allowed programs: git status, git diff, git log, git show, git blame, "
        "git rev-parse, ls, pwd, cat, head, tail, wc. "
        "Refuses shell operators, network programs, inline scripts, and gitignored paths.",
        {
            "repo": _REPO,
            "command": {"type": "string", "description": "One command and its arguments."},
        },
        ["repo", "command"],
    ),
    _tool(
        "apply_patch",
        "Apply a unified diff in an allowlisted repo. "
        "Updates a tracked file or adds a new file that is not gitignored. "
        "Refuses deletes, renames, binary patches, and paths outside the root.",
        {"repo": _REPO, "patch": {"type": "string", "description": "Unified diff text."}},
        ["repo", "patch"],
    ),
    _tool(
        "git_status",
        "Show git status for one allowlisted repo. Gitignored paths are omitted.",
        {"repo": _REPO},
        ["repo"],
    ),
    _tool(
        "git_diff",
        "Show unstaged and staged git diffs in one allowlisted repo. "
        "Does not read a gitignored path.",
        {"repo": _REPO, "path": _PATH},
        ["repo"],
    ),
    _tool(
        "diagnostics",
        "Report Python syntax errors for a tracked file, or for tracked Python files "
        "when path is empty. Uses the stdlib parser. Other suffixes have no local checker. "
        "Refuses a gitignored path.",
        {"repo": _REPO, "path": _PATH},
        ["repo"],
    ),
    _tool(
        "create_file",
        "Create one new text file in an allowlisted repo. "
        "Refuses an existing path, a gitignored path, an office file, and a secret filename. "
        "Use the document tools for docx, pdf, pptx, and xlsx.",
        {
            "repo": _REPO,
            "path": _PATH,
            "text": {"type": "string", "description": "UTF-8 text to write."},
        },
        ["repo", "path", "text"],
    ),
]

EDIT_NAMES = {
    "run_shell",
    "apply_patch",
    "git_status",
    "git_diff",
    "diagnostics",
    "create_file",
}


def _local_env() -> Dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", ""),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": "C.UTF-8",
        "GIT_TERMINAL_PROMPT": "0",
        "GCM_INTERACTIVE": "never",
    }


def _scrub(root: Path, text: str) -> str:
    home = str(Path.home())
    cleaned = text.replace(str(root.resolve()), ".")
    if home and home != "/":
        cleaned = cleaned.replace(home, "~")
    return cleaned


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…"


def _git(root: Path, args: Sequence[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.autocrlf=false"] + list(args),
        capture_output=True,
        check=False,
        env=_local_env(),
        timeout=20,
    )


def _git_text(root: Path, args: Sequence[str]) -> str:
    try:
        proc = _git(root, args)
    except subprocess.TimeoutExpired as exc:
        raise IndexError_("Command timed out.") from exc
    text = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        raise IndexError_(err or "git failed ({0}).".format(proc.returncode))
    return _scrub(root, text)


def _root_of(roots: List[Dict[str, str]], repo_id: str) -> Path:
    from roots import root_by_id

    return Path(root_by_id(roots, repo_id)["path"])


def git_status(roots: List[Dict[str, str]], repo_id: str) -> str:
    root = _root_of(roots, repo_id)
    text = _git_text(root, ["status", "--porcelain=v1"])
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return "Clean worktree."
    if len(lines) > 200:
        lines = lines[:200] + ["…"]
    return "\n".join(lines)


def git_diff(roots: List[Dict[str, str]], repo_id: str, rel_path: str = "") -> str:
    root = _root_of(roots, repo_id)
    args: List[str] = []
    if rel_path:
        _root, _candidate, rel = locate(roots, repo_id, rel_path)
        screen_existing_file(root, repo_id, rel)
        if _candidate.is_file() or not _candidate.exists():
            tracked = git_ls_files(root)
            if _candidate.exists() and rel not in tracked:
                raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
        args = ["--", rel]
    if args:
        unstaged = _git_text(root, ["diff", "--", args[-1]])
        staged = _git_text(root, ["diff", "--cached", "--", args[-1]])
    else:
        unstaged = _git_text(root, ["diff"])
        staged = _git_text(root, ["diff", "--cached"])
    chunks = []
    if unstaged.strip():
        chunks.append("unstaged\n" + unstaged.strip())
    if staged.strip():
        chunks.append("staged\n" + staged.strip())
    if not chunks:
        return "No diff."
    return _clip("\n\n".join(chunks), _DIFF_OUT)


def _check_python(candidate: Path, rel: str) -> str:
    try:
        source = candidate.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "{0}: not utf-8.".format(rel)
    try:
        ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return "{0}:{1}: {2}".format(rel, exc.lineno or 1, exc.msg)
    return "{0}: no syntax errors".format(rel)


def diagnostics(roots: List[Dict[str, str]], repo_id: str, rel_path: str = "") -> str:
    if rel_path:
        _root, candidate, rel = require_tracked(roots, repo_id, rel_path)
        if not rel.lower().endswith(".py"):
            suffix = Path(rel).suffix.lower() or "(none)"
            return "No local checker for {0}.".format(suffix)
        return _check_python(candidate, rel)
    root = _root_of(roots, repo_id)
    python_files = [rel for rel in sorted(git_ls_files(root)) if rel.lower().endswith(".py")]
    python_files = python_files[:40]
    if not python_files:
        return "No tracked Python files."
    notes = []
    for rel in python_files:
        candidate = root / rel
        if not candidate.is_file():
            continue
        try:
            size = candidate.stat().st_size
        except OSError:
            continue
        if size > 8 * 1024 * 1024:
            notes.append("{0}: too large.".format(rel))
            continue
        note = _check_python(candidate, rel)
        if not note.endswith("no syntax errors"):
            notes.append(note)
    if not notes:
        noun = "file" if len(python_files) == 1 else "files"
        return "No syntax errors in {0} Python {1}.".format(len(python_files), noun)
    return "\n".join(notes)


def _refuse_name(rel: str) -> None:
    name = Path(rel).name
    suffix = Path(rel).suffix.lower()
    if name in _SECRET_NAMES or suffix in _SECRET_SUFFIXES:
        raise IndexError_("That filename is refused.")
    if suffix in _OFFICE or suffix == ".pdf":
        raise IndexError_("Use a document tool for {0} files.".format(suffix))
    if suffix in SKIP_SUFFIXES:
        raise IndexError_("That file type is refused.")


def create_file(roots: List[Dict[str, str]], repo_id: str, rel_path: str, text: str) -> str:
    if text is None:
        text = ""
    text = str(text)
    if "\0" in text:
        raise IndexError_("Text must not contain NUL.")
    if len(text) > _FILE_MAX:
        raise IndexError_("Text is too large.")
    _refuse_name(rel_path.replace("\\", "/"))
    _root, candidate, rel = require_new(roots, repo_id, rel_path)
    _refuse_name(rel)

    def save(tmp: Path) -> None:
        tmp.write_text(text, encoding="utf-8")

    from documents import _atomic

    _atomic(candidate, save)
    return "Created {0}.".format(rel)


def _diff_path(raw: str) -> str:
    text = raw.strip()
    if "\t" in text:
        text = text.split("\t", 1)[0].strip()
    if text == "/dev/null":
        return ""
    if len(text) >= 2 and text[1] == "/" and text[0] in ("a", "b"):
        text = text[2:]
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    return text


def _paths_from_git_line(line: str) -> List[str]:
    rest = line[len("diff --git ") :]
    marker = rest.rfind(" b/")
    if marker < 0 or not rest.startswith("a/"):
        raise IndexError_("Patch path could not be read.")
    found = []
    for path in (rest[2:marker], rest[marker + 3 :]):
        if path and path != "/dev/null":
            found.append(path)
    return found


def _patch_paths(patch: str) -> List[str]:
    if "GIT binary patch" in patch or "\nBinary files " in "\n" + patch:
        raise IndexError_("Binary patches are refused.")
    found: List[str] = []
    seen = set()
    for line in patch.splitlines():
        if line.startswith(("deleted file mode", "rename from ", "rename to ")):
            raise IndexError_("Patches that delete or rename files are refused.")
        paths: List[str] = []
        if line.startswith("diff --git "):
            paths.extend(_paths_from_git_line(line))
        elif line.startswith("--- ") or line.startswith("+++ "):
            one = _diff_path(line[4:])
            if one:
                paths.append(one)
        for path in paths:
            if path not in seen:
                seen.add(path)
                found.append(path)
    if not found:
        raise IndexError_("Patch has no file paths.")
    return found


def _guard_patch_path(roots: List[Dict[str, str]], repo_id: str, rel_path: str) -> None:
    root, candidate, rel = locate(roots, repo_id, rel_path)
    from repo_files import _ignored

    if _ignored(root, rel):
        raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
    if candidate.exists():
        if not candidate.is_file():
            raise IndexError_("Not a file: {0}".format(rel_path))
        if rel not in git_ls_files(root):
            raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
        return
    parent = candidate.parent
    if not parent.is_dir():
        raise IndexError_("Parent directory is missing: {0}".format(rel_path))


def apply_patch(roots: List[Dict[str, str]], repo_id: str, patch: str) -> str:
    text = "" if patch is None else str(patch)
    if len(text) > _PATCH_MAX:
        raise IndexError_("Patch is too large.")
    if not text.endswith("\n"):
        text += "\n"
    paths = _patch_paths(text)
    for rel_path in paths:
        _guard_patch_path(roots, repo_id, rel_path)
    root = _root_of(roots, repo_id)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".diff", delete=False)
    try:
        handle.write(text)
        handle.close()
        checked = _git(root, ["apply", "--check", "--whitespace=nowarn", handle.name])
        if checked.returncode != 0:
            err = checked.stderr.decode("utf-8", errors="replace").strip()
            raise IndexError_(_clip(err or "Patch did not apply.", 500))
        applied = _git(root, ["apply", "--whitespace=nowarn", handle.name])
        if applied.returncode != 0:
            err = applied.stderr.decode("utf-8", errors="replace").strip()
            raise IndexError_(_clip(err or "Patch did not apply.", 500))
    finally:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
    return "Applied a patch to {0}.".format(", ".join(paths))


def _no_operators(command: str) -> None:
    if any(op in command for op in _OPERATORS):
        raise IndexError_("One command only. Shell operators are refused.")
    if "://" in command or "git@" in command:
        raise IndexError_("Network commands are refused.")


def _operands(argv: Sequence[str]) -> List[str]:
    found = []
    for arg in argv[1:]:
        if arg == "--":
            continue
        if arg.startswith("-"):
            if "/" in arg or ".." in arg or "://" in arg:
                raise IndexError_("Command flags cannot name a path.")
            if "ignore" in arg.lower() or arg in {"--no-index", "--ext-diff", "--textconv"}:
                raise IndexError_("That option is refused.")
            continue
        if _NUMBER.match(arg):
            continue
        found.append(arg)
    return found


def _operand_path(token: str) -> str:
    if ":" in token:
        _left, right = token.split(":", 1)
        if right:
            return right
    return token


def run_shell(roots: List[Dict[str, str]], repo_id: str, command: str) -> str:
    text = "" if command is None else str(command).strip()
    if not text or len(text) > _SHELL_MAX:
        raise IndexError_("Command is required.")
    _no_operators(text)
    try:
        argv = shlex.split(text, posix=True)
    except ValueError as exc:
        raise IndexError_("Command could not be parsed.") from exc
    if not argv or len(argv) > 24:
        raise IndexError_("Command is required.")
    if "/" in argv[0] or argv[0].startswith("."):
        raise IndexError_("Command name must be a bare program name.")
    base = argv[0]
    if base in _NETWORK:
        raise IndexError_("Network commands are refused.")
    if base in _INTERPRETERS:
        raise IndexError_("Inline programs are refused.")
    root = _root_of(roots, repo_id)
    if base == "git":
        sub = ""
        for arg in argv[1:]:
            if arg.startswith("-"):
                if "ignore" in arg.lower() or arg in {"--no-index", "--ext-diff", "--textconv"}:
                    raise IndexError_("That option is refused.")
                if arg == "-c" or arg.startswith("--config"):
                    raise IndexError_("That git command is refused.")
                continue
            sub = arg
            break
        if sub not in _GIT:
            raise IndexError_("That git command is refused.")
        for token in _operands(argv):
            screen_existing_file(root, repo_id, _operand_path(token))
        cmd = ["git", "-C", str(root), "-c", "core.autocrlf=false"] + argv[1:]
    elif base in {"ls", "pwd", "cat", "head", "tail", "wc"}:
        operands = _operands(argv)
        if base == "pwd" and operands:
            raise IndexError_("Command is not allowed.")
        if base in _READS and not operands:
            raise IndexError_("A tracked file path is required.")
        for token in operands:
            path = _operand_path(token)
            if base in _READS:
                require_tracked(roots, repo_id, path)
            else:
                screen_existing_file(root, repo_id, path)
        if base == "pwd":
            return "exit 0\n."
        cmd = argv
    else:
        raise IndexError_("Command is not allowed.")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            check=False,
            env=_local_env(),
            timeout=15,
        )
    except subprocess.TimeoutExpired as exc:
        raise IndexError_("Command timed out.") from exc
    out = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace")
    body = _scrub(root, out + (("\n" + err) if err else ""))
    return "exit {0}\n{1}".format(proc.returncode, _clip(body.strip(), _OUT))


def run_edit_tool(
    name: str, arguments: Optional[Dict[str, Any]], roots: List[Dict[str, str]]
) -> str:
    args = arguments or {}
    repo = str(args.get("repo") or "")
    if name == "run_shell":
        return run_shell(roots, repo, str(args.get("command") or ""))
    if name == "apply_patch":
        return apply_patch(roots, repo, str(args.get("patch") or ""))
    if name == "git_status":
        return git_status(roots, repo)
    if name == "git_diff":
        return git_diff(roots, repo, str(args.get("path") or ""))
    if name == "diagnostics":
        return diagnostics(roots, repo, str(args.get("path") or ""))
    if name == "create_file":
        return create_file(roots, repo, str(args.get("path") or ""), str(args.get("text") or ""))
    raise IndexError_("Unknown tool: {0}".format(name))
