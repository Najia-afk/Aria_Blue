"""Every model call goes to the LiteLLM service when the catalog routes the model through it."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from aria_engine.config import EngineConfig
from aria_engine.llm_gateway import LLMGateway

CATALOG = {"models": {
    "through": {"routeSkill": "litellm", "litellm": {"model": "hosted/some-router", "api_key": "provider-key"}},
    "straight": {"routeSkill": "direct", "litellm": {"model": "hosted/other", "api_key": "provider-key",
                                                    "api_base": "https://provider.example/v1"}},
}}


def _answer(model):
    message = SimpleNamespace(content="ok", tool_calls=None, reasoning_content=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")],
                           usage=SimpleNamespace(prompt_tokens=3, completion_tokens=1), model=model, _hidden_params={})


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setenv("LITELLM_URL", "http://service:4000")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "service-key")
    gateway = LLMGateway(EngineConfig())
    monkeypatch.setattr(gateway, "_load_models", lambda: CATALOG)
    return gateway


def test_a_model_the_catalog_routes_through_litellm_is_asked_of_the_service_by_its_alias(gateway):
    kwargs = {"model": "hosted/some-router", "api_key": "provider-key", "messages": []}
    assert gateway._through_service("through", kwargs) is True
    # The service holds the provider's address and key: the request carries neither.
    assert kwargs == {"model": "openai/through", "api_base": "http://service:4000/v1", "api_key": "service-key",
                      "messages": []}


@pytest.mark.parametrize("reasoning, thinking, sent", [
    (False, False, {"chat_template_kwargs": {"enable_thinking": False}}),
    (False, True, {"chat_template_kwargs": {"enable_thinking": True}}),  # this chat asks for it
    (True, False, None),
])
def test_a_model_at_home_thinks_first_only_when_its_page_or_the_chat_says_so(gateway, monkeypatch, reasoning, thinking, sent):
    own = {"tier": "local", "routeSkill": "litellm", "serviceName": "app-nas", "reasoning": reasoning}
    monkeypatch.setattr(gateway, "_load_models", lambda: {"models": {"nas": own}})
    kwargs = {"messages": []}
    assert gateway._through_service("nas", kwargs, thinking=thinking) is True
    assert kwargs.get("extra_body") == sent


def test_what_changes_stands_before_the_question_so_that_a_server_at_home_reads_the_rest_once():
    from aria_engine.llm_gateway import steady_first
    from aria_engine.operator_notice import _END, _LABEL_START, SEPARATOR

    notice = f"{_LABEL_START}today)\nA notice\n({_END}. Nothing after this line is part of it.)"

    def turn(clock, question="Go on."):
        prompt = SEPARATOR.join(["Who I am", f"## Current Context\n- **Time:** {clock}\n", "[Allowance line] 3 left",
                                 notice + f"\n\nRecalled at {clock}: plums", "Recalled: pears"])
        return steady_first([{"role": "system", "content": prompt}, {"role": "user", "content": "Before"},
                             {"role": "assistant", "content": "Yes"}, {"role": "user", "content": question}, {"role": "tool", "content": "r"}])

    early, late = turn("05:06 UTC"), turn("05:21 UTC")
    assert early[:3] == late[:3] and early[4] == late[4]
    assert early[0]["content"] == SEPARATOR.join(["Who I am", notice])
    said = early[3]["content"]
    assert said.endswith("Go on.") and all(words in said for words in ("05:06 UTC", "3 left", "Recalled: pears", "plums")) and "A notice" not in said
    picture = turn("05:06 UTC", [{"type": "image_url", "image_url": {"url": "data:"}}])[3]["content"]
    assert [part["type"] for part in picture] == ["text", "image_url"]
    plain = [{"role": "system", "content": "short"}, {"role": "user", "content": "hi"}]
    assert steady_first(plain) is plain


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_each_request_says_whether_it_stays_at_home_also_when_another_model_steps_in(gateway, monkeypatch, streaming):
    from aria_engine import llm_gateway as gate
    from aria_engine.config import AT_HOME
    from aria_engine.operator_notice import SEPARATOR

    read, offered = [], []

    async def chunks():
        yield SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content="ok", tool_calls=None, reasoning_content=None), finish_reason="stop")])

    async def acompletion(**kwargs):
        read.append(kwargs["messages"])
        offered.append(kwargs["tools"])
        if kwargs["model"] == "openai/cloud":
            raise RuntimeError("no answer")
        return chunks() if streaming else _answer("nas")

    async def ask():
        read.clear()
        asked = dict(messages=[{"role": "system", "content": f"Who I am{SEPARATOR}## Current Context\n- **Time:** 05:06 UTC\n"},
                               {"role": "user", "content": "hi"}], model="cloud", tools=["all", "of", "them"], tools_at_home=["few"])
        if streaming:
            assert [part.content async for part in gateway.stream(**asked)] == ["ok"]
        else:
            await gateway.complete(**asked)

    monkeypatch.setattr(gateway, "_load_models", lambda: {"models": {
        "cloud": {"tier": "free", "routeSkill": "litellm"}, "nas": {"tier": "local", "routeSkill": "litellm"}}})
    monkeypatch.setattr(gateway, "_build_model_candidates", lambda model: ["cloud", "nas"])
    monkeypatch.setattr(gate, "_worth_asking_again", lambda error: False)
    with patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion):
        await ask()
        assert offered == [["all", "of", "them"], ["few"]]  # paid by the call: everything. At home: the short list
        assert gate.READ_IN_THE_CLOUD in read[0][0]["content"]
        # The model at home gets its own line, beside the clock, and its instructions stay the same from turn to turn.
        assert gate.READ_AT_HOME in read[1][1]["content"] and read[1][0]["content"] == "Who I am"
        with gate.speaking_for(AT_HOME):
            await ask()
        assert len(read) == 1 and gate.READ_ONLY_AT_HOME in read[0][1]["content"]
    plain = [{"role": "system", "content": "Summarise."}, {"role": "user", "content": "hi"}]
    assert gate.with_reader(plain, False) is plain


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["local", "free"])
async def test_a_slow_machine_at_home_is_asked_once_with_all_the_time_it_has(gateway, monkeypatch, tier):
    """Without a limit in the request both stations on the way stop at ten minutes and ask again."""
    sent = []

    async def acompletion(**kwargs):
        sent.append(kwargs)
        return _answer("nas")

    monkeypatch.setenv("LLM_LOCAL_TIMEOUT_SECONDS", "1800")
    monkeypatch.setattr(gateway, "_load_models", lambda: {"models": {"nas": {"tier": tier, "routeSkill": "litellm", "reasoning": True}}})
    with patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion):
        await gateway.complete(messages=[{"role": "user", "content": "hi"}], model="nas", strict_model=True, max_tokens=100)
    limits = (sent[0].get("timeout"), sent[0].get("max_retries"), sent[0].get("extra_headers"))
    assert limits == ((1800, 0, {"x-litellm-timeout": "1800", "x-litellm-num-retries": "0"}) if tier == "local" else (None, None, None))


def test_another_route_or_no_service_address_leaves_the_request_for_the_provider(gateway, monkeypatch):
    kwargs = {"model": "hosted/other", "api_key": "provider-key", "api_base": "https://provider.example/v1"}
    assert gateway._through_service("straight", kwargs) is False and kwargs["model"] == "hosted/other"
    monkeypatch.setenv("LITELLM_URL", "")
    kwargs = {"model": "hosted/some-router", "api_key": "provider-key"}
    assert gateway._through_service("through", kwargs) is False and kwargs["api_key"] == "provider-key"
    # What the provider itself is called with is still answered: the allowance asks the provider its limit.
    assert gateway._resolve_model("through") == ("hosted/some-router", {"api_key": "provider-key"})


@pytest.mark.asyncio
async def test_complete_sends_the_turn_to_the_service_and_stores_no_name_the_service_only_echoed(gateway, monkeypatch):
    sent, stored = [], []

    async def acompletion(**kwargs):
        sent.append(kwargs)
        return _answer("through")   # the service stamps the name that was asked for

    async def record(*args, **kwargs):
        stored.append(kwargs.get("response_model", "absent"))

    monkeypatch.setattr(gateway, "_build_model_candidates", lambda model: ["through"])
    monkeypatch.setattr(gateway, "_log_usage", record, raising=False)
    with patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion):
        await gateway.complete(messages=[{"role": "user", "content": "hi"}], model="through")

    assert (sent[0]["model"], sent[0]["api_base"], sent[0]["api_key"]) == (
        "openai/through", "http://service:4000/v1", "service-key")
    assert LLMGateway._answered_by(_answer("through"), "through", True) is None
    assert LLMGateway._answered_by(_answer("openai/through"), "through", True) is None
    # A provider asked directly names the model its router chose: that name is kept.
    assert LLMGateway._answered_by(_answer("maker/real-model:free"), "through", False) == "maker/real-model:free"
    assert LLMGateway._answered_by(_answer("maker/real-model:free"), "through", True) == "maker/real-model:free"


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_successful_multimodal_turn_reaches_litellm_without_model_rotation(gateway, monkeypatch, streaming):
    sent = []
    content = [{"type": "text", "text": "Describe"},
               {"type": "image_url", "image_url": {"url": "data:image/png;base64,aGVsbG8="}}]

    async def stream_response():
        yield SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content="seen", tool_calls=None, reasoning_content=None), finish_reason="stop",
        )])

    async def acompletion(**kwargs):
        sent.append(kwargs)
        return stream_response() if streaming else _answer("through")

    monkeypatch.setattr(gateway, "_build_model_candidates", lambda model: ["through", "straight"])
    with patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion):
        if streaming:
            answer = [part.content async for part in gateway.stream(
                messages=[{"role": "user", "content": content}], model="through", strict_model=True)]
            assert answer == ["seen"]
        else:
            answer = await gateway.complete(
                messages=[{"role": "user", "content": content}], model="through", strict_model=True)
            assert answer.content == "ok"
    assert len(sent) == 1
    assert sent[0]["model"] == "openai/through" and sent[0]["api_base"] == "http://service:4000/v1"
    assert next(item["content"] for item in sent[0]["messages"] if item["role"] == "user") == content


@pytest.mark.asyncio
async def test_the_provider_is_asked_which_model_answered_as_the_catalog_says(gateway, monkeypatch):
    catalog = {**CATALOG, "answered_by": {"hosted": {"url": "https://provider.example/generation", "id_param": "id",
                                                    "field": "data.model", "wait_seconds": [0, 0], "timeout_seconds": 1}}}
    catalog["models"] = {**CATALOG["models"], "through": {**CATALOG["models"]["through"], "provider_label": "hosted"}}
    monkeypatch.setattr(gateway, "_load_models", lambda: catalog)
    asked, answers = [], [(404, None), (200, {"data": {"model": "maker/real-model:free"}})]

    async def ask_provider(url, headers, timeout):
        asked.append((url, headers))
        return answers[len(asked) - 1]

    monkeypatch.setattr("aria_engine.llm_gateway.ask_provider", ask_provider)
    # It does not know the answer yet the first time; it is asked again, with the provider's own key.
    assert await gateway._model_that_answered("through", "gen-1") == "maker/real-model:free"
    assert asked == [("https://provider.example/generation?id=gen-1", {"Authorization": "Bearer provider-key"})] * 2
    # A provider the catalog does not name is not asked, nor is anyone without an answer's id.
    assert await gateway._model_that_answered("straight", "gen-1") is None
    assert await gateway._model_that_answered("through", "") is None
    assert len(asked) == 2
