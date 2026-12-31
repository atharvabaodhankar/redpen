"""Shared state: allowlist, pause switches, spending and review history.

Firestore in production, memory in tests and local runs.
"""

import time
from datetime import UTC, datetime
from typing import Any

MAX_MEMORIES = 40  # per repo; oldest drop off so the prompt stays small


def month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def pr_key(repo: str, number: int) -> str:
    return f"{repo.replace('/', '__')}__{number}"


class MemoryStore:
    def __init__(self, allowlist=(), default_cap_usd: float = 1.0):
        self.config: dict[str, Any] = {
            "allowlist": list(allowlist),
            "paused": False,
            "default_cap_usd": default_cap_usd,
        }
        self.caps: dict[str, float] = {}
        self.spend: dict[str, float] = {}
        self.paused_prs: set[str] = set()
        self.reviews: list[dict] = []
        self.memory: dict[str, list[str]] = {}

    async def get_config(self) -> dict[str, Any]:
        return dict(self.config)

    async def update_config(self, **fields) -> None:
        self.config |= fields

    async def cap_usd(self, owner: str) -> float:
        return self.caps.get(owner, self.config["default_cap_usd"])

    async def set_cap(self, owner: str, usd: float) -> None:
        self.caps[owner] = usd

    async def spent_usd(self, owner: str) -> float:
        return self.spend.get(f"{owner}__{month()}", 0.0)

    async def add_spend(self, owner: str, usd: float) -> None:
        key = f"{owner}__{month()}"
        self.spend[key] = self.spend.get(key, 0.0) + usd

    async def pr_paused(self, repo: str, number: int) -> bool:
        return pr_key(repo, number) in self.paused_prs

    async def set_pr_paused(self, repo: str, number: int, paused: bool) -> None:
        (self.paused_prs.add if paused else self.paused_prs.discard)(pr_key(repo, number))

    async def record_review(self, entry: dict) -> None:
        self.reviews.append({"at": time.time(), **entry})

    async def recent_reviews(self, limit: int = 50) -> list[dict]:
        return sorted(self.reviews, key=lambda r: r["at"], reverse=True)[:limit]

    async def memories(self, repo: str) -> list[str]:
        return list(self.memory.get(repo, []))

    async def add_memory(self, repo: str, note: str) -> None:
        notes = [n for n in self.memory.get(repo, []) if n != note] + [note]
        self.memory[repo] = notes[-MAX_MEMORIES:]


class FirestoreStore:
    """Same interface as MemoryStore, backed by Firestore (Native mode)."""

    def __init__(self, project: str | None = None):
        from google.cloud import firestore

        self._fs = firestore
        self.db = firestore.AsyncClient(project=project or None)

    async def get_config(self) -> dict[str, Any]:
        snap = await self.db.collection("config").document("global").get()
        return {"allowlist": [], "paused": False, "default_cap_usd": 1.0} | (snap.to_dict() or {})

    async def update_config(self, **fields) -> None:
        await self.db.collection("config").document("global").set(fields, merge=True)

    async def cap_usd(self, owner: str) -> float:
        snap = await self.db.collection("accounts").document(owner).get()
        cap = (snap.to_dict() or {}).get("cap_usd")
        return cap if cap is not None else (await self.get_config())["default_cap_usd"]

    async def set_cap(self, owner: str, usd: float) -> None:
        await self.db.collection("accounts").document(owner).set({"cap_usd": usd}, merge=True)

    async def spent_usd(self, owner: str) -> float:
        snap = await self.db.collection("spend").document(f"{owner}__{month()}").get()
        return (snap.to_dict() or {}).get("usd", 0.0)

    async def add_spend(self, owner: str, usd: float) -> None:
        doc = self.db.collection("spend").document(f"{owner}__{month()}")
        await doc.set({"usd": self._fs.Increment(usd), "owner": owner}, merge=True)

    async def pr_paused(self, repo: str, number: int) -> bool:
        snap = await self.db.collection("paused_prs").document(pr_key(repo, number)).get()
        return snap.exists

    async def set_pr_paused(self, repo: str, number: int, paused: bool) -> None:
        doc = self.db.collection("paused_prs").document(pr_key(repo, number))
        await (doc.set({"repo": repo, "number": number}) if paused else doc.delete())

    async def record_review(self, entry: dict) -> None:
        await self.db.collection("reviews").add({"at": time.time(), **entry})

    async def recent_reviews(self, limit: int = 50) -> list[dict]:
        q = self.db.collection("reviews").order_by("at", direction="DESCENDING").limit(limit)
        return [d.to_dict() async for d in q.stream()]

    async def memories(self, repo: str) -> list[str]:
        snap = await self.db.collection("memory").document(repo.replace("/", "__")).get()
        return (snap.to_dict() or {}).get("notes", [])

    async def add_memory(self, repo: str, note: str) -> None:
        # shortcut: read-modify-write; two notes saved at the same instant can lose one.
        notes = [n for n in await self.memories(repo) if n != note] + [note]
        doc = self.db.collection("memory").document(repo.replace("/", "__"))
        await doc.set({"repo": repo, "notes": notes[-MAX_MEMORIES:]})


def make_store(backend: str, project: str = ""):
    if backend == "firestore":
        return FirestoreStore(project)
    return MemoryStore()
