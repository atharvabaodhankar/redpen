from redpen.repo_config import parse_config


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
