from redpen.tools import make_tools
from redpen.workspace import Workspace
from tests.helpers import make_tarball

FILES = {"app.py": "def avg(xs):\n    return sum(xs) / len(xs)\n", "use.py": "avg([])\n"}


def tools(ws):
    return {t.name: t for t in make_tools(ws)}


def test_tools_read_search_list_callers():
    with Workspace(make_tarball(FILES)) as ws:
        t = tools(ws)
        assert "2:     return sum(xs) / len(xs)" in t["read_file"].invoke({"path": "app.py"})
        assert (
            t["search_code"].invoke({"pattern": r"len\("}) == "app.py:2: return sum(xs) / len(xs)"
        )
        assert t["list_dir"].invoke({}) == "app.py\nuse.py"
        assert t["callers"].invoke({"function_name": "avg"}) == "use.py:1 in <module>"


def test_tools_refuse_escaping_paths_and_bad_regex():
    with Workspace(make_tarball(FILES)) as ws:
        t = tools(ws)
        assert t["read_file"].invoke({"path": "../../etc/passwd"}).startswith("error")
        assert t["search_code"].invoke({"pattern": "("}).startswith("error")
        assert t["search_code"].invoke({"pattern": "x", "path_glob": "../*"}).startswith("error")
