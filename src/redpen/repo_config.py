import logging
from dataclasses import dataclass, field, replace
from fnmatch import fnmatch

import yaml

log = logging.getLogger(__name__)

CONFIG_PATH = ".redpen.yml"
DEFAULT_IGNORE = ["*.lock", "*-lock.json", "*.min.js", "*.snap", "dist/*", "vendor/*"]


WHEN = ("push", "open", "ask")  # review every push, once when the PR opens, or only when asked
POST = ("nice_to_have", "should_fix", "must_fix")  # the least serious finding worth a comment


@dataclass
class RepoConfig:
    enabled: bool = True
    when: str = "push"
    post: str = "nice_to_have"
    skip_drafts: bool = True
    proofs: bool = True
    fail_check: bool = True  # a must-fix finding fails the PR's redpen check
    ignore: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))
    instructions: str = ""  # team habits the reviewer should respect

    def ignores(self, path: str) -> bool:
        return any(fnmatch(path, pattern) for pattern in self.ignore)


def dashboard_config(config: dict, repo: dict) -> RepoConfig:
    """What the dashboard says: the repo's own settings, or else the defaults for every repo."""
    saved = repo.get("review") or config.get("review") or {}
    cfg = RepoConfig(**saved | {"enabled": repo.get("enabled", True)})
    cfg.ignore = [*DEFAULT_IGNORE, *saved.get("ignore", [])]
    return cfg


def parse_config(text: str | None, base: RepoConfig | None = None) -> RepoConfig:
    """Read .redpen.yml on top of the dashboard's settings. A broken file changes nothing."""
    base = base or RepoConfig()
    if not text:
        return base
    try:
        data = yaml.safe_load(text) or {}
        if not isinstance(data, dict):
            raise ValueError("top level must be a mapping")
        return replace(
            base,
            enabled=base.enabled and bool(data.get("enabled", True)),
            skip_drafts=bool(data.get("skip_drafts", base.skip_drafts)),
            ignore=[*base.ignore, *(str(p) for p in data.get("ignore", []) or [])],
            instructions="\n".join(
                filter(None, [base.instructions, str(data.get("instructions", ""))])
            ),
        )
    except (yaml.YAMLError, ValueError, TypeError) as e:
        log.warning("bad %s, ignoring it: %s", CONFIG_PATH, e)
        return base
