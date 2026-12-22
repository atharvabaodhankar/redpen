import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class FileDiff:
    path: str
    patch: str = ""
    added: set[int] = field(default_factory=set)  # new-file lines added by the PR
    commentable: set[int] = field(default_factory=set)  # new-file lines GitHub accepts comments on
    deleted: bool = False


def parse_diff(diff: str) -> list[FileDiff]:
    """Split a unified diff into files and record which new-file lines it shows."""
    files: list[FileDiff] = []
    current: FileDiff | None = None
    line_no = 0
    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            current = FileDiff(path=raw.split(" b/", 1)[-1])
            files.append(current)
            continue
        if current is None:
            continue
        current.patch += raw + "\n"
        if raw.startswith("+++ "):
            if raw == "+++ /dev/null":
                current.deleted = True
            continue
        if raw.startswith(("--- ", "index ", "new file", "deleted file", "similarity", "rename ")):
            continue
        if m := HUNK_RE.match(raw):
            line_no = int(m.group(1))
            continue
        if raw.startswith("+"):
            current.added.add(line_no)
            current.commentable.add(line_no)
            line_no += 1
        elif raw.startswith(" "):
            current.commentable.add(line_no)
            line_no += 1
    return files
