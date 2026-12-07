"""LLM-based NLU using the Google Gemini API (google-genai SDK).

This is the ONLY file that talks to an LLM. The LLM only labels the message
(intent + slots); record facts always come from services/.

How one call works:
1. Send the user text with a short system prompt (nlu/prompts.py).
2. Ask for JSON that must follow RESPONSE_SCHEMA (structured output), temperature 0.
3. Check the JSON ourselves (validate_output): a bad intent raises LLMOutputError,
   a bad slot is just dropped. The caller (nlu.parse) falls back to rules on any error.

Timeout: the SDK timeout (HttpOptions.timeout, in MILLISECONDS) is handed to
httpx, which applies it per network step, not to the whole call, so a slow
server reply can take much longer (and the server needs it to be >= 10 s). We therefore also run the call in a worker
thread and stop waiting after SETTINGS.llm_timeout_s (call_with_deadline).
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from google import genai
from google.genai import types

from vaxassist.config import SETTINGS
from vaxassist.nlu.prompts import INTENTS, VACCINES, build_system_prompt
from vaxassist.nlu.schema import NLUResult
from vaxassist.services.records import normalise_pid

# JSON Schema the model's answer must follow. Only "intent" is required.
# only intent is mandatory/required
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "patient_id": {"type": "string", "description": "VX- plus 4 digits, e.g. VX-1024"},
        "dob": {"type": "string", "description": "date of birth as YYYY-MM-DD"},
        "vaccine": {"type": "string", "enum": VACCINES},
    },
    "required": ["intent"],
}

SYSTEM_PROMPT = build_system_prompt()

# The SDK sends its timeout to the server as a request deadline, and the server
# rejects anything under 10 s with HTTP 400 ("Minimum allowed deadline is 10s").
# So the SDK gets at least 10 s; our real limit stays SETTINGS.llm_timeout_s,
# enforced by call_with_deadline().
SDK_MIN_TIMEOUT_S = 10


class LLMOutputError(ValueError):
    """The model answered, but the answer is not usable (not JSON, or bad intent)."""


def get_client() -> genai.Client:
    """Create a Gemini client with a timeout and no automatic retries.

    No retries on purpose: on a 429 (free-tier rate limit) we want to fall
    back to the rule parser at once instead of making the user wait.
    The timeout here is only a first line of defence; see call_with_deadline().
    It is at least SDK_MIN_TIMEOUT_S because the server refuses shorter deadlines.
    """
    if not SETTINGS.api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    sdk_timeout_s = max(SETTINGS.llm_timeout_s, SDK_MIN_TIMEOUT_S)
    options = types.HttpOptions(
        timeout=int(sdk_timeout_s * 1000),   # the SDK wants milliseconds
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    return genai.Client(api_key=SETTINGS.api_key, http_options=options)


def build_config() -> types.GenerateContentConfig:
    """Generation settings: system prompt, temperature 0, JSON output that follows RESPONSE_SCHEMA."""
    return types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        temperature=SETTINGS.llm_temperature,
        response_mime_type="application/json",
        response_json_schema=RESPONSE_SCHEMA,
        thinking_config=types.ThinkingConfig(thinking_level="minimal"),  # labelling needs no reasoning
    )


def _valid_patient_id(value, text: str) -> str | None:
    """Return the normalised ID if it is valid AND its 4 digits appear in the user text.

    The digit check stops the model from inventing ("hallucinating") an ID.
    """
    if not isinstance(value, str):
        return None
    pid = normalise_pid(value)
    if pid is None:
        return None
    digits = pid[3:]                       # "VX-1024" -> "1024"
    if not re.search(rf"(?<!\d){digits}(?!\d)", text):
        return None
    return pid


def _valid_dob(value, text: str) -> str | None:
    """Return the date if it is a real YYYY-MM-DD date whose year appears in the user text."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:                     # e.g. 2023-02-30
        return None
    if str(parsed.year) not in text:       # same anti-hallucination idea as the ID check
        return None
    return parsed.isoformat()


def validate_output(data, text: str) -> NLUResult:
    """Turn the model's JSON into an NLUResult, or raise LLMOutputError if the intent is bad.

    Invalid slots are dropped, not fatal: the intent may still be right.
    """
    if not isinstance(data, dict):
        raise LLMOutputError("output is not a JSON object")
    intent = data.get("intent")
    if intent not in INTENTS:
        raise LLMOutputError(f"unknown intent: {intent!r}")

    slots = {}
    pid = _valid_patient_id(data.get("patient_id"), text)
    if pid:
        slots["patient_id"] = pid
    dob = _valid_dob(data.get("dob"), text)
    if dob:
        slots["dob"] = dob
    vaccine = data.get("vaccine")
    if vaccine in VACCINES:
        slots["vaccine"] = vaccine
    return NLUResult(intent=intent, slots=slots, invalid_id=False, source="llm")


MAX_ERROR_CHARS = 300


def describe_error(exc: Exception) -> str:
    """One-line, key-free description of a failed LLM call, for the log.

    Example: "ClientError (HTTP 400): Manually set deadline 6s is too short. ..."
    The API key is masked in case the message ever contains it.
    """
    name = type(exc).__name__
    code = getattr(exc, "code", None)      # google.genai errors carry the HTTP code, e.g. 429
    head = f"{name} (HTTP {code})" if code is not None else name
    message = getattr(exc, "message", None) or str(exc)
    message = " ".join(str(message).split())[:MAX_ERROR_CHARS]   # one line, not too long
    if SETTINGS.api_key:
        message = message.replace(SETTINGS.api_key, "***")
    return f"{head}: {message}" if message else head


def call_with_deadline(func, timeout_s: float):
    """Run func() in a worker thread and return its result, or raise TimeoutError after timeout_s.

    This is the hard limit: it holds even if the SDK's own timeout does not fire.
    We do not wait for a stuck thread to finish (shutdown(wait=False)); it ends
    on its own when the SDK/httpx timeout finally fires, and its result is ignored.
    """
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(func)
    try:
        return future.result(timeout=timeout_s)   # raises TimeoutError when too slow
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def parse_llm(text: str, client=None) -> NLUResult:
    """Ask Gemini for the intent and slots of one message.

    client is optional so tests can pass a fake one (no network).
    Raises on any problem (API error, 429, timeout, bad JSON, bad intent);
    nlu.parse() catches that and uses the rule parser instead.
    """
    client = client or get_client()
    config = build_config()

    def call_gemini():
        """The one network call, wrapped so call_with_deadline() can time it out."""
        return client.models.generate_content(model=SETTINGS.llm_model, contents=text, config=config)

    response = call_with_deadline(call_gemini, SETTINGS.llm_timeout_s)
    try:
        data = json.loads(response.text or "")
    except json.JSONDecodeError as exc:
        raise LLMOutputError("output is not valid JSON") from exc
    return validate_output(data, text)
