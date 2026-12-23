import os
from pathlib import Path
from threading import Lock

from dotenv import load_dotenv
from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq, RateLimitError

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False, interpolate=False)
MODEL_NAME = os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"


class AnalysisUnavailable(RuntimeError):
    """Only public, fixed messages and numeric delay hints cross the API boundary."""

    def __init__(self, message, status_code=503, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class OptionalGroq:
    """AI configuration must not gate registration or local analytics."""
    _client = None
    _lock = Lock()

    @property
    def chat(self):
        key = os.getenv("GROQ_API_KEY", "").strip()
        if not key:
            raise AnalysisUnavailable("This question needs Groq. Configure GROQ_API_KEY on the server.")
        with self._lock:
            if self._client is None:
                self._client = Groq(api_key=key, timeout=12, max_retries=0)
        return self._client.chat


client = OptionalGroq()


def completion(provider, **options):
    """Translate provider errors without forwarding raw responses or headers."""
    try:
        return provider.chat.completions.create(**options)
    except RateLimitError as exc:
        hint = exc.response.headers.get("retry-after", "")
        delay = max(1, int(hint)) if hint.isascii() and hint.isdigit() and len(hint) <= 5 else 60
        raise AnalysisUnavailable(f"Groq rate limit reached. Retry in {delay} seconds.", 429, delay) from None
    except APITimeoutError:
        raise AnalysisUnavailable("Groq timed out. Try again later.", 504) from None
    except APIConnectionError:
        raise AnalysisUnavailable("Could not connect to Groq. Try again later.") from None
    except APIStatusError as exc:
        if exc.status_code in (401, 403, 404):
            raise AnalysisUnavailable("Check the Groq credentials and model access on the server.") from None
        raise AnalysisUnavailable("Groq could not complete the analysis. Try again later.") from None
