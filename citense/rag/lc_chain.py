"""LangChain integration for answer generation.

Generation runs as a LangChain Expression Language (LCEL) chain::

    ChatPromptTemplate  |  chat model  |  StrOutputParser

The chat model step is Citense's own HTTP client (provider fail-over, retries, token normalisation)
wrapped as a LangChain ``Runnable``. LangChain's ``ChatOpenAI`` is deliberately not used: some hosts
stream numeric tokens as JSON numbers, which its message schema rejects mid-answer.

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


def _friendly(e: Exception) -> str:
    """Readable message for provider errors raised inside LangChain (openai SDK exceptions etc.)."""
    msg, name = str(e), type(e).__name__
    if "401" in msg or "AuthenticationError" in name:
        return "API key rejected (401). Check it with `citense configure`."
    if "429" in msg or "RateLimit" in name:
        return "Free-tier rate limit reached - wait a minute and try again."
    if "402" in msg:
        return "Out of credits (402)."
    return f"Generation failed: {msg[:300]}"


class LangChainGenerator:
    """Builds and runs the LCEL answer chain."""

    def __init__(self, settings: Settings, llm: LLMClient):
        if not HAS_LANGCHAIN:
            raise ImportError("langchain-core is not installed")
        self.llm = llm
        prompt = ChatPromptTemplate.from_messages([
            ("system", _escape(ANSWER_SYSTEM)),
            ("human", _escape(ANSWER_USER).replace("{{context}}", "{context}").replace("{{question}}", "{question}")),
        ])
        self.backend = f"Runnable({llm.name})"
        self._model = RunnableLambda(self._invoke_client)  # streaming handled in .stream()
        self.chain = prompt | self._model | StrOutputParser()
        self._prompt = prompt
        self.settings = settings

    # -- model step: Citense HTTP client behind a Runnable --------------------------------
    def _to_messages(self, prompt_value: Any) -> list[Message]:
        msgs = []
        for m in prompt_value.to_messages():
            role = {"system": "system", "human": "user", "ai": "assistant"}.get(m.type, "user")
            content = m.content if isinstance(m.content, str) else str(m.content)
            msgs.append(Message(role, content))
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
            pv = self._prompt.invoke({"context": context, "question": question})
            for tok in self.llm.stream(self._to_messages(pv), temperature=self.settings.temperature,
                                       max_tokens=self.settings.max_tokens):
                if tok is not None:
                    yield tok if isinstance(tok, str) else str(tok)
        except LLMError:
            raise
        except Exception as e:
            raise LLMError(_friendly(e)) from e


def build_generator(settings: Settings, llm: LLMClient) -> Optional[LangChainGenerator]:
    if not settings.use_langchain or llm.is_extractive or not HAS_LANGCHAIN:
        return None
    try:
        return LangChainGenerator(settings, llm)
    except Exception as e:  # pragma: no cover
        log.warning("LangChain chain could not be built: %s", e)
        return None
