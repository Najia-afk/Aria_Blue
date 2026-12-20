from aria_models.workspace import load_workspace, retention


def test_personal_assistant_retention_is_configured():
    catalog = load_workspace()
    policy = retention()

    assert policy["sessions"]["interactive_days"] >= 1
    assert policy["sessions"]["ghost_minutes"] >= 1
    assert policy["memories"]["semantic"] == "forever"
    assert policy["runs"]["lifetime"] == "forever"
    assert policy["tickets"]["lifetime"] == "forever"
    assert catalog["retention"] == policy
