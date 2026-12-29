"""One structured AI call, sent to Gemini or Claude.

Keys come from the environment or the private .env file, never from code.
Gemini is used when GEMINI_API_KEY is set; LLM_PROVIDER=claude or gemini overrides that.
"""
import json
import logging
import os
import time
from pathlib import Path

import anthropic
import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
log = logging.getLogger("psx.ai")

NAMES = {"gemini": "Gemini", "claude": "Claude"}
MODELS = {
    "gemini": {"summary": "gemini-3.8-flash", "screen": "gemini-3.5-flash-lite"},
    "claude": {"summary": "claude-sonnet-5-6", "screen": "claude-haiku-5-5"},
}
BUSY_WAITS = (1, 3)  # seconds before asking again when the provider says it is busy


class Unavailable(Exception):
    """The AI could not be used. The message is safe to show to users."""


def _gemini_key():
    return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()


def provider():
    chosen = os.environ.get("LLM_PROVIDER", "").strip().lower()
    return chosen if chosen in MODELS else "gemini" if _gemini_key() else "claude"


def model(task):
    return os.environ.get(f"LLM_MODEL_{task.upper()}", "").strip() or MODELS[provider()][task]


def call(schema, task, system, content):
    """Return an instance of `schema`, or raise Unavailable. `task` is "summary" or "screen"."""
    name = provider()
    try:
        return (_gemini if name == "gemini" else _claude)(schema, task, system, content)
    except (ValidationError, json.JSONDecodeError):
        raise Unavailable(f"{NAMES[name]} returned an incomplete answer") from None


def _status(name, code, message):
    log.warning("%s error %s: %s", name, code, message)
    if code in (401, 403) or "api key" in str(message).lower():
        return Unavailable(f"{name} rejected the key or sign-in")
    if code == 429:
        return Unavailable(f"{name}'s usage limit was reached")
    return Unavailable(f"{name} returned an error ({code})")


def _gemini(schema, task, system, content):
    if not _gemini_key():
        raise Unavailable("No AI key is set")
    options = types.HttpOptions(timeout=25_000, retry_options=types.HttpRetryOptions(attempts=1))
    try:
        with genai.Client(api_key=_gemini_key(), http_options=options) as client:
            config = types.GenerateContentConfig(
                system_instruction=system, max_output_tokens=8000,
                thinking_config=types.ThinkingConfig(thinking_level="low"),
                response_mime_type="application/json", response_json_schema=schema.model_json_schema())
            for wait in (*BUSY_WAITS, None):
                try:
                    response = client.models.generate_content(model=model(task), contents=content, config=config)
                    break
                except errors.APIError as error:
                    if error.code != 503 or wait is None:  # slow failures are not repeated: someone is waiting
                        raise
                    time.sleep(wait)
    except errors.APIError as error:
        raise _status("Gemini", error.code, error.message) from None
    except (httpx2.HTTPError, OSError) as error:
        log.warning("Gemini connection failed: %s", type(error).__name__)
        raise Unavailable("Gemini could not be reached") from None
    reason = response.candidates[0].finish_reason if response.candidates else None
    if reason != types.FinishReason.STOP or not response.text:
        raise Unavailable(f"Gemini did not finish ({reason.value if reason else 'blocked'})")
    return schema.model_validate_json(response.text)


def _claude(schema, task, system, content):
    request = {}
    if task == "summary":  # if a safety filter declines, the API retries on another model
        request = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        client = anthropic.Anthropic(timeout=45, max_retries=1)
        response = client.beta.messages.parse(
            model=model(task), max_tokens=8000, system=system, output_format=schema,
            output_config={"effort": "low"}, messages=[{"role": "user", "content": content}], **request)
    except anthropic.APIStatusError as error:
        raise _status("Claude", error.status_code, error.message) from None
    except anthropic.APIConnectionError:
        raise Unavailable("Claude could not be reached") from None
    except (anthropic.AnthropicError, TypeError) as error:
        # The SDK raises TypeError when no credentials are configured.
        log.warning("Claude not configured: %s", error)
        raise Unavailable("No AI key is set") from None
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise Unavailable(f"Claude did not finish ({response.stop_reason})")
    return response.parsed_output
