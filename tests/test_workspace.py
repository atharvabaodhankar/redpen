import os

import pytest

from redpen.workspace import Workspace
from tests.helpers import make_tarball


def test_unpacks_under_single_top_folder():
    with Workspace(make_tarball({"src/a.py": "x = 1\n"})) as ws:
        assert ws.resolve("src/a.py").read_text() == "x = 1\n"
        root = ws._tmp
    assert not os.path.exists(root)


def test_refuses_paths_outside():
    with Workspace(make_tarball({"a.py": ""})) as ws, pytest.raises(ValueError):
        ws.resolve("../../etc/passwd")
