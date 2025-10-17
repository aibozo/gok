import asyncio
import logging
import random
from functools import lru_cache
from typing import AsyncIterator, Iterable, Optional, Tuple

import httpx

from ..config_loader import CONFIG


logger = logging.getLogger(__name__)


class LLMClient:
    """Lightweight LLM client wrapper for intrinsic memory updates.

    Provides a simple interface for generating completions, used by AgentMemory
    to update intrinsic memory based on agent outputs.
    """

    async def complete(self, prompt: str) -> str:
        """Generate a completion for the given prompt.

        Args:
            prompt: The prompt to send to the LLM

        Returns:
            The LLM's response text
        """
        return await llm_complete(prompt)


def get_llm_client() -> LLMClient:
    """Get a shared LLM client instance."""
    return LLMClient()


async def llm_complete(prompt: str, model: Optional[str] = None) -> str:
    provider = CONFIG.llm.provider.lower()

    openai_key_override = CONFIG.llm.openai_api_key
    if provider == "openai" and openai_key_override:
        try:
            if _use_responses_api():
                try:
                    return await _openai_chat(prompt, model=model)
                except Exception as chat_exc:  # pragma: no cover - chat fallback
                    logger.info("Chat completions unavailable (%s); switching to responses API", chat_exc)
                    return await _openai_responses(prompt, model=model)
            return await _openai_chat(prompt, model=model)
        except Exception as exc:  # pragma: no cover - safety fallback
            logger.warning("OpenAI chat failed (%s); falling back to stub", exc)
    elif provider == "gemini" and CONFIG.llm.gemini_api_key:
        try:
            return await _gemini_generate(prompt, model=model)
        except Exception as exc:  # pragma: no cover - safety fallback
            logger.warning("Gemini chat failed (%s); falling back to stub", exc)
    return _stub_reply(prompt)


async def llm_stream(prompt: str, model: Optional[str] = None) -> AsyncIterator[str]:
    """Yield incremental chunks of the assistant response.

    Falls back to chunking the non-streaming completion when a provider-specific
    streaming API is unavailable (e.g. the stub responder).
    """

    provider = CONFIG.llm.provider.lower()
    logger.info(
        "llm_stream: provider=%s, has_gemini_key=%s",
        provider,
        bool(CONFIG.llm.gemini_api_key),
    )

    openai_key_override = CONFIG.llm.openai_api_key
    if provider == "openai" and openai_key_override:
        try:
            if _use_responses_api():
                try:
                    async for chunk in _openai_chat_stream(prompt, model=model):
                        yield chunk
                    return
                except Exception as chat_exc:  # pragma: no cover - chat fallback
                    logger.info("Chat streaming unavailable (%s); switching to responses API", chat_exc)
                    reply = await _openai_responses(prompt, model=model)
                    for chunk in _chunk_text(reply):
                        await asyncio.sleep(0)
                        yield chunk
                    return
            async for chunk in _openai_chat_stream(prompt, model=model):
                yield chunk
            return
        except Exception as exc:  # pragma: no cover - safety fallback
            logger.warning("OpenAI streaming failed (%s); falling back to stub", exc)
    elif provider == "gemini" and CONFIG.llm.gemini_api_key:
        try:
            async for chunk in _gemini_generate_stream(prompt, model=model):
                yield chunk
            return
        except Exception as exc:  # pragma: no cover - safety fallback
            logger.warning("Gemini streaming failed (%s); falling back to stub", exc)

    # default stub: stream the canned reply in short chunks
    reply = _stub_reply(prompt)
    for chunk in _chunk_text(reply):
        # yield control back to the event loop to keep responses snappy
        await asyncio.sleep(0)
        yield chunk


def _stub_reply(prompt: str) -> str:
    # very small heuristic for demo
    last_line = prompt.strip().splitlines()[-1]
    if len(last_line) > 400:
        last_line = last_line[-400:]
    return f"(stub) You said: {last_line[:180]}"



