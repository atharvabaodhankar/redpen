"""redpen-admin: manage the allowlist, global pause and spending caps.

Uses the same store as the service, so point it at Firestore:
REDPEN_STORE_BACKEND=firestore REDPEN_GCP_PROJECT=<project> uv run redpen-admin status
"""

import argparse
import asyncio

from redpen.config import get_settings
from redpen.store import make_store


async def run(args: argparse.Namespace, store) -> str:
    config = await store.get_config()
    allow = set(config["allowlist"])
    match args.cmd:
        case "allow":
            await store.update_config(allowlist=sorted(allow | {args.owner}))
        case "disallow":
            await store.update_config(allowlist=sorted(allow - {args.owner}))
        case "pause" | "resume":
            await store.update_config(paused=args.cmd == "pause")
        case "cap":
            if args.owner == "default":
                await store.update_config(default_cap_usd=args.usd)
            else:
                await store.set_cap(args.owner, args.usd)
    config = await store.get_config()
    lines = [
        f"paused: {config['paused']}",
        f"default cap: ${config['default_cap_usd']:.2f}/month",
        "allowlist:",
    ]
    for owner in config["allowlist"]:
        spent, cap = await store.spent_usd(owner), await store.cap_usd(owner)
        lines.append(f"  {owner}: ${spent:.4f} of ${cap:.2f} this month")
    return "\n".join(lines)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="redpen-admin", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="show settings and this month's spend")
    for name in ("allow", "disallow"):
        sub.add_parser(name, help=f"{name} a GitHub user or org").add_argument("owner")
    sub.add_parser("pause", help="stop all reviews")
    sub.add_parser("resume", help="start reviews again")
    cap = sub.add_parser("cap", help="monthly cap in USD for an owner, or 'default'")
    cap.add_argument("owner")
    cap.add_argument("usd", type=float)
    return p


def main() -> None:
    settings = get_settings()
    print(
        asyncio.run(
            run(parser().parse_args(), make_store(settings.store_backend, settings.gcp_project))
        )
    )
