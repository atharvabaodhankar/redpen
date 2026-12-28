"""Tools the review agent uses to look around the repository."""

import re

from langchain_core.tools import tool

from redpen.code_index import SKIP_DIRS, find_callers
from redpen.workspace import Workspace

MAX_LINES = 400
MAX_HITS = 50


def make_tools(ws: Workspace) -> list:
    @tool
    def read_file(path: str, start_line: int = 1, end_line: int = 200) -> str:
        """Read lines of a file in the repository (at the PR's head commit), numbered."""
        try:
            lines = ws.resolve(path).read_text(errors="replace").splitlines()
        except (ValueError, OSError) as e:
            return f"error: {e}"
        start = max(start_line, 1)
        end = min(end_line, start + MAX_LINES - 1, len(lines))
        body = "\n".join(f"{n}: {lines[n - 1]}" for n in range(start, end + 1))
        return f"{path} lines {start}-{end} of {len(lines)}\n{body}"

    @tool
    def search_code(pattern: str, path_glob: str = "**/*") -> str:
        """Search file contents with a regular expression. Returns path:line: text matches."""
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return f"error: bad pattern: {e}"
        if ".." in path_glob or path_glob.startswith("/"):
            return "error: path_glob must stay inside the repository"
        hits = []
        for p in ws.root.glob(path_glob):
            if not p.is_file() or SKIP_DIRS & set(p.parts) or p.stat().st_size > 1_000_000:
                continue
            for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{p.relative_to(ws.root)}:{n}: {line.strip()[:200]}")
                    if len(hits) >= MAX_HITS:
                        return "\n".join(hits) + "\n(more matches not shown)"
        return "\n".join(hits) or "no matches"

    @tool
    def list_dir(path: str = ".") -> str:
        """List files and folders in a directory of the repository."""
        try:
            d = ws.resolve(path)
            names = sorted(p.name + ("/" if p.is_dir() else "") for p in d.iterdir())
        except (ValueError, OSError) as e:
            return f"error: {e}"
        return "\n".join(n for n in names if n.rstrip("/") not in SKIP_DIRS)

    @tool
    def callers(function_name: str) -> str:
        """Find every place that calls a function, method or class (Python, JS, TS)."""
        return "\n".join(find_callers(ws.root, function_name)) or "no callers found"

    return [read_file, search_code, list_dir, callers]
