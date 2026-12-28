"""Find functions and their callers with Tree-sitter (Python, JavaScript, TypeScript)."""

from functools import cache
from pathlib import Path

import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

GRAMMARS = {
    ".py": tree_sitter_python.language,
    ".js": tree_sitter_javascript.language,
    ".jsx": tree_sitter_javascript.language,
    ".mjs": tree_sitter_javascript.language,
    ".cjs": tree_sitter_javascript.language,
    ".ts": tree_sitter_typescript.language_typescript,
    ".tsx": tree_sitter_typescript.language_tsx,
}
CALLS = {"call": "function", "call_expression": "function", "new_expression": "constructor"}
FUNCTIONS = {
    "function_definition",
    "function_declaration",
    "method_definition",
    "generator_function_declaration",
    "class_definition",
    "class_declaration",
}
SKIP_DIRS = {".git", "node_modules", "dist", "build", "vendor", ".venv", "__pycache__"}
MAX_FILE_BYTES = 1_000_000


@cache
def parser_for(suffix: str) -> Parser | None:
    grammar = GRAMMARS.get(suffix)
    return Parser(Language(grammar())) if grammar else None


def parse(path: Path) -> Node | None:
    parser = parser_for(path.suffix)
    if parser is None or path.stat().st_size > MAX_FILE_BYTES:
        return None
    return parser.parse(path.read_bytes()).root_node


def callee_name(node: Node) -> str | None:
    """`f(...)`, `obj.f(...)` and `new F(...)` all give the last name."""
    target = node.child_by_field_name(CALLS[node.type])
    while target is not None and target.type in {"attribute", "member_expression"}:
        target = target.child_by_field_name(
            "attribute" if target.type == "attribute" else "property"
        )
    if target is not None and target.type in {"identifier", "property_identifier"}:
        return target.text.decode()
    return None


def function_name(node: Node) -> str:
    name = node.child_by_field_name("name")
    if name is not None:
        return name.text.decode()
    if node.type == "arrow_function" and node.parent and node.parent.type == "variable_declarator":
        return node.parent.child_by_field_name("name").text.decode()
    return "<anonymous>"


def enclosing_function(node: Node) -> Node | None:
    node = node.parent
    while node is not None:
        if node.type in FUNCTIONS or node.type == "arrow_function":
            return node
        node = node.parent
    return None


def walk(node: Node):
    yield node
    for child in node.children:
        yield from walk(child)


def source_files(root: Path):
    for path in root.rglob("*"):
        if path.suffix in GRAMMARS and path.is_file() and not SKIP_DIRS & set(path.parts):
            yield path


def find_callers(root: Path, name: str, limit: int = 30) -> list[str]:
    """Places that call `name`, as "path:line in function"."""
    hits = []
    for path in source_files(root):
        if name.encode() not in path.read_bytes():
            continue
        tree = parse(path)
        for node in walk(tree) if tree else ():
            if node.type in CALLS and callee_name(node) == name:
                fn = enclosing_function(node)
                where = function_name(fn) if fn else "<module>"
                hits.append(f"{path.relative_to(root)}:{node.start_point[0] + 1} in {where}")
                if len(hits) >= limit:
                    return hits
    return hits


def changed_functions(path: Path, lines: set[int]) -> list[tuple[str, int, int]]:
    """Innermost named functions that contain any of the given 1-based lines."""
    tree = parse(path) if path.is_file() else None
    found = {}
    for node in walk(tree) if tree else ():
        if node.type not in FUNCTIONS and node.type != "arrow_function":
            continue
        start, end = node.start_point[0] + 1, node.end_point[0] + 1
        if any(start <= ln <= end for ln in lines):
            found[function_name(node)] = (start, end)  # later (inner) nodes win
    return [(n, s, e) for n, (s, e) in found.items() if n != "<anonymous>"]