async def _openai_responses(prompt: str, model: Optional[str] = None) -> str:
    selected_model = model or CONFIG.llm.openai_model
    base = CONFIG.llm.openai_base_url
    key_override = CONFIG.llm.openai_api_key
    headers = {"Authorization": f"Bearer {key_override}"}
    payload = {
        "model": selected_model,
        "input": [
            {"role": "system", "content": [{"type": "text", "text": "You are a helpful, concise assistant."}]},
            {"role": "user", "content": [{"type": "text", "text": prompt}]},
        ],
        "temperature": 0.2,
    }

    max_attempts, base_delay, jitter = _retry_parameters()
    last_exc: Optional[Exception] = None

    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(max_attempts):
            try:
                response = await client.post(f"{base}/responses", headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                text = _extract_responses_text(data)
                if text:
                    return text
                logger.warning("Responses payload missing text; keys=%s", list(data.keys()))
                raise RuntimeError("Responses API returned no text")
            except httpx.HTTPStatusError as exc:  # pragma: no cover - guarded
                last_exc = exc
                if not _should_retry(exc.response.status_code, attempt, max_attempts):
                    raise
            except httpx.HTTPError as exc:  # pragma: no cover - guarded
                last_exc = exc
                if not _should_retry(None, attempt, max_attempts):
                    raise

            await _sleep_with_backoff(attempt, base_delay, jitter)

    if last_exc:
        raise last_exc
    raise RuntimeError("OpenAI responses failed without exception")


async def _openai_chat(prompt: str, model: Optional[str] = None) -> str:
    selected_model = model or CONFIG.llm.openai_model or "gpt-5-codex"
    base = CONFIG.llm.openai_base_url
    key_override = CONFIG.llm.openai_api_key
    headers = {"Authorization": f"Bearer {key_override}"}
    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": "You are a helpful, concise assistant."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }

    max_attempts, base_delay, jitter = _retry_parameters()
    last_exc: Optional[Exception] = None

    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(max_attempts):
            try:
                response = await client.post(
                    f"{base}/chat/completions", headers=headers, json=payload
                )
                response.raise_for_status()
                data = response.json()
                return data["choices"][0]["message"]["content"].strip()
            except httpx.HTTPStatusError as exc:  # pragma: no cover - exercised via tests
                last_exc = exc
                if not _should_retry(exc.response.status_code, attempt, max_attempts):
                    raise
            except httpx.HTTPError as exc:  # pragma: no cover - exercised via tests
                last_exc = exc
                if not _should_retry(None, attempt, max_attempts):
                    raise

            await _sleep_with_backoff(attempt, base_delay, jitter)

    if last_exc:
        raise last_exc
    raise RuntimeError("OpenAI chat failed without exception")


async def _openai_chat_stream(prompt: str, model: Optional[str] = None) -> AsyncIterator[str]:
    """Stream chat completions from the OpenAI-compatible API.

    The implementation intentionally degrades gracefully: if streaming is not
    supported by the upstream provider, we fall back to a single completion.
    """

    selected_model = model or CONFIG.llm.openai_model or "gpt-5-codex"
    base = CONFIG.llm.openai_base_url
    key_override = CONFIG.llm.openai_api_key
    headers = {"Authorization": f"Bearer {key_override}"}
    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": "You are a helpful, concise assistant."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "stream": True,
    }

    max_attempts, base_delay, jitter = _retry_parameters()

    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(max_attempts):
            try:
                async with client.stream(
                    "POST", f"{base}/chat/completions", headers=headers, json=payload
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        if line.startswith("data: "):
                            data = line[len("data: ") :].strip()
                            if data == "[DONE]":
                                return
                            token = _extract_delta(data)
                            if token:
                                yield token
                    return
            except httpx.HTTPStatusError as exc:  # pragma: no cover - exercised via tests
                if not _should_retry(exc.response.status_code, attempt, max_attempts):
                    raise
            except (httpx.HTTPError, ValueError) as exc:  # pragma: no cover - tests cover
                if not _should_retry(None, attempt, max_attempts):
                    raise

            await _sleep_with_backoff(attempt, base_delay, jitter)

    # fallback path mirrors llm_complete + chunking so the caller still streams
    fallback = await _openai_chat(prompt)
    for chunk in _chunk_text(fallback):
        await asyncio.sleep(0)
        yield chunk


async def _gemini_generate(prompt: str, model: Optional[str] = None) -> str:
    client, types = _gemini_client()
    selected_model = model or CONFIG.llm.gemini_model

    # Get thinking budget from env, default to -1 (dynamic thinking)
    thinking_budget = CONFIG.llm.thinking_budget
    logger.info(f"Gemini _gemini_generate: thinking_budget={thinking_budget}, model={selected_model}, prompt_preview={prompt[:100]}")

    def _call_generate():
        # Match Google AI Studio structure exactly
        contents = [
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(text=prompt),
                ],
            ),
        ]
        generate_content_config = types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_budget=thinking_budget,
            ),
        )
        return client.models.generate_content(
            model=selected_model,
            contents=contents,
            config=generate_content_config,
        )

    response = await asyncio.to_thread(_call_generate)
    text = _extract_gemini_text(response)
    if not text:
        raise RuntimeError("Gemini response contained no text")
    return text


