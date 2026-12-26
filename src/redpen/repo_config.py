import logging
from dataclasses import dataclass, field
from fnmatch import fnmatch

import yaml

log = logging.getLogger(__name__)

CONFIG_PATH = ".redpen.yml"
DEFAULT_IGNORE = ["*.lock", "*-lock.json", "*.min.js", "*.snap", "dist/*", "vendor/*"]


@dataclass
class RepoConfig:
    enabled: bool = True
    skip_drafts: bool = True
    ignore: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))
    instructions: str = ""  # team habits the reviewer should respect

    def ignores(self, path: str) -> bool:
        return any(fnmatch(path, pattern) for pattern in self.ignore)


def parse_config(text: str | None) -> RepoConfig:
    """Read .redpen.yml. A broken file falls back to defaults instead of blocking reviews."""
    if not text:
        return RepoConfig()
    try:
        data = yaml.safe_load(text) or {}
        if not isinstance(data, dict):
            raise ValueError("top level must be a mapping")
        cfg = RepoConfig(
            enabled=bool(data.get("enabled", True)),
            skip_drafts=bool(data.get("skip_drafts", True)),
            instructions=str(data.get("instructions", "")),
        )
        cfg.ignore += [str(p) for p in data.get("ignore", []) or []]
        return cfg
    except (yaml.YAMLError, ValueError, TypeError) as e:
        log.warning("bad %s, using defaults: %s", CONFIG_PATH, e)
        return RepoConfig()
