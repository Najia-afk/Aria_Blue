import pytest

from tests.test_chat_activity_dom import open_chat
from tests.test_chat_activity_dom import page as page


@pytest.mark.parametrize("role", ["assistant", "swarm-0"])
def test_recorded_participants_keep_their_own_contributions(page, role):
    errors = open_chat(page, [
        {"role": role, "agent_id": "devops", "content": "Operations view"},
        {"role": role, "agent_id": "analyst", "content": "Data view"},
    ])
    assert page.locator("#chatMessages .message-role").all_text_contents() == [
        "Aria \u00b7 devops", "Aria \u00b7 analyst",
    ]
    assert [text.strip() for text in page.locator(
        "#chatMessages .message-content"
    ).all_text_contents()] == ["Operations view", "Data view"]
    assert errors == []


@pytest.mark.parametrize("agent_id", ["devops", None])
def test_same_participant_keeps_existing_assistant_merge(page, agent_id):
    errors = open_chat(page, [
        {"role": "assistant", "agent_id": agent_id, "content": "Interim"},
        {"role": "assistant", "agent_id": agent_id, "content": "Final"},
    ])
    assert page.locator("#chatMessages .message-content").all_text_contents() == ["Final\n"]
    expected_role = "Aria \u00b7 devops" if agent_id else "Aria"
    assert page.locator("#chatMessages .message-role").all_text_contents() == [expected_role]
    assert errors == []


def test_unknown_participant_boundary_and_literal_id(page):
    actor = '<img src=x onerror="alert(1)">'
    errors = open_chat(page, [
        {"role": "assistant", "content": "Legacy"},
        {"role": "assistant", "agent_id": actor, "content": "Recorded"},
    ])
    assert page.locator("#chatMessages .message-role").all_text_contents() == [
        "Aria", f"Aria \u00b7 {actor}",
    ]
    assert page.locator("#chatMessages .message-role img").count() == 0
    assert page.locator("#chatMessages .message-content").count() == 2
    assert errors == []


def test_participants_can_reuse_tool_ids_without_sharing_results(page):
    call = {"id": "call_1", "function": {"name": "lookup", "arguments": "{}"}}
    errors = open_chat(page, [
        {"role": "assistant", "agent_id": "devops", "content": "Operations", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "call_1", "content": "Operations result"},
        {"role": "assistant", "agent_id": "analyst", "content": "Data", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "call_1", "content": "Data result"},
    ])
    assert page.locator("#chatMessages .tool-call-result").all_text_contents() == [
        "Operations result", "Data result",
    ]
    assert errors == []


@pytest.mark.parametrize("principal", [
    "33333333-0000-4000-8000-00000000a306", None, '<img src=x onerror="alert(1)">',
])
def test_external_peers_are_not_labelled_as_operator_or_aria(page, principal):
    page.set_viewport_size({"width": 390, "height": 844})
    errors = open_chat(page, [
        {"role": "user", "content": "Operator input"},
        {"role": "user", "participant_kind": "external_actor",
         "actor_principal_id": principal, "content": "Peer contribution"},
        {"role": "assistant", "agent_id": "devops", "content": "Aria reply"},
    ])
    assert page.locator("#chatMessages .message-role").all_text_contents() == [
        "Tester", f"External peer \u00b7 {principal or 'identity not recorded'}", "Aria \u00b7 devops",
    ]
    assert page.locator("#chatMessages .external-participant .message-role img").count() == 0
    assert page.locator("#chatMessages .external-participant").count() == 1
    bounds = page.locator("#chatMessages .external-participant .message-role").bounding_box()
    assert bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 390
    assert errors == []
