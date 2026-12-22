"""Shared state: allowlist, pause switches, spending and review history.

Firestore in production, memory in tests and local runs.
"""

import time
from datetime import UTC, datetime
from typing import Any

MAX_MEMORIES = 40  # per repo; oldest drop off so the prompt stays small


def month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def _owner_month(key: str) -> tuple[str, str]:
    owner, _, when = key.rpartition("__")
    return owner, when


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
        self.paused: dict[str, tuple[str, int]] = {}
        self.repos: dict[str, dict] = {}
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

    async def all_spend(self) -> dict[tuple[str, str], float]:
        """Everything ever spent, by account and month."""
        return {_owner_month(key): usd for key, usd in self.spend.items()}

    async def pr_paused(self, repo: str, number: int) -> bool:
        return pr_key(repo, number) in self.paused

    async def set_pr_paused(self, repo: str, number: int, paused: bool) -> None:
        self.paused.pop(pr_key(repo, number), None)
        if paused:
            self.paused[pr_key(repo, number)] = (repo, number)

    async def paused_prs(self) -> list[tuple[str, int]]:
        return sorted(self.paused.values())

    async def repo_settings(self, repo: str) -> dict:
        return dict(self.repos.get(repo, {}))

    async def all_repo_settings(self) -> dict[str, dict]:
        return dict(self.repos)

    async def set_repo_settings(self, repo: str, **fields) -> None:
        self.repos[repo] = self.repos.get(repo, {}) | fields

    async def start_review(self, entry: dict) -> str:
        """Save a review as running and return its id."""
        review_id = str(len(self.reviews) + 1)
        self.reviews.append({"id": review_id, "at": time.time(), "status": "running", **entry})
        return review_id

    async def finish_review(self, review_id: str, fields: dict) -> None:
        self.reviews[int(review_id) - 1] |= fields

    async def review(self, review_id: str) -> dict | None:
        return next((r for r in self.reviews if r["id"] == review_id), None)

    async def recent_reviews(self, limit: int = 50, since: float = 0) -> list[dict]:
        found = [r for r in self.reviews if r["at"] >= since]
        return sorted(found, key=lambda r: r["at"], reverse=True)[:limit]

    async def pr_reviews(self, repo: str, number: int) -> list[dict]:
        return [r for r in self.reviews if (r["repo"], r["number"]) == (repo, number)]

    async def memories(self, repo: str) -> list[str]:
        return list(self.memory.get(repo, []))

    async def add_memory(self, repo: str, note: str) -> None:
        notes = [n for n in self.memory.get(repo, []) if n != note] + [note]
        self.memory[repo] = notes[-MAX_MEMORIES:]

    async def forget(self, repo: str, note: str) -> None:
        self.memory[repo] = [n for n in self.memory.get(repo, []) if n != note]

    async def all_memories(self) -> dict[str, list[str]]:
        return {repo: list(notes) for repo, notes in self.memory.items() if notes}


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

    async def all_spend(self) -> dict[tuple[str, str], float]:
        docs = self.db.collection("spend").stream()
        return {_owner_month(d.id): d.to_dict()["usd"] async for d in docs}

    async def pr_paused(self, repo: str, number: int) -> bool:
        snap = await self.db.collection("paused_prs").document(pr_key(repo, number)).get()
        return snap.exists

    async def set_pr_paused(self, repo: str, number: int, paused: bool) -> None:
        doc = self.db.collection("paused_prs").document(pr_key(repo, number))
        await (doc.set({"repo": repo, "number": number}) if paused else doc.delete())

    async def paused_prs(self) -> list[tuple[str, int]]:
        docs = [d.to_dict() async for d in self.db.collection("paused_prs").stream()]
        return sorted((d["repo"], d["number"]) for d in docs)

    async def repo_settings(self, repo: str) -> dict:
        snap = await self.db.collection("repos").document(repo.replace("/", "__")).get()
        return snap.to_dict() or {}

    async def all_repo_settings(self) -> dict[str, dict]:
        docs = [d.to_dict() async for d in self.db.collection("repos").stream()]
        return {d["repo"]: d for d in docs}

    async def set_repo_settings(self, repo: str, **fields) -> None:
        doc = self.db.collection("repos").document(repo.replace("/", "__"))
        await doc.set({"repo": repo, **fields}, merge=True)

    async def start_review(self, entry: dict) -> str:
        _, doc = await self.db.collection("reviews").add(
            {"at": time.time(), "status": "running", **entry}
        )
        return doc.id

    async def finish_review(self, review_id: str, fields: dict) -> None:
        await self.db.collection("reviews").document(review_id).set(fields, merge=True)

    async def review(self, review_id: str) -> dict | None:
        snap = await self.db.collection("reviews").document(review_id).get()
        return snap.to_dict() | {"id": snap.id} if snap.exists else None

    async def recent_reviews(self, limit: int = 50, since: float = 0) -> list[dict]:
        q = self.db.collection("reviews").where(filter=self._fs.FieldFilter("at", ">=", since))
        q = q.order_by("at", direction="DESCENDING").limit(limit)
        return [d.to_dict() | {"id": d.id} async for d in q.stream()]

    async def pr_reviews(self, repo: str, number: int) -> list[dict]:
        q = self.db.collection("reviews")
        for name, value in (("repo", repo), ("number", number)):
            q = q.where(filter=self._fs.FieldFilter(name, "==", value))
        return [d.to_dict() async for d in q.stream()]

    async def memories(self, repo: str) -> list[str]:
        snap = await self.db.collection("memory").document(repo.replace("/", "__")).get()
        return (snap.to_dict() or {}).get("notes", [])

    async def add_memory(self, repo: str, note: str) -> None:
        # shortcut: read-modify-write; two notes saved at the same instant can lose one.
        notes = [n for n in await self.memories(repo) if n != note] + [note]
        doc = self.db.collection("memory").document(repo.replace("/", "__"))
        await doc.set({"repo": repo, "notes": notes[-MAX_MEMORIES:]})

    async def forget(self, repo: str, note: str) -> None:
        doc = self.db.collection("memory").document(repo.replace("/", "__"))
        await doc.set({"repo": repo, "notes": self._fs.ArrayRemove([note])}, merge=True)

    async def all_memories(self) -> dict[str, list[str]]:
        docs = [d.to_dict() async for d in self.db.collection("memory").stream()]
        return {d["repo"]: d["notes"] for d in docs if d["notes"]}


def make_store(backend: str, project: str = ""):
    if backend == "firestore":
        return FirestoreStore(project)
    return MemoryStore()
