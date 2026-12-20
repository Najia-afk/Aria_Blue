from aria_mind.operator_profile import load_operator_profile, render_operator_profile


def test_operator_profile_defaults_keep_najia(monkeypatch):
    monkeypatch.delenv("ARIA_CREATOR_NAME", raising=False)
    monkeypatch.delenv("ARIA_OPERATOR_NAME", raising=False)

    profile = load_operator_profile()

    assert profile.creator_name == "Najia"
    assert profile.operator_name == "Najia"


def test_operator_profile_renders_instance_values(monkeypatch):
    monkeypatch.setenv("ARIA_CREATOR_NAME", "Ada")
    monkeypatch.setenv("ARIA_OPERATOR_NAME", "Grace")
    monkeypatch.setenv("ARIA_OPERATOR_TIMEZONE", "UTC")

    text = render_operator_profile(
        "# {{ operator.name }}\nCreator: {{ creator.name }}\nTimezone: {{ operator.timezone }}"
    )

    assert text == "# Grace\nCreator: Ada\nTimezone: UTC"
