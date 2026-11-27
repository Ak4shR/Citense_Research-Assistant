"""Application settings.

Settings are resolved in this order (later wins):
1. defaults defined on :class:`Settings`
2. ``<workspace>/settings.json`` (written by the Settings page in the UI)
3. environment variables prefixed with ``CITENSE_`` (e.g. ``CITENSE_LLM_MODEL``)

A ``.env`` file in the project root is loaded automatically when python-dotenv is installed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent

LLMProvider = Literal["openai_compatible", "extractive"]

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


class Settings(BaseModel):
    """All tunable knobs of Citense in one place."""

    # --- storage -----------------------------------------------------------
    workspace: Path = Field(default=PROJECT_ROOT / "workspace", description="Folder for DB, PDFs, traces.")

    # --- ingestion ---------------------------------------------------------
    chunk_size: int = Field(220, ge=50, le=2000, description="Target chunk length in words.")
    chunk_overlap: int = Field(40, ge=0, le=500, description="Overlap between chunks in words.")
    drop_references: bool = Field(True, description="Skip the References/Bibliography section when chunking.")

    # --- retrieval ---------------------------------------------------------
    embedding_model: str = Field("BAAI/bge-small-en-v1.5", description="sentence-transformers model or 'hashing'.")
    reranker_model: str = Field("cross-encoder/ms-marco-MiniLM-L-6-v2", description="Cross-encoder or 'lexical' / 'none'.")
    retrieval_mode: Literal["hybrid", "dense", "bm25"] = "hybrid"
    candidates_per_retriever: int = Field(30, ge=5, le=200)
    rerank_top_n: int = Field(20, ge=1, le=200, description="How many fused candidates go to the reranker.")
    top_k: int = Field(6, ge=1, le=30, description="Chunks passed to the LLM as context.")
    rrf_k: int = Field(60, ge=1, le=1000, description="Reciprocal-rank-fusion constant.")
    dense_weight: float = Field(1.0, ge=0.0, le=5.0)
    bm25_weight: float = Field(1.0, ge=0.0, le=5.0)
    use_reranker: bool = True
    min_relevance: float = Field(0.0, description="Below this fused/rerank score the evidence is considered insufficient.")
    min_rerank_score: float = Field(0.02, ge=0.0, le=1.0,
                                    description="If the best cross-encoder score is below this, refuse (no relevant evidence).")

    # --- query transformation ------------------------------------------------
    use_query_rewriting: bool = Field(True, description="LLM rewrites the question into alternative search queries.")
    n_query_rewrites: int = Field(3, ge=1, le=6)
    use_hyde: bool = Field(True, description="HyDE: search with an LLM-written hypothetical answer passage.")
    use_langchain: bool = Field(True, description="Run generation through a LangChain LCEL chain when installed.")

    # --- generation --------------------------------------------------------
    # Default: Llama 3.3 70B on Cloudflare Workers AI (free daily allocation, OpenAI-compatible API).
    # {ACCOUNT_ID} in the base URL is filled from llm_account_id. Any OpenAI-compatible hosted API works here.
    # Groq and Gemini (both free tiers) are optional fallbacks: when the primary service is rate-limited or out
    # of its daily quota, requests fail over to the next configured provider. No local models.
    llm_provider: LLMProvider = "openai_compatible"
    llm_model: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    llm_base_url: str = "https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1"
    llm_account_id: str = Field("", description="Cloudflare account ID (fills {ACCOUNT_ID} in the base URL).")
    llm_api_key: str = ""
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"

    # --- storage backend ------------------------------------------------------
    database_url: str = Field("", description="Postgres URL (e.g. Supabase/Neon free tier). Empty: SQLite in the workspace.")
    upload_ttl_hours: float = Field(24.0, ge=0.0, le=24 * 30,
                                    description="Visitor uploads are deleted after this many hours (0 = keep).")
    temperature: float = Field(0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(900, ge=64, le=8192)
    request_timeout: int = Field(180, ge=5, le=1200)

    # --- guardrails --------------------------------------------------------
    min_faithfulness: float = Field(0.6, ge=0.0, le=1.0, description="Answers below this support score are flagged.")
    support_threshold: float = Field(0.5, ge=0.0, le=1.0, description="Per-sentence lexical support needed to count as grounded.")
    nli_model: str = Field("cross-encoder/nli-deberta-v3-xsmall", description="NLI cross-encoder, 'lexical' or 'none'.")
    entailment_threshold: float = Field(0.5, ge=0.0, le=1.0, description="Min entailment probability for a supported claim.")
    strict_mode: bool = Field(True, description="Remove unsupported sentences from the final answer instead of only flagging.")

    # --- observability -----------------------------------------------------
    enable_tracing: bool = True
    langsmith_project: str = "citense"

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _legacy_provider(cls, v: Any) -> Any:
        return "openai_compatible" if v == "ollama" else v  # local models were removed

    @field_validator("workspace", mode="before")
    @classmethod
    def _expand(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = Path(os.path.expandvars(os.path.expanduser(v)))
        return v

    # ---------------------------------------------------------------- paths
    @property
    def llm_endpoint(self) -> str:
        """Base URL with {ACCOUNT_ID} filled in (left as-is when no account ID is set)."""
        if "{ACCOUNT_ID}" in self.llm_base_url and self.llm_account_id.strip():
            return self.llm_base_url.replace("{ACCOUNT_ID}", self.llm_account_id.strip())
        return self.llm_base_url

    @property
    def db_path(self) -> Path:
        return self.workspace / "citense.db"

    @property
    def pdf_dir(self) -> Path:
        return self.workspace / "pdfs"

    @property
    def trace_dir(self) -> Path:
        return self.workspace / "traces"

    @property
    def eval_dir(self) -> Path:
        return self.workspace / "eval"

    @property
    def settings_file(self) -> Path:
        return self.workspace / "settings.json"

    def ensure_dirs(self) -> None:
        for p in (self.workspace, self.pdf_dir, self.trace_dir, self.eval_dir):
            p.mkdir(parents=True, exist_ok=True)

    # --------------------------------------------------------------- persist
    def save(self) -> Path:
        self.ensure_dirs()
        data = self.model_dump(mode="json", exclude={"workspace", "llm_api_key", "groq_api_key",
                                                         "gemini_api_key", "database_url"})
        self.settings_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return self.settings_file


def _primary_problem(s: "Settings") -> str:
    url = s.llm_endpoint
    if "{ACCOUNT_ID}" in url:
        return "Cloudflare account ID missing"
    if not s.llm_api_key:
        return "API token missing"
    if any(h in url for h in ("localhost", "127.0.0.1", "0.0.0.0")):
        return "local endpoints are not supported - use a hosted API"
    return ""


def llm_providers(s: "Settings") -> list[tuple[str, str, str, str]]:
    """Hosted providers that have credentials, in fail-over order: (label, model, base_url, api_key)."""
    if s.llm_provider != "openai_compatible":
        return []
    out = []
    if not _primary_problem(s):
        label = "Cloudflare Workers AI" if "cloudflare" in s.llm_endpoint else "Primary"
        out.append((label, s.llm_model, s.llm_endpoint, s.llm_api_key))
    if s.groq_api_key.strip():
        out.append(("Groq", s.groq_model, GROQ_BASE_URL, s.groq_api_key.strip()))
    if s.gemini_api_key.strip():
        out.append(("Google Gemini", s.gemini_model, GEMINI_BASE_URL, s.gemini_api_key.strip()))
    return out


def llm_config_problem(s: "Settings") -> str:
    """Why no AI service can be used (missing credentials), or '' if at least one provider is configured.
    Pure check - no network call."""
    if s.llm_provider != "openai_compatible" or llm_providers(s):
        return ""
    return f"AI service not connected: {_primary_problem(s)}. Run `citense configure` or add the hosting secrets."


def _env_overrides() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in Settings.model_fields:
        env = os.environ.get(f"CITENSE_{name.upper()}")
        if env is not None:
            out[name] = env
    # conventional names for API keys
    if "llm_api_key" not in out:
        for key in ("CLOUDFLARE_API_TOKEN", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "CITENSE_API_KEY"):
            if os.environ.get(key):
                out["llm_api_key"] = os.environ[key]
                break
    if "groq_api_key" not in out and os.environ.get("GROQ_API_KEY"):
        out["groq_api_key"] = os.environ["GROQ_API_KEY"]
    if "gemini_api_key" not in out:
        for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            if os.environ.get(key):
                out["gemini_api_key"] = os.environ[key]
                break
    if "database_url" not in out and os.environ.get("DATABASE_URL"):
        out["database_url"] = os.environ["DATABASE_URL"]
    if "llm_account_id" not in out and os.environ.get("CLOUDFLARE_ACCOUNT_ID"):
        out["llm_account_id"] = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    return out


def load_settings(workspace: str | Path | None = None, **overrides: Any) -> Settings:
    """Build settings from defaults + settings.json + env vars + explicit overrides."""
    env = _env_overrides()
    ws = workspace or overrides.pop("workspace", None) or env.pop("workspace", None)
    db_url = overrides.get("database_url") or env.get("database_url")
    if not ws and db_url:  # everything durable lives in the database; disk is only a scratch cache
        import tempfile

        ws = Path(tempfile.gettempdir()) / "citense-cache"
    base = Settings(workspace=ws) if ws else Settings()
    data: dict[str, Any] = {}
    if base.settings_file.exists():
        try:
            data = json.loads(base.settings_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    data.update(env)
    data.update(overrides)
    data["workspace"] = base.workspace
    known = {k: v for k, v in data.items() if k in Settings.model_fields}
    settings = Settings(**known)
    settings.ensure_dirs()
    return settings
