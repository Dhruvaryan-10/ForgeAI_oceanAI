"""Stage 1 tests. Every LLM call goes to a scripted fake backend: no network, no keys."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
import requests

from forgeai import cli, llm as llm_module
from forgeai.config import MAX_CLARIFYING_QUESTIONS, get_settings
from forgeai.groundability import apply_groundability, check_groundability, strip_generic
from forgeai.intake import NoDocumentsError, run_intake
from forgeai.llm import LLM, LLMError, parse_json_loose
from forgeai.loader import chunk_text, load_folder
from forgeai.retrieval import Index
from forgeai.schemas import QuestionList, Requirements

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "hr_docs"


# ------------------------------------------------------------------ fake model


class FakeBackend:
    """Routes each prompt by its 'TASK:' marker to a scripted reply and records prompts."""

    def __init__(self, questions=None, topics=None, refuse=None, check=None,
                 scope="Company HR policies only."):
        self.questions = questions if questions is not None else []
        self.scope = scope
        self.topics = topics or ["annual leave entitlement", "carry-over of unused leave",
                                 "sick leave certificate", "expense claim deadline"]
        self.refuse = refuse or ["legal advice"]
        # check(prompt) -> reply text for the groundability check; default always "yes".
        self.check = check or (lambda prompt: '{"verdict": "yes", "reason": "stated"}')
        self.prompts: list[str] = []

    def __call__(self, prompt: str, temperature: float, model: str) -> str:
        self.prompts.append(prompt)
        if "TASK: clarifying-questions" in prompt:
            return "```json\n" + json.dumps({"questions": self.questions}) + "\n```"
        if "TASK: draft-requirements" in prompt:
            return "Here you go:\n" + json.dumps({
                "agent_name": "HR Helper", "scope": self.scope,
                "audience": "employees", "tone": "friendly, precise",
                "must_answer_topics": self.topics, "must_refuse_topics": self.refuse,
                "needs_capabilities": ["quote the relevant policy section", "search_docs"]})
        if "TASK: groundability-check" in prompt:
            return self.check(prompt)
        raise AssertionError("unexpected prompt")

    def count(self, task: str) -> int:
        return sum(f"TASK: {task}" in p for p in self.prompts)


def make_llm(backend) -> LLM:
    return LLM("fake-model", backend=backend, settings=get_settings())


# ------------------------------------------------------------------ JSON repair


@pytest.mark.parametrize("raw, expected", [
    ('```json\n{"a": 1}\n```', {"a": 1}),                               # fenced
    ('{"a": [1, 2,], "b": {"c": 3,},}', {"a": [1, 2], "b": {"c": 3}}),  # trailing commas
    ('Sure! Here it is: {"a": "x"} Hope that helps.', {"a": "x"}),     # prose around
    ('{"a": "brace } inside", "b": 2}', {"a": "brace } inside", "b": 2}),  # brackets in strings
    ('{"items": [{"q": "one"}, {"q": "tw', {"items": [{"q": "one"}, {"q": "tw"}]}),  # cut mid-string
    ('{"a": 1, "b": [1, 2', {"a": 1, "b": [1, 2]}),                     # cut mid-array
    ('{"a": 1, "b":', {"a": 1}),                                        # cut after a key
    ('[1, 2, 3', [1, 2, 3]),                                            # truncated array
    ('```\n{"a": 1, "b": "unterminated fence', {"a": 1, "b": "unterminated fence"}),
])
def test_parse_json_loose_repairs(raw, expected):
    assert parse_json_loose(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "no json here at all"])
def test_parse_json_loose_rejects_non_json(raw):
    with pytest.raises(ValueError):
        parse_json_loose(raw)


def test_complete_json_retries_with_corrective_nudge():
    replies = iter(["I cannot do JSON today", '{"questions": [{"question": "Who?", "why": "audience"}]}'])
    seen: list[str] = []

    def backend(prompt, temperature, model):
        seen.append(prompt)
        return next(replies)

    model = make_llm(backend)
    result = model.complete_json("give JSON", QuestionList)
    assert result.questions[0].question == "Who?"
    assert model.calls == 2
    assert "previous reply could not be used" in seen[1]
    assert model.approx_tokens > 0


def test_complete_json_wraps_bare_list_and_gives_up_eventually():
    model = make_llm(lambda p, t, m: '[{"question": "Who uses it?", "why": "sets the tone"}]')
    assert len(model.complete_json("x", QuestionList).questions) == 1

    bad = make_llm(lambda p, t, m: "nope")
    with pytest.raises(LLMError):
        bad.complete_json("x", QuestionList, attempts=2)
    assert bad.calls == 2


# ------------------------------------------------------------------ HTTP retries


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


def test_http_retries_on_429_and_timeout_then_succeeds(monkeypatch):
    ok = FakeResponse(200, {"choices": [{"message": {"content": "hello"}}]})
    script = [FakeResponse(429, headers={"Retry-After": "7"}), requests.Timeout(), ok]
    sleeps: list[float] = []

    def fake_post(url, json, headers, timeout):
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(llm_module.requests, "post", fake_post)
    monkeypatch.setattr(llm_module, "_sleep", sleeps.append)
    settings = replace(get_settings(), backend="openai", api_key="sk-secret-123", max_retries=3)
    assert LLM("m", settings=settings).complete("hi") == "hello"
    assert sleeps == [7.0, 2.0]  # Retry-After honoured, then exponential backoff


def test_http_client_error_never_leaks_key(monkeypatch):
    monkeypatch.setattr(llm_module.requests, "post",
                        lambda *a, **k: FakeResponse(401, {"error": "bad key"}))
    settings = replace(get_settings(), backend="openai", api_key="sk-secret-123")
    with pytest.raises(LLMError) as err:
        LLM("m", settings=settings).complete("hi")
    assert "sk-secret-123" not in str(err.value)
    assert "sk-secret-123" not in repr(settings)


@pytest.mark.parametrize("message, seconds", [
    ("Rate limit reached. Please try again in 1.2s. Need more tokens?", 1.2),
    ("Please try again in 2m3.5s.", 123.5),
    ("try again in 450ms", 0.45),
])
def test_429_wait_parsed_from_error_message(monkeypatch, message, seconds):
    ok = FakeResponse(200, {"choices": [{"message": {"content": "hello"}}]})
    script = [FakeResponse(429, {"error": {"message": message}}), ok]
    payloads: list[dict] = []
    sleeps: list[float] = []

    def fake_post(url, json, headers, timeout):
        payloads.append(json)
        return script.pop(0)

    monkeypatch.setattr(llm_module.requests, "post", fake_post)
    monkeypatch.setattr(llm_module, "_sleep", sleeps.append)
    settings = replace(get_settings(), backend="openai", api_key="k", max_retries=2, tpm_limit=0)
    assert LLM("m", settings=settings).complete("hi") == "hello"
    assert sleeps == [pytest.approx(seconds)]          # waited what the API asked, not 1s backoff
    assert payloads[0]["max_tokens"] == 800            # output cap is sent with every call


def test_truncated_reply_is_retried_not_repaired(monkeypatch):
    cut = FakeResponse(200, {"choices": [{"finish_reason": "length",
                                          "message": {"content": '{"questions": [{"question": "Who is it fo'}}]})
    full = FakeResponse(200, {"choices": [{"finish_reason": "stop", "message": {
        "content": '{"questions": [{"question": "Who is it for?", "why": "sets the audience"}]}'}}]})
    script = [cut, full]
    payloads: list[dict] = []

    def fake_post(url, json, headers, timeout):
        payloads.append(json)
        return script.pop(0)

    monkeypatch.setattr(llm_module.requests, "post", fake_post)
    settings = replace(get_settings(), backend="openai", api_key="k", tpm_limit=0,
                       reasoning_effort="low")
    result = LLM("m", settings=settings).complete_json("ask", QuestionList)
    assert result.questions[0].question == "Who is it for?"   # the partial object was not accepted
    assert "cut off" in payloads[1]["messages"][0]["content"]
    assert payloads[0]["reasoning_effort"] == "low"


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_token_throttle_waits_for_rolling_window(capsys):
    clock = FakeClock()
    throttle = llm_module.TokenThrottle(limit=7000, clock=clock, sleep=clock.sleep)

    assert throttle.acquire(3000) == 0          # t=0: 3000 used
    clock.now += 10
    assert throttle.acquire(3000) == 0          # t=10: 6000 used
    clock.now += 5
    waited = throttle.acquire(3000)             # t=15: 9000 > 7000, must wait for the t=0 call to expire
    assert waited == pytest.approx(45.0)
    assert clock.now == pytest.approx(1060.0)
    assert "throttling 45.0s" in capsys.readouterr().err

    clock.now += 100                            # everything has expired
    assert throttle.acquire(6999) == 0


def test_llm_reserves_prompt_plus_max_output_tokens():
    clock = FakeClock()
    throttle = llm_module.TokenThrottle(limit=1000, clock=clock, sleep=clock.sleep)
    settings = replace(get_settings(), max_tokens=800)
    model = LLM("m", backend=lambda p, t, m: "ok", settings=settings, throttle=throttle)
    model.complete("x" * 400)                   # ~100 prompt tokens + 800 reserved = 900
    model.complete("x" * 400)                   # another 900 would exceed 1000/min
    assert clock.sleeps == [pytest.approx(60.0)]


# ------------------------------------------------------------------ loader


def test_loader_survives_bad_empty_and_unknown_files(tmp_path):
    (tmp_path / "good.md").write_text("# Leave\n\nEmployees get 24 days of annual leave.", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 this is not really a pdf")
    (tmp_path / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "binary.txt").write_bytes(b"abc\x00\x01\x02")
    (tmp_path / "blank.csv").write_text("", encoding="utf-8")

    docs, chunks, warnings = load_folder(tmp_path)

    assert [d.name for d in docs] == ["good.md"]
    assert chunks and all(c.doc == "good.md" for c in chunks)
    joined = " ".join(warnings)
    for name in ["empty.txt", "broken.pdf", "photo.png", "binary.txt", "blank.csv"]:
        assert name in joined


def test_csv_loader_keeps_columns_and_whole_rows(tmp_path):
    lines = ["name,days,notes"] + [f"person{i},{i},note {i}" for i in range(25)]
    (tmp_path / "leave.csv").write_text("\n".join(lines), encoding="utf-8")

    docs, chunks, warnings = load_folder(tmp_path)

    assert warnings == []
    assert docs[0].columns == ["name", "days", "notes"]
    assert len(chunks) == 3  # 10 + 10 + 5 rows
    for i in range(25):
        row = f"name: person{i} | days: {i} | notes: note {i}"
        assert sum(row in c.text.splitlines() for c in chunks) == 1  # each row intact, exactly once


def test_chunk_text_respects_size_and_overlaps():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 40 for i in range(10))
    chunks = chunk_text(text, size=300, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 300 + 50 for c in chunks)
    assert chunks[1].split()[0] in chunks[0]  # the next chunk starts with the previous tail


def test_markdown_heading_starts_a_new_chunk():
    text = "# Title\n\nIntro line.\n\n## Harassment\n\nHarassment is not tolerated."
    chunks = chunk_text(text, size=800, overlap=150)
    assert chunks == ["# Title\n\nIntro line.", "## Harassment\n\nHarassment is not tolerated."]


def test_load_folder_missing_raises_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        load_folder(tmp_path / "nope")


def test_sample_docs_load_cleanly():
    docs, chunks, warnings = load_folder(SAMPLES)
    assert len(docs) == 2 and chunks and warnings == []


# ------------------------------------------------------------------ intake


def test_question_cap_enforced_when_model_returns_eight():
    eight = [{"question": f"Question number {i}?", "why": "changes the scope"} for i in range(8)]
    backend = FakeBackend(questions=eight)
    asked: list[str] = []

    reqs, warnings = run_intake("An HR assistant for staff.", SAMPLES, make_llm(backend),
                                answer_fn=lambda q: asked.append(q.question) or "")

    assert len(asked) == MAX_CLARIFYING_QUESTIONS == 5
    assert len(reqs.clarifications) == 5
    assert any("proposed 8" in w for w in warnings)
    assert reqs.approved is False


def test_unattended_answers_are_blank_and_capabilities_stay_plain_language():
    backend = FakeBackend(questions=[{"question": "Formal or casual?", "why": "sets the tone"}])
    reqs, warnings = run_intake("An HR assistant.", SAMPLES, make_llm(backend))
    assert reqs.clarifications[0].answer == ""
    assert "choose a sensible default" in backend.prompts[1]
    assert "search docs" in reqs.needs_capabilities  # 'search_docs' rewritten
    assert any("looked like a tool name" in w for w in warnings)


def test_ungroundable_topic_is_demoted_to_refuse_list():
    topics = ["annual leave entitlement", "carry-over of unused leave",
              "sick leave certificate", "stock option vesting schedule"]
    backend = FakeBackend(topics=topics)

    reqs, warnings = run_intake("An HR assistant.", SAMPLES, make_llm(backend))

    assert "stock option vesting schedule" not in reqs.must_answer_topics
    assert ("stock option vesting schedule (not covered by the provided documents)"
            in reqs.must_refuse_topics)
    assert "legal advice" in reqs.must_refuse_topics  # model's own refusals stay unannotated
    verdicts = {t.topic: t for t in reqs.groundability.topics}
    assert verdicts["stock option vesting schedule"].verdict == "unsupported"
    assert "LLM not consulted" in verdicts["stock option vesting schedule"].note
    assert verdicts["annual leave entitlement"].verdict == "supported"
    assert backend.count("groundability-check") == 3  # hopeless topic skipped the LLM
    assert reqs.groundability.blocking is False
    assert any("stock option" in w for w in warnings)


def test_llm_no_beats_word_overlap():
    # 'company car allowance' shares words with the docs, but the model says the excerpts don't answer it.
    def check(prompt):
        return '{"verdict": "no"}' if "company car" in prompt else '{"verdict": "yes"}'
    _, chunks, _ = load_folder(SAMPLES)
    report = check_groundability(["company car allowance"], Index(chunks), make_llm(FakeBackend(check=check)))
    assert report.topics[0].verdict == "unsupported"


def test_generic_topic_words_do_not_hide_a_covered_topic():
    _, chunks, _ = load_folder(SAMPLES)
    index = Index(chunks)
    assert strip_generic("harassment policy") == "harassment"
    report = check_groundability(["harassment policy"], index, make_llm(FakeBackend()))
    assert report.topics[0].score > get_settings().supported_score
    assert report.topics[0].verdict == "supported"   # both signals still required
    assert strip_generic("policy details") == ""      # nothing specific left: full topic only


def test_blocking_when_most_topics_unsupported():
    topics = ["stock option vesting schedule", "pension contributions",
              "quantum chromodynamics", "annual leave entitlement"]
    reqs, warnings = run_intake("An HR assistant.", SAMPLES, make_llm(FakeBackend(topics=topics)))
    assert reqs.groundability.blocking is True
    assert reqs.must_answer_topics == ["annual leave entitlement"]
    assert any(w.startswith("BLOCKING") for w in warnings)


def test_scope_rebuilt_without_demoted_topics_and_no_duplicate_refusals():
    topics = ["annual leave entitlement", "carry-over of unused leave",
              "sick leave certificate", "pension contributions"]
    # The model's draft scope names the pension plan and it also lists it as a refusal already.
    backend = FakeBackend(topics=topics, refuse=["Pension Contributions", "legal advice"],
                          scope="Covers leave, sick notes and pension contributions.")
    _, chunks, _ = load_folder(SAMPLES)
    draft = Requirements(brief="b", agent_name="a", scope=backend.scope, audience="staff",
                         tone="calm", must_answer_topics=topics, must_refuse_topics=backend.refuse)

    reqs, _ = apply_groundability(draft, Index(chunks), make_llm(backend))

    assert "pension" not in reqs.scope.lower()
    for topic in reqs.must_answer_topics:
        assert topic in reqs.scope
    pension = [t for t in reqs.must_refuse_topics if "pension" in t]
    assert pension == ["pension contributions (not covered by the provided documents)"]


def test_llm_check_failure_falls_back_to_retrieval_score():
    backend = FakeBackend(check=lambda prompt: "garbage")
    reqs, warnings = run_intake("An HR assistant.", SAMPLES, make_llm(backend))
    for topic in reqs.groundability.topics:
        assert topic.verdict != "supported"  # one signal alone can never mean supported
        assert "LLM check failed" in topic.note
    assert any("used retrieval score only" in w for w in warnings)


def test_empty_folder_raises_clear_error(tmp_path):
    with pytest.raises(NoDocumentsError, match="No usable documents"):
        run_intake("An HR assistant.", tmp_path, make_llm(FakeBackend()))


# ------------------------------------------------------------------ CLI


def test_cli_writes_requirements_json(tmp_path, capsys):
    out = tmp_path / "run1"
    code = cli.main(["intake", "--brief", "An HR assistant.", "--docs", str(SAMPLES),
                     "--out", str(out), "--auto"], llm=make_llm(FakeBackend()))
    assert code == 0
    saved = json.loads((out / "requirements.json").read_text(encoding="utf-8"))
    assert saved["agent_name"] == "HR Helper" and saved["approved"] is False
    assert "Groundability:" in capsys.readouterr().out


def test_cli_reports_missing_folder(tmp_path, capsys):
    code = cli.main(["intake", "--brief", "x", "--docs", str(tmp_path / "missing"),
                     "--out", str(tmp_path / "o"), "--auto"], llm=make_llm(FakeBackend()))
    assert code == 1 and "not found" in capsys.readouterr().err


# ------------------------------------------------------------------ action-style topics


@pytest.mark.parametrize("topic, subject", [
    ("catalog search", "catalog"),
    ("compare supplier prices", "supplier prices"),
    ("look up part numbers", "part numbers"),
    ("search for spare parts", "spare parts"),
    ("calculate order totals", "order totals"),
    ("check approval limits", "approval limits"),
    ("Find the cheapest supplier", "cheapest supplier"),
])
def test_action_topics_are_rewritten_as_subjects(topic, subject):
    from forgeai.intake import subjectify_topics
    warnings: list[str] = []
    topics, caps = subjectify_topics([topic, "supplier lead times"], ["quote the documents"], warnings)
    assert topics == [subject, "supplier lead times"]
    assert topic in caps and "quote the documents" in caps  # the action becomes a capability
    assert any("is an action, not a subject" in w for w in warnings)


def test_subject_topics_are_left_alone_and_empty_actions_dropped():
    from forgeai.intake import subjectify_topics
    warnings: list[str] = []
    topics, caps = subjectify_topics(["leave request deadlines", "checking", "research grants"], [], warnings)
    assert topics == ["leave request deadlines", "research grants"]  # 'research' is not 'search'
    assert caps == ["checking"] and "no subject" in warnings[0]


def test_intake_rewrites_action_topics_end_to_end():
    backend = FakeBackend(topics=["annual leave entitlement", "search sick leave rules", "expense claim deadline",
                                  "gifts from suppliers"])
    reqs, warnings = run_intake("An HR assistant.", SAMPLES, make_llm(backend))
    assert "sick leave rules" in reqs.must_answer_topics
    assert not any(t.lower().startswith("search") for t in reqs.must_answer_topics)
    assert "search sick leave rules" in reqs.needs_capabilities
