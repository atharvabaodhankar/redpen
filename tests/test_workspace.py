import os

import pytest

from redpen.workspace import Edit, Workspace
from tests.helpers import make_tarball


def test_unpacks_under_single_top_folder():
    with Workspace(make_tarball({"src/a.py": "x = 1\n"})) as ws:
        assert ws.resolve("src/a.py").read_text() == "x = 1\n"
        root = ws._tmp
    assert not os.path.exists(root)


def test_refuses_paths_outside():
    with Workspace(make_tarball({"a.py": ""})) as ws, pytest.raises(ValueError):
        ws.resolve("../../etc/passwd")


def test_skips_links_that_point_outside():
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        link = tarfile.TarInfo("o-r-abc/hosts")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/hosts"
        tar.addfile(link)
        data = b"x = 1\n"
        f = tarfile.TarInfo("o-r-abc/a.py")
        f.size = len(data)
        tar.addfile(f, io.BytesIO(data))
    with Workspace(buf.getvalue()) as ws:
        assert ws.resolve("a.py").read_text() == "x = 1\n"
        assert not ws.resolve("hosts").exists()


def test_refuses_archives_that_unpack_too_big(monkeypatch):
    import redpen.workspace as w

    monkeypatch.setattr(w, "MAX_UNPACKED_BYTES", 10)
    with pytest.raises(w.TooLarge):
        Workspace(make_tarball({"zeros.bin": "0" * 11}))


def test_edit_replaces_lines_like_a_github_suggestion():
    with Workspace(make_tarball({"a.py": "one\ntwo\nthree\n"})) as ws:
        ws.edit(Edit("a.py", 2, 3, "2\n2.5\n3\n"))
        assert ws.resolve("a.py").read_text() == "one\n2\n2.5\n3\n"
        with pytest.raises(ValueError, match="no lines"):
            ws.edit(Edit("a.py", 4, 9, "x"))