async def _gemini_generate_stream(prompt: str, enable_tools: bool = True, model: Optional[str] = None) -> AsyncIterator[str]:
    """Stream response chunks from Gemini using generate_content_stream.

    Supports function calling when enable_tools=True.
    """
    client, types = _gemini_client()
    selected_model = model or CONFIG.llm.gemini_model
    thinking_budget = CONFIG.llm.thinking_budget

    # Import tools
    from .tools.tool_definitions import get_available_tools
    from .tools.tool_executor import execute_tool_call
    import json

    logger.info(f"Gemini stream: model={selected_model}, thinking={thinking_budget}, tools={enable_tools}")

    # Build conversation history
    contents = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt)],
        ),
    ]

    # Function calling loop (max 5 iterations to prevent infinite loops)
    for iteration in range(5):
        def _get_stream():
            """Create streaming request."""
            config_kwargs = {
                "thinking_config": types.ThinkingConfig(thinking_budget=thinking_budget),
            }
            if enable_tools and iteration == 0:  # Only provide tools on first call
                config_kwargs["tools"] = get_available_tools()

            config = types.GenerateContentConfig(**config_kwargs)
            return client.models.generate_content_stream(
                model=selected_model,
                contents=contents,
                config=config,
            )

        stream = await asyncio.to_thread(_get_stream)

        # Collect response parts
        response_parts = []
        function_calls = []

        for chunk in stream:
            # Extract text
            text = getattr(chunk, "text", None)
            if text:
                response_parts.append(types.Part.from_text(text=text))
                yield text
                await asyncio.sleep(0)

            # Check for function calls
            if hasattr(chunk, "candidates") and chunk.candidates:
                for candidate in chunk.candidates:
                    if hasattr(candidate, "content") and candidate.content:
                        if hasattr(candidate.content, "parts"):
                            for part in candidate.content.parts:
                                if hasattr(part, "function_call") and part.function_call:
                                    fc = part.function_call
                                    function_calls.append((fc.name, dict(fc.args)))
                                    response_parts.append(part)

        # If no function calls, we're done
        if not function_calls:
            break

        # Execute function calls and add to conversation
        for func_name, func_args in function_calls:
            logger.info(f"Executing function: {func_name}")
            result = execute_tool_call(func_name, func_args)

            # Yield function execution result to user
            result_msg = f"\n[Extracted relationship: {result.get('message', 'unknown')}]\n"
            yield result_msg

            # Add model response with function call to history
            contents.append(types.Content(role="model", parts=response_parts))

            # Add function response to history
            contents.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_function_response(
                            name=func_name,
                            response=result,
                        )
                    ],
                )
            )

        # Clear for next iteration
        response_parts = []


@lru_cache(maxsize=1)
def _load_gemini_client():  # pragma: no cover - runtime only
    api_key = CONFIG.llm.gemini_api_key
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore
    except ImportError as exc:
        raise RuntimeError("google-genai package is required for Gemini support") from exc

    client = genai.Client(api_key=api_key)
    return client, types


def _gemini_client() -> Tuple[object, object]:
    return _load_gemini_client()


def _extract_gemini_text(response: object) -> str:
    """Extract text from Gemini response using the primary .text property.

    The response object exposes text through multiple properties (text, output_text,
    candidates), but they often contain the same content. Using only .text avoids
    duplication.
    """
    if response is None:
        return ""

    # Primary way to get text from Gemini response
    text = getattr(response, "text", None)
    if isinstance(text, str):
        return text.strip()

    return ""


def _extract_delta(raw_data: str) -> Optional[str]:
    """Parse the incremental token from an OpenAI streaming payload."""

    import json

    try:
        parsed_json = json.loads(raw_data)
    except json.JSONDecodeError:
        return None

    if not isinstance(parsed_json, dict):
        return None

    choices = parsed_json.get("choices") or []
    if not choices:
        return None
    delta = choices[0].get("delta") or {}
    content = delta.get("content")
    return content


def _chunk_text(text: str, size: int = 40) -> Iterable[str]:
    """Split text into manageable chunks for pseudo-streaming."""

    for start in range(0, len(text), size):
        yield text[start : start + size]


def _use_responses_api() -> bool:
    if CONFIG.llm.use_responses_api:
        return True
    model_name = (CONFIG.llm.openai_model or "").lower()
    return model_name.startswith("gpt-5")


def _extract_responses_text(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    text_parts: list[str] = []

    def collect(value):
        if value is None:
            return
        if isinstance(value, str):
            if value:
                text_parts.append(value)
            return
        if isinstance(value, list):
            for item in value:
                collect(item)
            return
        if isinstance(value, dict):
            value_type = value.get("type")
            if value_type in {"text", "output_text"}:
                collect(value.get("text"))
                collect(value.get("output_text"))
            if "text" in value:
                collect(value.get("text"))
            if "output_text" in value:
                collect(value.get("output_text"))
            if "content" in value:
                collect(value.get("content"))
            return

    collect(data.get("output"))
    if not text_parts:
        collect(data.get("response"))
    if not text_parts:
        collect(data.get("choices"))
    if not text_parts:
        collect(data.get("output_text"))

    combined = "".join(text_parts).strip()
    return combined

def _retry_parameters() -> tuple[int, float, float]:
    attempts = max(1, int(CONFIG.llm.openai_max_retries or 1))
    base_delay = max(0.0, float(CONFIG.llm.openai_retry_delay or 0.0))
    jitter = max(0.0, float(CONFIG.llm.openai_retry_jitter or 0.0))
    return attempts, base_delay, jitter


def _should_retry(status: Optional[int], attempt: int, max_attempts: int) -> bool:
    if attempt >= max_attempts - 1:
        return False
    if status is None:
        return True
    return status in {429, 500, 502, 503, 504}


async def _sleep_with_backoff(attempt: int, base_delay: float, jitter: float) -> None:
    delay = base_delay * (2**attempt)
    if delay <= 0:
        await asyncio.sleep(0)
        return
    variance = delay * jitter
    if variance > 0:
        delay = max(0.0, delay + random.uniform(-variance, variance))
    await asyncio.sleep(delay)
