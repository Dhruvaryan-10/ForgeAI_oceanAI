"""All runtime settings, read from environment variables (plus an optional .env file).

Nothing secret is hard-coded. `get_settings()` re-reads the environment on every call,
so tests can monkeypatch variables without worrying about import order.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

from dotenv import load_dotenv

# Load a local .env if one exists. Variables already set in the real environment win.
load_dotenv(override=False)

# Hard product limit, enforced in code no matter how many questions the model proposes.
MAX_CLARIFYING_QUESTIONS = 5

VALID_BACKENDS = ("openai", "ollama")


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a number, got {raw!r}") from exc


def _env_int(name: str, default: int) -> int:
    return int(_env_float(name, default))


@dataclass(frozen=True)
class Settings:
    """A read-only snapshot of configuration for one run."""

    backend: str            # "openai" (any OpenAI-compatible API) or "ollama"
    base_url: str           # OpenAI-compatible root, e.g. https://api.groq.com/openai/v1
    api_key: str            # never printed: see __repr__
    ollama_url: str
    gen_model: str          # writes questions and requirements (and later, the agent)
    judge_model: str        # grades answers in a later stage; should differ from gen_model
    timeout_s: float        # per HTTP request
    max_retries: int        # HTTP-level retries on 429 / 5xx / timeouts
    tpm_limit: int          # client-side tokens/minute budget per model (0 = no throttle)
    max_tokens: int         # output cap per call, so verbose/reasoning models can't burn the budget
    reasoning_effort: str   # e.g. "low" for gpt-oss; "" = not sent (unsupported models reject it)
    seed: int               # every random choice (eval sampling, train/hold-out split, judge order)
    json_attempts: int      # how many times complete_json asks before giving up
    hopeless_score: float   # best retrieval score below this: topic is simply not in the docs
    supported_score: float  # best retrieval score at/above this: strong lexical evidence
    top_k: int              # excerpts shown to the LLM groundability check
    ollama_num_ctx: int = 8192  # Ollama's default context silently truncates long agent prompts

    def __repr__(self) -> str:
        # The dataclass default repr would print the key into logs and tracebacks.
        key_state = "set" if self.api_key else "unset"
        return (f"Settings(backend={self.backend!r}, gen_model={self.gen_model!r}, "
                f"judge_model={self.judge_model!r}, api_key=<{key_state}>)")

    def problems(self) -> list[str]:
        """Human-readable configuration warnings. None of these stop a run."""
        out: list[str] = []
        if self.backend not in VALID_BACKENDS:
            out.append(f"FORGE_BACKEND={self.backend!r} is not one of {VALID_BACKENDS}.")
        for role in ("gen", "judge"):
            rs = role_settings(self, role)
            if rs.backend not in VALID_BACKENDS:
                out.append(f"FORGE_{role.upper()}_BACKEND={rs.backend!r} is not one of {VALID_BACKENDS}.")
            elif rs.backend == "openai" and not rs.api_key:
                out.append(f"No API key for the {role} role (FORGE_{role.upper()}_API_KEY or FORGE_API_KEY); "
                           "the OpenAI-compatible API will probably reject calls.")
        if self.judge_model == self.gen_model:
            out.append("FORGE_JUDGE_MODEL is the same as FORGE_GEN_MODEL; a different judge "
                       "reduces self-preference bias in later stages.")
        if not 0 <= self.hopeless_score < self.supported_score:
            out.append("Expected 0 <= FORGE_HOPELESS_SCORE < FORGE_SUPPORTED_SCORE.")
        return out


def get_settings() -> Settings:
    """Build Settings from the current environment."""
    return Settings(
        backend=os.getenv("FORGE_BACKEND", "openai").strip().lower(),
        base_url=os.getenv("FORGE_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
        api_key=os.getenv("FORGE_API_KEY", ""),
        ollama_url=os.getenv("FORGE_OLLAMA_URL", "http://localhost:11434").rstrip("/"),
        gen_model=os.getenv("FORGE_GEN_MODEL", "llama-3.1-8b-instant"),
        judge_model=os.getenv("FORGE_JUDGE_MODEL", "llama-3.3-70b-versatile"),
        timeout_s=_env_float("FORGE_TIMEOUT", 60.0),
        max_retries=_env_int("FORGE_MAX_RETRIES", 4),
        tpm_limit=_env_int("FORGE_TPM_LIMIT", 7000),  # Groq free tier is 8000/min; keep headroom
        max_tokens=_env_int("FORGE_MAX_TOKENS", 800),
        reasoning_effort=os.getenv("FORGE_REASONING_EFFORT", "").strip().lower(),
        seed=_env_int("FORGE_SEED", 42),
        json_attempts=_env_int("FORGE_JSON_ATTEMPTS", 3),
        hopeless_score=_env_float("FORGE_HOPELESS_SCORE", 0.05),
        supported_score=_env_float("FORGE_SUPPORTED_SCORE", 0.15),
        top_k=_env_int("FORGE_TOP_K", 4),
        ollama_num_ctx=_env_int("FORGE_OLLAMA_NUM_CTX", 8192),
    )


ROLES = ("gen", "judge", "judge_fallback")
# Connection settings a role may override: FORGE_<ROLE>_<NAME>, e.g. FORGE_JUDGE_BASE_URL.
_ROLE_FIELDS = {"BACKEND": "backend", "BASE_URL": "base_url", "API_KEY": "api_key",
                "OLLAMA_URL": "ollama_url", "TIMEOUT": "timeout_s", "MAX_TOKENS": "max_tokens"}
# The judge also writes eval cases: batched JSON that an 800-token cap cut off (seen live).
JUDGE_DEFAULT_MAX_TOKENS = 2000


def role_settings(settings: Settings, role: str) -> Settings:
    """Settings for one role: the shared values, with that role's FORGE_<ROLE>_* overrides.

    Lets the agent/generator run on one backend (e.g. local Ollama) while the judge runs on
    another (e.g. Groq), each with its own URL, key and timeout. Unset overrides inherit the
    shared FORGE_* value, so single-backend setups need no new variables.
    """
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}; expected one of {ROLES}")
    prefix = f"FORGE_{role.upper()}_"
    changes: dict[str, object] = {}
    if role == "judge":
        changes["max_tokens"] = JUDGE_DEFAULT_MAX_TOKENS  # overridden below by FORGE_JUDGE_MAX_TOKENS
    for env_name, attr in _ROLE_FIELDS.items():
        raw = os.getenv(prefix + env_name)
        if raw is None or raw.strip() == "":
            continue
        if attr == "timeout_s":
            changes[attr] = _env_float(prefix + env_name, settings.timeout_s)
        elif attr == "max_tokens":
            changes[attr] = _env_int(prefix + env_name, settings.max_tokens)
        elif attr == "backend":
            changes[attr] = raw.strip().lower()
        elif attr in ("base_url", "ollama_url"):
            changes[attr] = raw.strip().rstrip("/")
        else:
            changes[attr] = raw
    return replace(settings, **changes) if changes else settings


def role_model(settings: Settings, role: str) -> str:
    if role == "gen":
        return settings.gen_model
    if role == "judge":
        return settings.judge_model
    return os.getenv("FORGE_JUDGE_FALLBACK_MODEL", "").strip()
