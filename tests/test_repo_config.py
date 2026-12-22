from redpen.repo_config import dashboard_config, parse_config


def test_defaults_when_missing_or_broken():
    assert parse_config(None).enabled
    assert parse_config("[not: a mapping").enabled
    assert parse_config("- a list").skip_drafts


def test_reads_fields_and_extends_ignore():
    cfg = parse_config(
        "enabled: false\nskip_drafts: false\nignore: ['docs/*']\ninstructions: Use tabs"
    )
    assert not cfg.enabled and not cfg.skip_drafts
    assert cfg.instructions == "Use tabs"
    assert cfg.ignores("docs/a.md") and cfg.ignores("uv.lock") and not cfg.ignores("app.py")


def test_dashboard_settings_come_first_then_the_file():
    defaults = {"review": {"when": "open", "ignore": ["docs/*"], "instructions": "Be kind"}}
    assert dashboard_config({}, {}).when == "push"
    base = dashboard_config(defaults, {})
    cfg = parse_config("skip_drafts: false\nignore: ['*.svg']\ninstructions: Use tabs", base)
    assert cfg.when == "open" and not cfg.skip_drafts
    assert cfg.instructions == "Be kind\nUse tabs"
    assert cfg.ignores("docs/a.md") and cfg.ignores("a.svg") and cfg.ignores("uv.lock")
    own = dashboard_config(defaults, {"enabled": False, "review": {"post": "must_fix"}})
    assert own.post == "must_fix" and own.when == "push" and own.instructions == ""
    assert not parse_config("enabled: true", own).enabled  # the dashboard switch wins
