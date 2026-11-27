"""LangChain integration for answer generation.

Generation runs as a LangChain Expression Language (LCEL) chain::

    ChatPromptTemplate  |  chat model  |  StrOutputParser

* With Ollama, the chat model is LangChain's ``ChatOllama`` (``langchain-ollama``).
* With an OpenAI-compatible endpoint (Groq, LM Studio, OpenAI), it is ``ChatOpenAI``
  (``langchain-openai``) pointed at that base URL.
* If those packages are missing, Citense's own HTTP client is wrapped as a LangChain
  ``Runnable``, so the chain shape - and streaming - stay identical.

Retrieval and verification stay in Citense's own modules: the chain receives the already
retrieved, numbered sources, and its raw output goes through the guardrails afterwards.
"""
from __future__ import annotations

import logging
from typing import Any, Iterator, Optional

from ..config import Settings
from ..llm.clients import LLMClient, LLMError, Message
from .prompts import ANSWER_SYSTEM, ANSWER_USER

log = logging.getLogger(__name__)

try:  # optional dependency
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.runnables import RunnableLambda

    HAS_LANGCHAIN = True
except Exception:  # pragma: no cover - depends on environment
    HAS_LANGCHAIN = False


def _escape(template: str) -> str:
    """ChatPromptTemplate uses {var}; literal braces in our prompt text must be doubled."""
    return template.replace("{", "{{").replace("}", "}}")


def _native_chat_model(settings: Settings):
    """LangChain chat model for the configured provider, or None if its package is missing."""
    try:
        if settings.llm_provider == "ollama":
            from langchain_ollama import ChatOllama

            return ChatOllama(model=settings.llm_model, base_url=settings.llm_endpoint,
                              temperature=settings.temperature, num_predict=settings.max_tokens, num_ctx=8192)
        if settings.llm_provider == "openai_compatible":
            from langchain_openai import ChatOpenAI

            if "{ACCOUNT_ID}" in settings.llm_endpoint or \
                    (not settings.llm_api_key and "localhost" not in settings.llm_endpoint):
                return None  # no key: the Citense client raises a clear "add your API key" error instead
            headers = {"HTTP-Referer": "https://github.com/Ak4shR/citense", "X-Title": "Citense"} \
                if "openrouter" in settings.llm_endpoint else None
            return ChatOpenAI(model=settings.llm_model, base_url=settings.llm_endpoint,
                              api_key=settings.llm_api_key or "not-needed", temperature=settings.temperature,
                              max_tokens=settings.max_tokens, timeout=settings.request_timeout,
                              max_retries=4, default_headers=headers)
    except Exception as e:  # ImportError or bad config
        log.info("Native LangChain chat model unavailable (%s); wrapping Citense client", e)
    return None


def _friendly(e: Exception) -> str:
    """Readable message for provider errors raised inside LangChain (openai SDK exceptions etc.)."""
    msg, name = str(e), type(e).__name__
    if "401" in msg or "AuthenticationError" in name:
        return "API key rejected (401). Check it on the Settings page."
    if "429" in msg or "RateLimit" in name:
        return "Free-tier rate limit reached - wait a minute and try again."
    if "402" in msg:
        return "Out of credits (402). Use a ':free' model or add credits."
    return f"Generation failed: {msg[:300]}"


class LangChainGenerator:
    """Builds and runs the LCEL answer chain."""

    def __init__(self, settings: Settings, llm: LLMClient, prefer_native: bool = True):
        if not HAS_LANGCHAIN:
            raise ImportError("langchain-core is not installed")
        self.llm = llm
        prompt = ChatPromptTemplate.from_messages([
            ("system", _escape(ANSWER_SYSTEM)),
            ("human", _escape(ANSWER_USER).replace("{{context}}", "{context}").replace("{{question}}", "{question}")),
        ])
        model = _native_chat_model(settings) if prefer_native else None
        self.backend = type(model).__name__ if model is not None else f"Runnable({llm.name})"
        if model is None:
            model = RunnableLambda(self._invoke_client)  # streaming handled in .stream()
        self._model = model
        self.chain = prompt | model | StrOutputParser()
        self._prompt = prompt
        self._native = not isinstance(model, RunnableLambda)
        self.settings = settings

    # -- fallback model: Citense HTTP client behind a Runnable --------------------------
    def _to_messages(self, prompt_value: Any) -> list[Message]:
        msgs = []
        for m in prompt_value.to_messages():
            role = {"system": "system", "human": "user", "ai": "assistant"}.get(m.type, "user")
            msgs.append(Message(role, str(m.content)))
        return msgs

    def _invoke_client(self, prompt_value: Any) -> str:
        return self.llm.generate(self._to_messages(prompt_value), temperature=self.settings.temperature,
                                 max_tokens=self.settings.max_tokens)

    # -- public API -----------------------------------------------------------------------
    def invoke(self, context: str, question: str) -> str:
        try:
            return self.chain.invoke({"context": context, "question": question})
        except LLMError:
            raise
        except Exception as e:
            raise LLMError(_friendly(e)) from e

    def stream(self, context: str, question: str) -> Iterator[str]:
        try:
            if self._native:
                yield from self.chain.stream({"context": context, "question": question})
            else:
                pv = self._prompt.invoke({"context": context, "question": question})
                yield from self.llm.stream(self._to_messages(pv), temperature=self.settings.temperature,
                                           max_tokens=self.settings.max_tokens)
        except LLMError:
            raise
        except Exception as e:
            raise LLMError(_friendly(e)) from e


def build_generator(settings: Settings, llm: LLMClient) -> Optional[LangChainGenerator]:
    if not settings.use_langchain or llm.is_extractive or not HAS_LANGCHAIN:
        return None
    from ..llm.clients import OllamaClient, OpenAICompatibleClient

    try:
        # use LangChain's own chat models only for real providers (tests pass fake clients)
        return LangChainGenerator(settings, llm, prefer_native=isinstance(llm, (OllamaClient, OpenAICompatibleClient)))
    except Exception as e:  # pragma: no cover
        log.warning("LangChain chain could not be built: %s", e)
        return None
