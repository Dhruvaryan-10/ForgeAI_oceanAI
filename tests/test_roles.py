"""Per-role backends (agent on Ollama, judge on Groq), daily-quota handling, judge fallback,
and the report's Models section. No network: requests.post/get are replaced."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from forgeai import llm as llm_module
from forgeai.config import get_settings, role_model, role_settings
from forgeai.llm import LLM, LLMError, QuotaExhausted, llm_for
from forgeai.pipeline import build
from test_stage3 import HR_DOCS, SmartFake

GROQ_DAILY_429 = {"error": {"message": "Rate limit reached for model `openai/gpt-oss-120b` in organization "
                                       "`org_SECRETORG123` service tier `on_demand` on tokens per day (TPD): "
                                       "Limit 200000, Used 199990, Requested 900. Please try again in 7m12s."}}


class Response:
    def __init__(self, status: int, body: dict, headers: dict | None = None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = json.dumps(body)

    def json(self):
        return self._body


@pytest.fixture
def split_roles(monkeypatch):
    """Agent on local Ollama, judge on a hosted OpenAI-compatible API with its own key."""
    for name, value in {"FORGE_BACKEND": "openai", "FORGE_API_KEY": "shared-key",
                        "FORGE_GEN_BACKEND": "ollama", "FORGE_GEN_MODEL": "qwen2.5:7b-instruct",
                        "FORGE_GEN_TIMEOUT": "600", "FORGE_JUDGE_BACKEND": "openai",
                        "FORGE_JUDGE_BASE_URL": "https://judge.example/v1/", "FORGE_JUDGE_API_KEY": "judge-key",
                        "FORGE_JUDGE_MODEL": "openai/gpt-oss-120b", "FORGE_TPM_LIMIT": "0"}.items():
        monkeypatch.setenv(name, value)


# ------------------------------------------------------------------ role settings


def test_role_settings_override_and_inherit(split_roles, monkeypatch):
    s = get_settings()
    gen, judge = role_settings(s, "gen"), role_settings(s, "judge")
    assert (gen.backend, gen.timeout_s, gen.api_key) == ("ollama", 600.0, "shared-key")  # key inherited
    assert (judge.backend, judge.base_url, judge.api_key) == ("openai", "https://judge.example/v1", "judge-key")
    assert judge.timeout_s == s.timeout_s  # not overridden: inherits
    assert role_model(s, "gen") == "qwen2.5:7b-instruct" and role_model(s, "judge") == "openai/gpt-oss-120b"
    with pytest.raises(ValueError):
        role_settings(s, "pilot")


def test_without_role_variables_everything_uses_the_shared_backend(monkeypatch):
    monkeypatch.setenv("FORGE_BACKEND", "openai")
    s = get_settings()
    gen, judge = role_settings(s, "gen"), role_settings(s, "judge")
    assert gen is s  # nothing to override
    for field in ("backend", "base_url", "api_key", "ollama_url", "timeout_s"):
        assert getattr(judge, field) == getattr(s, field)  # same connection
    assert (s.max_tokens, judge.max_tokens) == (800, 2000)  # the eval writer gets room for batched JSON


def test_judge_max_tokens_can_be_overridden(monkeypatch):
    monkeypatch.setenv("FORGE_JUDGE_MAX_TOKENS", "1500")
    assert role_settings(get_settings(), "judge").max_tokens == 1500


def test_llm_for_routes_each_role_to_its_own_backend(split_roles, monkeypatch):
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append((url, json, headers, timeout))
        if url.endswith("/api/generate"):
            return Response(200, {"response": "from ollama", "done_reason": "stop"})
        return Response(200, {"choices": [{"message": {"content": "from judge"}, "finish_reason": "stop"}]})

    monkeypatch.setattr(llm_module.requests, "post", fake_post)
    gen, judge = llm_for("gen"), llm_for("judge")
    assert gen.complete("hi") == "from ollama" and judge.complete("hi") == "from judge"
    (g_url, g_body, _, g_timeout), (j_url, j_body, j_headers, _) = calls
    assert g_url == "http://localhost:11434/api/generate" and g_body["model"] == "qwen2.5:7b-instruct"
    assert g_body["options"]["num_ctx"] == 8192 and g_timeout == 600.0  # long prompts aren't truncated
    assert j_url == "https://judge.example/v1/chat/completions" and j_body["model"] == "openai/gpt-oss-120b"
    assert j_headers["Authorization"] == "Bearer judge-key"
    assert gen.backend_name == "ollama (local)" and judge.backend_name == "openai @ judge.example"


# ------------------------------------------------------------------ daily quota


def test_daily_quota_429_stops_immediately_without_waiting(split_roles, monkeypatch):
    sleeps = []
    monkeypatch.setattr(llm_module, "_sleep", sleeps.append)
    monkeypatch.setattr(llm_module.requests, "post", lambda *a, **k: Response(429, GROQ_DAILY_429))
    with pytest.raises(QuotaExhausted) as err:
        llm_for("judge").complete("hi")
    assert sleeps == []  # no futile multi-minute retries
    assert not isinstance(err.value, LLMError)  # so the runner can't turn it into a fake answer
    assert "daily" in str(err.value) and "org_SECRETORG123" not in str(err.value)


def test_per_minute_429_is_still_retried(split_roles, monkeypatch):
    replies = [Response(429, {"error": {"message": "Rate limit on tokens per minute (TPM). Please try again in 2s."}}),
               Response(200, {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})]
    sleeps = []
    monkeypatch.setattr(llm_module, "_sleep", sleeps.append)
    monkeypatch.setattr(llm_module.requests, "post", lambda *a, **k: replies.pop(0))
    assert llm_for("judge").complete("hi") == "ok" and sleeps == [2.0]


def test_judge_falls_back_to_a_local_model_when_its_quota_runs_out(split_roles, monkeypatch):
    monkeypatch.setenv("FORGE_JUDGE_FALLBACK_MODEL", "llama3.2:3b")
    seen = []

    def fake_post(url, json, headers, timeout):
        seen.append((url, json["model"]))
        if url.endswith("/chat/completions"):
            return Response(429, GROQ_DAILY_429)
        return Response(200, {"response": "local verdict", "done_reason": "stop"})

    monkeypatch.setattr(llm_module.requests, "post", fake_post)
    judge = llm_for("judge")
    assert judge.complete("grade 1") == "local verdict"
    assert judge.complete("grade 2") == "local verdict"
    assert seen == [("https://judge.example/v1/chat/completions", "openai/gpt-oss-120b"),
                    ("http://localhost:11434/api/generate", "llama3.2:3b"),
                    ("http://localhost:11434/api/generate", "llama3.2:3b")]  # stays switched, no retrying Groq
    assert judge.model == "llama3.2:3b" and judge.calls == 2
    assert judge.fallback_event["from"].startswith("openai/gpt-oss-120b")
    assert judge.fallback_event["to"] == "llama3.2:3b (ollama (local))"


def test_without_a_fallback_the_judge_quota_stops_the_build_cleanly(tmp_path):
    def judge_backend(prompt, temperature, model):
        if "TASK: judge-grade" in prompt or "TASK: eval-" in prompt:
            raise QuotaExhausted("openai/gpt-oss-120b hit the provider's daily token/request limit (HTTP 429)")
        return SmartFake()(prompt, temperature, model)

    gen = LLM("qwen-fake", backend=SmartFake(), settings=get_settings())
    judge = LLM("judge-fake", backend=judge_backend, settings=get_settings())
    report, code = build("An HR assistant for Northwind staff.", HR_DOCS, tmp_path, gen_llm=gen, judge_llm=judge,
                         progress=lambda _: None)
    text = report.read_text(encoding="utf-8")
    assert code == 2 and "daily token/request limit" in text and "stopped early" in text.lower()


# ------------------------------------------------------------------ the report names the exact models


def test_report_states_exact_models_and_any_judge_switch(tmp_path):
    gen = LLM("qwen2.5:7b-instruct", backend=SmartFake("never_refuse"),
              settings=replace(get_settings(), backend="ollama"))
    judge = LLM("openai/gpt-oss-120b", backend=SmartFake(), settings=replace(get_settings(), backend="openai"))
    report, code = build("An HR assistant for Northwind staff.", HR_DOCS, tmp_path, max_iters=1,
                         gen_llm=gen, judge_llm=judge, progress=lambda _: None)
    text = report.read_text(encoding="utf-8")
    assert code == 0
    assert "## Models" in text
    assert "**Agent and generator:** `qwen2.5:7b-instruct` (ollama (local))" in text
    assert "**Judge and eval writer:** `openai/gpt-oss-120b` (openai @ api.groq.com)" in text
    assert "switched mid-run" not in text

    # Simulate a mid-run switch having happened, then rebuild the report from the log.
    log_path = tmp_path / "build_log.json"
    log = json.loads(log_path.read_text(encoding="utf-8"))
    log.update(judge_model="llama3.2:3b", judge_backend="ollama (local)",
               judge_fallback={"from": "openai/gpt-oss-120b", "to": "llama3.2:3b (ollama (local))",
                               "reason": "daily token limit", "at": "2026-11-28 02:10:00",
                               "noticed_after_stage": "baseline"})
    log_path.write_text(json.dumps(log), encoding="utf-8")
    from forgeai.report import write_report
    text = write_report(tmp_path).read_text(encoding="utf-8")
    assert "**Judge switched mid-run** to `llama3.2:3b` (ollama (local))" in text
    assert "noticed after stage 'baseline'" in text and "daily token limit" in text
