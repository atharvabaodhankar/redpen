import io
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

MAX_TARBALL_BYTES = 50 * 1024 * 1024  # shortcut: bigger repos get a diff-only review
# Cloud Run's /tmp lives in memory, so the unpacked size is what can crash the instance.
MAX_UNPACKED_BYTES = 300 * 1024 * 1024


class TooLarge(Exception):
    pass


@dataclass
class Edit:
    """A suggested change: `text` replaces lines line..end_line of the file."""

    path: str
    line: int
    end_line: int
    text: str


def _safe_member(member: tarfile.TarInfo, dest: str) -> tarfile.TarInfo | None:
    """Python's "data" filter, but skip unsafe entries (links out of the repo, devices)
    instead of failing the whole checkout because of one of them."""
    try:
        return tarfile.data_filter(member, dest)
    except tarfile.FilterError:
        return None


class Workspace:
    """The PR's head commit unpacked in a temp directory. Use as a context manager."""

    def __init__(self, tarball: bytes):
        if len(tarball) > MAX_TARBALL_BYTES:
            raise TooLarge(f"{len(tarball)} bytes")
        with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tar:
            members = tar.getmembers()
            if sum(m.size for m in members) > MAX_UNPACKED_BYTES:
                raise TooLarge("unpacks to more than the limit")
            self._tmp = tempfile.mkdtemp(prefix="redpen-")
            tar.extractall(self._tmp, members=members, filter=_safe_member)
        # GitHub wraps everything in one top-level "owner-repo-sha/" folder.
        entries = list(Path(self._tmp).iterdir())
        self.root = entries[0] if len(entries) == 1 and entries[0].is_dir() else Path(self._tmp)

    def resolve(self, rel: str) -> Path:
        """A path inside the workspace; refuses anything that escapes it."""
        path = (self.root / rel).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError(f"path outside repository: {rel}")
        return path

    def edit(self, change: Edit) -> None:
        """Do what GitHub's "Commit suggestion" button would do."""
        path = self.resolve(change.path)
        lines = path.read_text(encoding="utf-8").split("\n")
        if not 1 <= change.line <= change.end_line <= len(lines):
            raise ValueError(f"no lines {change.line}-{change.end_line} in {change.path}")
        lines[change.line - 1 : change.end_line] = change.text.rstrip().split("\n")
        path.write_text("\n".join(lines), encoding="utf-8")

    def close(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
