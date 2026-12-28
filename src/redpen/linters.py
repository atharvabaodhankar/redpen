"""Run linters on changed files, keeping only rules that point at likely bugs."""

import asyncio
import json
import shutil
from pathlib import Path

# Pyflakes (F), bugbear (B) and syntax errors (E9): real problems, not style.
RUFF_RULES = "F,B,E9"
ESLINT_RULES = {
    rule: "error"
    for rule in (
        "no-undef",
        "no-unreachable",
        "no-dupe-keys",
        "no-self-compare",
        "use-isnan",
        "valid-typeof",
        "no-unsafe-finally",
        "no-cond-assign",
        "no-fallthrough",
        "no-unsafe-negation",
        "no-constant-binary-expression",
        "no-loss-of-precision",
    )
}
JS = {".js", ".jsx", ".mjs", ".cjs"}  # shortcut: TypeScript needs a parser plugin; tsc covers it


async def _run(*cmd: str, cwd: Path) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
    except TimeoutError:
        proc.kill()
        return ""
    return out.decode(errors="replace")


async def ruff(root: Path, paths: list[str]) -> list[str]:
    files = [p for p in paths if p.endswith(".py")]
    if not files or not shutil.which("ruff"):
        return []
    out = await _run(
        "ruff",
        "check",
        "--isolated",
        "--select",
        RUFF_RULES,
        "--output-format",
        "json",
        "--no-cache",
        "--",
        *files,
        cwd=root,
    )
    return [
        f"{d['filename'].removeprefix(str(root) + '/')}:{d['location']['row']} "
        f"ruff {d['code']}: {d['message']}"
        for d in json.loads(out or "[]")
    ]


async def eslint(root: Path, paths: list[str]) -> list[str]:
    files = [p for p in paths if Path(p).suffix in JS]
    if not files or not shutil.which("eslint"):
        return []
    out = await _run(
        "eslint",
        "--no-config-lookup",
        "--format",
        "json",
        "--rule",
        json.dumps(ESLINT_RULES),
        "--",
        *files,
        cwd=root,
    )
    return [
        f"{Path(r['filePath']).relative_to(root)}:{m.get('line', 0)} "
        f"eslint {m.get('ruleId')}: {m['message']}"
        for r in json.loads(out or "[]")
        for m in r["messages"]
    ]


async def lint(root: Path, paths: list[str]) -> list[str]:
    results = await asyncio.gather(ruff(root, paths), eslint(root, paths))
    return [line for lines in results for line in lines]
