from pathlib import Path

from redpen.code_index import changed_functions, find_callers

PY = """\
import billing

def total(items):
    return sum(i.price for i in items)

class Cart:
    def checkout(self):
        return billing.charge(total(self.items))
"""

TS = """\
export const pay = (cart: Cart) => {
  const t = total(cart.items);
  return new Invoice(t);
};
"""


def write(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return tmp_path


def test_finds_callers_across_languages(tmp_path):
    root = write(tmp_path, {"cart.py": PY, "web/pay.ts": TS, "node_modules/x.js": "total()"})
    assert sorted(find_callers(root, "total")) == ["cart.py:8 in checkout", "web/pay.ts:2 in pay"]
    assert find_callers(root, "charge") == ["cart.py:8 in checkout"]
    assert find_callers(root, "Invoice") == ["web/pay.ts:3 in pay"]


def test_changed_functions(tmp_path):
    root = write(tmp_path, {"cart.py": PY})
    assert changed_functions(root / "cart.py", {4}) == [("total", 3, 4)]
    names = [n for n, *_ in changed_functions(root / "cart.py", {8})]
    assert names == ["Cart", "checkout"]
    assert changed_functions(root / "missing.py", {1}) == []
