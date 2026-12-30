import logging
import os
import time

import httpx
from google import genai
from google.genai import errors, types

from app.llm.base import BaseLLMProvider, LLMError

log = logging.getLogger("vendoriq.llm")
RETRY_CODES = {429, 500, 502, 503, 504}
ATTEMPTS = 3


class GeminiProvider(BaseLLMProvider):
    def __init__(self):
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise LLMError("GEMINI_API_KEY is not set")
        self.model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(timeout=60_000))  # ms

    def generate_structured(self, prompt, schema, file=None):
        contents = [prompt]
        if file:
            data, mime = file
            contents.insert(0, types.Part.from_bytes(data=data, mime_type=mime))
        config = types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=schema)

        for attempt in range(ATTEMPTS):
            try:
                response = self.client.models.generate_content(
                    model=self.model, contents=contents, config=config)
                usage = response.usage_metadata
                log.info("model=%s tokens=%s", self.model,
                         usage.total_token_count if usage else "?")
                return schema.model_validate_json(response.text or "")
            except errors.APIError as e:
                problem = f"API error {e.code}: {e.message}"
                retry = e.code in RETRY_CODES
            except httpx.TransportError as e:
                problem, retry = f"network error: {e}", True
            except ValueError as e:
                problem, retry = f"invalid model output: {e}", True

            log.warning("attempt %d failed: %s", attempt + 1, problem)
            if not retry or attempt == ATTEMPTS - 1:
                raise LLMError(problem)
            time.sleep(5 * 3 ** attempt)  # 5s, then 15s