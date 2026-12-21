"""Hosted role selection. Quotas are shared by all warm and cold instances."""
from ..llm.clients import LLMError, OpenAICompatibleClient, RouterClient
from ..observability import calls
from .supabase import SupabaseError


def estimate(text):
    return len(text.encode()) - len(text.encode("ascii", "ignore")) // 2


class PacedGroq(OpenAICompatibleClient):
    def __init__(self, size, url, key, admin):
        super().__init__(f"openai/gpt-oss-{size}", url, key, timeout=8, max_retries=0)
        self.size = size
        self.admin = admin

    def _post(self, payload, stream=False):
        # Reserve output including hidden reasoning. Use wider estimates for non-ASCII text.
        payload["reasoning_effort"] = "low"
        payload["max_tokens"] = max(384, payload["max_tokens"])
        cost = 160 + payload["max_tokens"]
        for message in payload["messages"]:
            cost += 12 + estimate(message["content"])
        if self.admin is None or cost > 8000:
            raise LLMError("No Groq capacity for this request")
        try:
            allowed = self.admin.rpc("reserve_groq_call", {"bucket": self.size, "n": cost})
        except SupabaseError as exc:
            raise LLMError("Groq capacity unavailable") from exc
        if allowed is not True:
            raise LLMError("Groq capacity unavailable")
        return super()._post(payload, stream=stream)

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None):
        # Collect private planner/judge output locally. Only parsed decisions leave the role.
        if calls.current_role() in ("route", "rewrite", "judge", "condense"):
            pieces = []
            for part in self.stream(messages, temperature=temperature, max_tokens=max_tokens):
                if not pieces:
                    calls.first_fragment()
                pieces.append(part)
            return "".join(pieces)
        return super().generate(messages, temperature=temperature, max_tokens=max_tokens, json_schema=json_schema)


class RoleRouter(RouterClient):
    def __init__(self, cloudflare, url, key, admin):
        small = ("Groq", PacedGroq("20b", url, key, admin))
        large = ("Groq", PacedGroq("120b", url, key, admin))
        # Preserve the existing background worker order. Both paths share the SQL reservation.
        super().__init__([*cloudflare, large])
        self.fast = RouterClient([small, *cloudflare])
        self.checker = RouterClient([large, *cloudflare])

    def can_split_check(self, contexts):
        # Sending a long evidence set twice could exhaust the minute allowance
        # on the second half of this answer. Leave headroom for verdicts.
        return sum(estimate(rc.chunk.text[:1800]) for rc in contexts) <= 2800

    def generate(self, messages, **options):
        role = calls.current_role()
        if role == "judge":
            return self.checker.generate(messages, **options)
        if role in ("route", "rewrite", "condense"):
            return self.fast.generate(messages, **options)
        return super().generate(messages, **options)

    def stream(self, messages, **options):
        yield from self.fast.stream(messages, **options)
