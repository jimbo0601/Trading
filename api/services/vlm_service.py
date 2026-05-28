"""Generic Vision Language Model service.

Server-side VLM environment variables override the user's saved runtime model
configuration. Without VLM-specific variables, local users can reuse the API key,
base URL, and model already saved in the app settings page.
"""
from __future__ import annotations

import base64
import logging
import os
from typing import Any, Optional

logger = logging.getLogger(__name__)


def get_vlm_config(runtime_config: Optional[dict[str, Any]] = None) -> dict[str, str]:
    """Load VLM config, preferring explicit VLM env vars when present."""
    runtime_config = runtime_config or {}
    api_key = os.getenv("TA_VLM_API_KEY", "").strip() or str(runtime_config.get("api_key") or "").strip()
    if not api_key:
        raise ValueError("未配置模型 API Key。请先在设置页保存 API Key，或配置环境变量 TA_VLM_API_KEY。")

    provider = os.getenv("TA_VLM_PROVIDER", "").strip() or str(runtime_config.get("llm_provider") or "openai").strip()
    base_url = os.getenv("TA_VLM_BASE_URL", "").strip() or str(runtime_config.get("backend_url") or "").strip()
    model = (
        os.getenv("TA_VLM_MODEL", "").strip()
        or str(runtime_config.get("vlm_model") or "").strip()
        or str(runtime_config.get("quick_think_llm") or runtime_config.get("deep_think_llm") or "").strip()
        or "gpt-4o-mini"
    )
    return {
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
    }


def call_vlm(
    image_bytes: bytes,
    prompt: str,
    content_type: str = "image/png",
    runtime_config: Optional[dict[str, Any]] = None,
) -> str:
    """Send an image + text prompt to the configured VLM and return raw text response."""
    config = get_vlm_config(runtime_config)
    provider = config.get("provider", "openai")
    base64_image = base64.b64encode(image_bytes).decode("utf-8")
    media_type = content_type or "image/png"

    if provider == "anthropic":
        return _call_anthropic(base64_image, media_type, prompt, config)
    return _call_openai_compatible(base64_image, media_type, prompt, config)


def _call_openai_compatible(base64_image: str, media_type: str, prompt: str, config: dict) -> str:
    if "easynet.cc" in str(config.get("base_url") or "").lower():
        return _call_openai_responses(base64_image, media_type, prompt, config)

    from openai import OpenAI

    client = OpenAI(
        api_key=config["api_key"],
        base_url=config.get("base_url") or None,
    )
    raw_base64 = os.getenv("TA_VLM_RAW_BASE64", "1").strip() in ("1", "true", "yes")
    image_url = base64_image if raw_base64 else f"data:{media_type};base64,{base64_image}"

    response = client.chat.completions.create(
        model=config.get("model", "gpt-4o-mini"),
        messages=[
            {"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_url}},
            ]},
        ],
        max_tokens=2000,
    )
    raw = response.choices[0].message.content or ""
    logger.info("[vlm] response (first 300 chars): %s", raw[:300])
    return raw


def _call_openai_responses(base64_image: str, media_type: str, prompt: str, config: dict) -> str:
    import requests

    raw_base64 = os.getenv("TA_VLM_RAW_BASE64", "1").strip() in ("1", "true", "yes")
    image_url = base64_image if raw_base64 else f"data:{media_type};base64,{base64_image}"
    base_url = str(config.get("base_url") or "").rstrip("/")
    url = f"{base_url}/responses"
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {config['api_key']}",
            "Content-Type": "application/json",
        },
        json={
            "model": config.get("model", "gpt-4o-mini"),
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": prompt},
                        {"type": "input_image", "image_url": image_url},
                    ],
                }
            ],
            "store": False,
        },
        timeout=120,
    )
    response.raise_for_status()
    data = response.json()
    raw = _extract_responses_text(data)
    logger.info("[vlm] responses API response (first 300 chars): %s", raw[:300])
    return raw


def _extract_responses_text(data: Any) -> str:
    if not isinstance(data, dict):
        return str(data)
    output_text = data.get("output_text")
    if output_text:
        return str(output_text)
    output = data.get("output")
    parts: list[str] = []
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        text = block.get("text") or block.get("content")
                        if text:
                            parts.append(str(text))
                    elif block:
                        parts.append(str(block))
    return "\n".join(parts)


def _call_anthropic(base64_image: str, media_type: str, prompt: str, config: dict) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=config["api_key"])
    response = client.messages.create(
        model=config.get("model", "claude-sonnet-4-20250514"),
        max_tokens=2000,
        messages=[
            {"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64_image}},
                {"type": "text", "text": prompt},
            ]},
        ],
    )
    raw = response.content[0].text if response.content else ""
    logger.info("[vlm] response (first 300 chars): %s", raw[:300])
    return raw
