from redpen.admin import parser, run
from redpen.store import MemoryStore


async def test_allow_cap_pause_flow():
    store = MemoryStore()
    p = parser()
    await run(p.parse_args(["allow", "alice"]), store)
    await run(p.parse_args(["cap", "alice", "2.5"]), store)
    await run(p.parse_args(["cap", "default", "0.5"]), store)
    out = await run(p.parse_args(["pause"]), store)
    assert "paused: True" in out and "alice: $0.0000 of $2.50" in out
    assert (await store.get_config())["default_cap_usd"] == 0.5
    await run(p.parse_args(["disallow", "alice"]), store)
    assert (await store.get_config())["allowlist"] == []
