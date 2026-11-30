"""A small, defensive LLM client.

Design rules:
  * The transport ("backend") is a plain callable, so tests inject a fake and never touch
    the network.
  * Every model reply is untrusted text. `complete_json` repairs it, validates it with
    pydantic, and re-asks with the validation error if it still does not fit.
  * API keys live only inside the HTTP backend closure and are never logged or put into
    exception messages.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from .config import Settings, get_settings

log = logging.getLogger(__name__)

# A backend turns (prompt, temperature, model) into the model's raw text reply.
Backend = Callable[[str, float, str], str]
T = TypeVar("T", bound=BaseModel)

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

# Module-level so tests can replace it and retry tests run instantly.
_sleep = time.sleep

# Optional observers of waits (throttle pauses, 429/5xx back-off), e.g. the web UI's live view.
# Called as fn(kind, seconds, detail); detail never contains provider error bodies or keys.
_WAIT_LISTENERS: list[Callable[[str, float, str], None]] = []


def add_wait_listener(fn: Callable[[str, float, str], None]) -> None:
    _WAIT_LISTENERS.append(fn)


def remove_wait_listener(fn: Callable[[str, float, str], None]) -> None:
    if fn in _WAIT_LISTENERS:
        _WAIT_LISTENERS.remove(fn)


def _notify_wait(kind: str, seconds: float, detail: str) -> None:
    for fn in list(_WAIT_LISTENERS):
        try:
            fn(kind, seconds, detail)
        except Exception:  # an observer must never break an LLM call
            log.exception("wait listener failed")


class LLMError(RuntimeError):
    """The model or its API could not produce a usable answer."""


class TruncatedReply(LLMError):
    """The reply hit the output-token cap. JSON repair would accept a partial object, so
    complete_json treats this as a failed attempt instead."""


# ------------------------------------------------------------------ prompts


def render_prompt(name: str, **values: object) -> str:
    """Fill a prompts/<name>.md template.

    Plain replacement instead of str.format, because templates contain literal JSON
    examples whose braces would confuse format(). Every value passed must have a matching
    {placeholder}, which catches drift between code and prompt files early.
    """
    text = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    for key in values:
        if "{" + key + "}" not in text:
            raise KeyError(f"prompt {name!r} has no placeholder {{{key}}}")
    # One pass over the template only: a value that itself contains "{context}" (a user
    # question, a generated system prompt) is inserted as-is, never substituted again.
    return re.sub(r"\{(\w+)\}",
                  lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


# ------------------------------------------------------------------ JSON repair


def _strip_fences(text: str) -> str:
    """Return the inside of the first ``` fenced block, or the text unchanged."""
    match = re.search(r"```[a-zA-Z0-9_-]*\s*\n?(.*?)(?:```|$)", text, re.DOTALL)
    return match.group(1) if match else text


def _balanced_slice(text: str, start: int) -> str:
    """From text[start] (a '{' or '['), return up to the matching close bracket.

    String-aware, so brackets inside "quoted values" are ignored. If the JSON is
    truncated and never closes, the rest of the text is returned for repair.
    """
    depth, in_string, escaped = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return text[start:]


def _clean_and_close(fragment: str) -> str:
    """Drop trailing commas and close any unclosed string/brackets (string-aware)."""
    out: list[str] = []
    stack: list[str] = []
    in_string, escaped = False, False
    for ch in fragment:
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            _drop_trailing_comma(out)
            if stack:
                stack.pop()
        out.append(ch)

    if in_string:                     # truncated inside a string value
        if escaped:
            out.pop()                 # a lone trailing backslash would escape our quote
        out.append('"')
    text = "".join(out).rstrip()
    text = text.rstrip(",:").rstrip()  # dangling separator at the cut point
    return text + "".join(reversed(stack))


def _drop_trailing_comma(out: list[str]) -> None:
    """Remove a ',' (plus whitespace after it) from the end of the output buffer."""
    i = len(out) - 1
    while i >= 0 and out[i].isspace():
        i -= 1
    if i >= 0 and out[i] == ",":
        del out[i:]


def _last_comma_outside_strings(text: str) -> int | None:
    last, in_string, escaped = None, False, False
    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == ",":
            last = i
    return last


def parse_json_loose(text: str) -> object:
    """Parse JSON out of a messy model reply.

    Handles code fences, prose before/after the JSON, trailing commas and truncated
    output. For truncation it first tries to close what is there; if the cut landed
    mid-element (e.g. half a key), it drops the last partial element and tries again.
    Raises ValueError when no JSON can be recovered.
    """
    if not text or not text.strip():
        raise ValueError("empty reply")
    body = _strip_fences(text)
    starts = [i for i in (body.find("{"), body.find("[")) if i != -1]
    if not starts:
        raise ValueError("no JSON object or array found in reply")
    candidate = _balanced_slice(body, min(starts))

    for _ in range(100):  # bounded: each pass removes at least one element
        try:
            return json.loads(_clean_and_close(candidate))
        except json.JSONDecodeError:
            cut = _last_comma_outside_strings(candidate)
            if cut is None:
                break
            candidate = candidate[:cut]
    raise ValueError("reply contains JSON that could not be repaired")


def _fit_to_schema(data: object, schema: type[BaseModel]) -> object:
    """If the model sent a bare list but the schema is {field: [...]}, wrap it."""
    fields = list(schema.model_fields)
    if isinstance(data, list) and len(fields) == 1:
        return {fields[0]: data}
    return data


# ------------------------------------------------------------------ HTTP backends


_DAILY_CAP = re.compile(r"per day|\(TPD\)|\(RPD\)|daily (token|request)? ?limit", re.IGNORECASE)
_TRY_AGAIN = re.compile(r"try again in\s+((?:\d+(?:\.\d+)?(?:ms|h|m|s))+)", re.IGNORECASE)
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)", re.IGNORECASE)
_UNIT_SECONDS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}


def rate_limit_wait(response: requests.Response) -> float | None:
    """Seconds a 429 response asks us to wait: Retry-After header first, then the error text.

    Groq-style messages say e.g. "Please try again in 1.2s", "in 2m3.5s" or "in 450ms".
    Returns None when neither says, so the caller falls back to exponential backoff.
    """
    raw = response.headers.get("Retry-After")
    if raw is not None:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass  # HTTP-date form; try the message instead
    match = _TRY_AGAIN.search(response.text or "")
    if not match:
        return None
    return sum(float(n) * _UNIT_SECONDS[unit.lower()] for n, unit in _DURATION_PART.findall(match.group(1)))


class RejectedRequest(LLMError):
    """A non-retryable 4xx. Carries the parsed error body (never the request headers)."""

    def __init__(self, message: str, status: int, body: object) -> None:
        super().__init__(message)
        self.status, self.body = status, body


def _json_or_none(response: requests.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None


def recovered_generation(exc: RejectedRequest) -> str | None:
    """Model text from a Groq-style 400 'tool_use_failed' error, if present.

    Reasoning models like gpt-oss sometimes emit their native tool-call format when a prompt
    describes tools. The server then rejects the reply because the request declared no
    native tools, but returns the model's text as `failed_generation`. That text is usually
    our own {"name": ..., "arguments": ...} protocol, so it is still a usable reply.
    """
    error = exc.body.get("error") if isinstance(exc.body, dict) else None
    if exc.status == 400 and isinstance(error, dict) and error.get("code") == "tool_use_failed":
        text = error.get("failed_generation")
        return text if isinstance(text, str) and text.strip() else None
    return None


def post_with_retries(url: str, payload: dict, headers: dict, settings: Settings) -> dict:
    """POST JSON with exponential backoff on timeouts, connection errors, 429 and 5xx."""
    attempts = max(1, settings.max_retries + 1)
    last_problem = "unknown error"
    for attempt in range(attempts):
        delay = min(30.0, 2.0 ** attempt)  # 1, 2, 4, 8 ... seconds, capped
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=settings.timeout_s)
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_problem = f"{type(exc).__name__}"
        else:
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise LLMError(f"{url} returned non-JSON body") from exc
            # Body excerpt helps debugging; headers (which carry the key) are never included.
            last_problem = f"HTTP {response.status_code}: {response.text[:200]}"
            if response.status_code == 429:
                if _DAILY_CAP.search(response.text or ""):
                    # A per-day cap won't clear in a few retries (seen live: hours of crawling).
                    # The model name/limit are useful; the provider's org id is not included.
                    raise QuotaExhausted(f"{payload.get('model', 'the model')} hit the provider's daily "
                                         "token/request limit (HTTP 429)")
                wait = rate_limit_wait(response)
                delay = delay if wait is None else wait
            elif response.status_code < 500:
                raise RejectedRequest(f"{url} rejected the request ({last_problem})",
                                      response.status_code, _json_or_none(response))
        if attempt < attempts - 1:
            log.warning("LLM call failed (%s); retrying in %.1fs", last_problem, delay)
            _notify_wait("retry", delay, last_problem.split(":")[0])  # e.g. "HTTP 429", never the body
            _sleep(delay)
    raise LLMError(f"{url} failed after {attempts} attempts ({last_problem})")


def openai_backend(settings: Settings) -> Backend:
    """Any OpenAI-compatible /chat/completions API (Groq, OpenRouter, Together, HF, Gemini...)."""
    url = f"{settings.base_url}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if settings.api_key:
        headers["Authorization"] = f"Bearer {settings.api_key}"

    def call(prompt: str, temperature: float, model: str) -> str:
        call.last_usage = None  # type: ignore[attr-defined]
        payload = {"model": model, "temperature": temperature, "max_tokens": settings.max_tokens,
                   "messages": [{"role": "user", "content": prompt}]}
        if settings.reasoning_effort:  # model-specific: unsupported values get HTTP 400
            payload["reasoning_effort"] = settings.reasoning_effort
        try:
            data = post_with_retries(url, payload, headers, settings)
            usage = data.get("usage") if isinstance(data, dict) else None
            if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
                # Real count, including hidden reasoning tokens; lets the throttle settle exactly.
                call.last_usage = usage["total_tokens"]  # type: ignore[attr-defined]
        except RejectedRequest as exc:
            recovered = recovered_generation(exc)
            if recovered is None:
                raise
            log.info("recovered model text from a tool_use_failed rejection")
            return recovered
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected response shape from chat/completions") from exc
        if choice.get("finish_reason") == "length":
            raise TruncatedReply(f"reply from {model!r} hit max_tokens={settings.max_tokens}")
        return content

    return call


def ollama_backend(settings: Settings) -> Backend:
    """A local Ollama server's /api/generate endpoint."""
    url = f"{settings.ollama_url}/api/generate"

    def call(prompt: str, temperature: float, model: str) -> str:
        payload = {"model": model, "prompt": prompt, "stream": False,
                   "options": {"temperature": temperature, "num_predict": settings.max_tokens,
                               # Ollama otherwise truncates long prompts to its small default context.
                               "num_ctx": settings.ollama_num_ctx}}
        data = post_with_retries(url, payload, {"Content-Type": "application/json"}, settings)
        if not isinstance(data, dict) or "response" not in data:
            raise LLMError("unexpected response shape from /api/generate")
        if data.get("done_reason") == "length":
            raise TruncatedReply(f"reply from {model!r} hit num_predict={settings.max_tokens}")
        return data["response"] or ""

    return call


def make_backend(settings: Settings) -> Backend:
    if settings.backend == "openai":
        return openai_backend(settings)
    if settings.backend == "ollama":
        return ollama_backend(settings)
    raise ValueError(f"Unknown FORGE_BACKEND {settings.backend!r}; use 'openai' or 'ollama'.")


# ------------------------------------------------------------------ client


def approx_tokens(text: str) -> int:
    """Rough token estimate (about 4 characters per token for English)."""
    return max(1, len(text) // 4) if text else 0


class TokenThrottle:
    """Client-side tokens-per-minute limiter over a rolling 60-second window.

    Each call reserves its *worst case* (prompt estimate + max output tokens) so we stay
    under the provider's limit instead of discovering it through 429s. Once the call is
    done, `settle` replaces the reservation with the real count when the API reports one,
    so a short reply doesn't keep blocking the window. `clock` and `sleep` are injectable
    so tests can run on a fake clock.
    """

    WINDOW_S = 60.0

    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] | None = None) -> None:
        self.limit = limit
        self._clock = clock
        self._sleep = sleep or (lambda s: _sleep(s))  # late-bound so tests can patch _sleep
        self._spent: list[list] = []                  # [timestamp, tokens], oldest first
        self._lock = threading.RLock()
        self._local = threading.local()

    def _used(self, now: float) -> int:
        self._spent = [e for e in self._spent if now - e[0] < self.WINDOW_S]
        return sum(e[1] for e in self._spent)

    def settle(self, entry: list | None, actual_tokens: int) -> None:
        """Replace a reservation made by `acquire` with the tokens actually used."""
        if entry is not None:
            entry[1] = max(0, actual_tokens)

    @property
    def last_entry(self) -> list | None:
        """The reservation made by this thread's latest acquire (per thread: chat and builds share models)."""
        return getattr(self._local, "entry", None)

    def acquire(self, tokens: int) -> float:
        """Block until `tokens` fit in the window, record them, and return seconds waited.

        Serialised with a lock: concurrent callers (a build and a chat request) queue up here,
        which is exactly what a shared per-minute budget needs.
        """
        with self._lock:
            return self._acquire(tokens)

    def _acquire(self, tokens: int) -> float:
        self._local.entry = None
        if self.limit <= 0:
            return 0.0
        now = self._clock()
        used = self._used(now)
        wait = 0.0
        if used + tokens > self.limit and self._spent:
            # Free tokens oldest-first until the new call fits (or the window is empty).
            freed = used
            for stamp, n in self._spent:
                freed -= n
                wait = stamp + self.WINDOW_S - now
                if freed + tokens <= self.limit:
                    break
            wait = max(0.0, wait)
            print(f"throttling {wait:.1f}s (token budget {self.limit}/min)", file=sys.stderr, flush=True)
            _notify_wait("throttle", wait, f"token budget {self.limit}/min")
            self._sleep(wait)
            now = self._clock()
            self._used(now)
        self._local.entry = [now, tokens]
        self._spent.append(self._local.entry)
        return wait


class BudgetExceeded(Exception):
    """The run's LLM call budget is spent. Deliberately NOT an LLMError: code that recovers
    from model failures (fallback replies, template prompts) must not swallow it; the
    pipeline catches it at the top, stops gracefully and still writes the report."""


class QuotaExhausted(BudgetExceeded):
    """The provider's daily quota for a model is used up. Like BudgetExceeded it stops the
    build cleanly (with a report) instead of turning into fallback answers; an LLM configured
    with a fallback model switches to it instead (see LLM.complete)."""


class Budget:
    """A call budget shared by every LLM object in one run (generator, agent and judge)."""

    def __init__(self, max_calls: int | None = None) -> None:
        self.max_calls = max_calls
        self.used = 0
        self.stop_reason: str | None = None

    def stop(self, reason: str) -> None:
        """End the run at its next model call, through the same clean stop as a spent budget."""
        self.stop_reason = reason

    def spend(self) -> None:
        if self.stop_reason:
            raise BudgetExceeded(self.stop_reason)
        if self.max_calls is not None and self.used >= self.max_calls:
            raise BudgetExceeded(f"LLM call budget of {self.max_calls} calls is spent")
        self.used += 1


# One shared throttle per (endpoint, model, limit), so LLM objects on the same quota share
# a budget, while a client configured with a different limit gets its own.
_THROTTLES: dict[tuple[str, str, int], TokenThrottle] = {}


class LLM:
    """One model behind one backend, with call and token counters for budgeting."""

    def __init__(self, model: str, backend: Backend | None = None,
                 settings: Settings | None = None, throttle: TokenThrottle | None = None,
                 budget: Budget | None = None,
                 fallback: tuple[str, Settings, Backend | None] | None = None) -> None:
        self.settings = settings or get_settings()
        self.model = model
        self.budget = budget
        self._configure(model, self.settings, backend, throttle)
        # (model, settings, backend) to switch to when the provider's daily quota runs out.
        self.fallback = fallback
        self.fallback_event: dict[str, str] | None = None
        self.calls = 0
        self.approx_tokens = 0

    def _configure(self, model: str, settings: Settings, backend: Backend | None,
                   throttle: TokenThrottle | None = None) -> None:
        self.model, self.settings = model, settings
        self._backend = backend or make_backend(settings)
        # Only hosted APIs have per-minute quotas; injected fakes and local Ollama skip it
        # unless a throttle is passed explicitly.
        if throttle is None and backend is None and settings.backend == "openai":
            key = (settings.base_url, model, settings.tpm_limit)
            throttle = _THROTTLES.setdefault(key, TokenThrottle(settings.tpm_limit))
        self._throttle = throttle

    @property
    def backend_name(self) -> str:
        """e.g. "ollama" or "openai @ api.groq.com" (host only: never a key or full URL)."""
        if self.settings.backend == "ollama":
            return "ollama (local)" if "localhost" in self.settings.ollama_url or "127.0.0.1" in self.settings.ollama_url else "ollama"
        host = re.sub(r"^https?://", "", self.settings.base_url).split("/")[0]
        return f"{self.settings.backend} @ {host}"

    def __repr__(self) -> str:
        return f"LLM(model={self.model!r}, calls={self.calls})"

    def _switch_to_fallback(self, reason: Exception) -> None:
        model, settings, backend = self.fallback  # type: ignore[misc]
        before = f"{self.model} ({self.backend_name})"
        self._configure(model, settings, backend)
        self.fallback = None  # switch once; a second exhaustion stops the build
        self.fallback_event = {"from": before, "to": f"{self.model} ({self.backend_name})", "reason": str(reason),
                               "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        log.warning("switched %s -> %s: %s", before, self.fallback_event["to"], reason)

    def complete(self, prompt: str, temperature: float = 0.2) -> str:
        """Send one prompt, return the raw reply text."""
        if self.budget:
            self.budget.spend()  # raises BudgetExceeded before any network traffic
        entry = None
        if self._throttle:
            self._throttle.acquire(approx_tokens(prompt) + self.settings.max_tokens)
            entry = self._throttle.last_entry
        self.calls += 1
        try:
            reply = self._backend(prompt, temperature, self.model)  # on error the reservation stays
        except QuotaExhausted as exc:
            if not self.fallback:
                raise
            self._switch_to_fallback(exc)
            reply = self._backend(prompt, temperature, self.model)
        actual = getattr(self._backend, "last_usage", None)
        used = actual if isinstance(actual, int) else approx_tokens(prompt) + approx_tokens(reply)
        self.approx_tokens += used
        if self._throttle and isinstance(actual, int):
            self._throttle.settle(entry, actual)
        return reply

    def complete_json(self, prompt: str, schema: type[T], temperature: float = 0.0,
                      attempts: int | None = None) -> T:
        """Ask for JSON matching `schema`; repair, validate, and re-ask on failure."""
        attempts = attempts or self.settings.json_attempts
        current_prompt = prompt
        problem = ""
        for _ in range(max(1, attempts)):
            try:
                reply = self.complete(current_prompt, temperature)
                data = _fit_to_schema(parse_json_loose(reply), schema)
                return schema.model_validate(data)
            except TruncatedReply:
                problem = (f"the reply was cut off at the {self.settings.max_tokens}-token output "
                           "limit; give a shorter answer with brief list items")
                log.info("truncated reply from %s", self.model)
                current_prompt = prompt + "\n\n" + render_prompt("json_nudge", error=problem)
            except (ValueError, ValidationError) as exc:
                problem = _short_error(exc)
                log.info("invalid JSON from %s: %s", self.model, problem)
                current_prompt = prompt + "\n\n" + render_prompt("json_nudge", error=problem)
        raise LLMError(f"model {self.model!r} gave no valid {schema.__name__} "
                       f"after {attempts} attempts (last problem: {problem})")


def _short_error(exc: Exception) -> str:
    """A compact error description suitable for feeding back to a model."""
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(map(str, e['loc'])) or 'root'}: {e['msg']}" for e in exc.errors()[:5]]
        return "; ".join(parts)
    return str(exc)[:300]


def llm_for(role: str, settings: Settings | None = None, budget: Budget | None = None) -> LLM:
    """A client for one role ("gen" or "judge") with that role's backend, URL, key and timeout.

    The judge also gets a fallback when FORGE_JUDGE_FALLBACK_MODEL is set: if the judge's
    provider reports its daily quota is used up, the client switches to the fallback (by
    default a local Ollama model) and records the switch for the report.
    """
    from .config import role_model, role_settings

    base = settings or get_settings()
    fallback = None
    if role == "judge" and role_model(base, "judge_fallback"):
        fb_settings = role_settings(base, "judge_fallback")
        if not os.getenv("FORGE_JUDGE_FALLBACK_BACKEND"):
            fb_settings = replace(fb_settings, backend="ollama")
        fallback = (role_model(base, "judge_fallback"), fb_settings, None)
    return LLM(role_model(base, role), settings=role_settings(base, role), budget=budget, fallback=fallback)
