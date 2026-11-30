"""Web-server limits and paths. LLM settings stay in forgeai.config (env / .env / Space secrets)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
STOPPED_BY_PERSON = "stopped by a person"
ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt", ".csv"}


def _runs_dir() -> Path:
    # FORGE_RUNS_DIR lets a deployment keep runs on persistent storage (e.g. /data on a Space).
    return Path(os.getenv("FORGE_RUNS_DIR") or ROOT / "runs")


@dataclass(frozen=True)
class ServerConfig:
    runs_dir: Path = field(default_factory=_runs_dir)
    frontend_dir: Path = ROOT / "frontend" / "dist"
    showcase: frozenset[str] = frozenset({"hr_build", "procurement_build"})
    max_upload_bytes: int = 20 * 1024 * 1024
    max_files: int = 15
    max_queue: int = 3                 # builds waiting behind the running one
    builds_per_hour: int = 6           # per client
    chats_per_minute: int = 20         # per client
    checkpoint_timeout_s: int = 3600   # an unanswered human checkpoint expires
    default_max_llm_calls: int = 250   # fits a Groq free-tier day for one build
    default_max_iters: int = 3
    dev_cors: bool = field(default_factory=lambda: os.getenv("FORGE_DEV", "") == "1")
