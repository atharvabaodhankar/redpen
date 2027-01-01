import io
import shutil
import tarfile
import tempfile
from pathlib import Path

MAX_TARBALL_BYTES = 50 * 1024 * 1024  # shortcut: bigger repos get a diff-only review
# Cloud Run's /tmp lives in memory, so the unpacked size is what can crash the instance.
MAX_UNPACKED_BYTES = 300 * 1024 * 1024


class TooLarge(Exception):
    pass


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

    def close(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
