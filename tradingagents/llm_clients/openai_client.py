import logging
import os
import time
from json import JSONDecodeError
from typing import Any, Optional

import requests
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_openai import ChatOpenAI

_logger = logging.getLogger(__name__)

from .base_client import BaseLLMClient
from .validators import validate_model


class UnifiedChatOpenAI(ChatOpenAI):
    """ChatOpenAI subclass that strips incompatible params for certain models."""

    def __init__(self, **kwargs):
        # 彻底移除重试参数，由构造函数统一控制
        kwargs.pop("response_parse_retries", None)
        kwargs.pop("response_parse_retry_delay", None)

        model = kwargs.get("model") or kwargs.get("model_name", "")
        base_url = kwargs.get("base_url")
        wire_api = kwargs.pop("wire_api", None)
        if wire_api:
            kwargs["use_responses_api"] = str(wire_api).lower() == "responses"
        elif base_url and "easynet.cc" in str(base_url).lower():
            kwargs["use_responses_api"] = True

        # LOG_LEVEL=DEBUG 时开启 LangChain verbose，打印完整的 LLM 请求和响应
        if os.environ.get("LOG_LEVEL", "").upper() == "DEBUG":
            kwargs["verbose"] = True

        # 1. Reasoning models (O1 etc) typically don't support temperature
        if self._is_reasoning_model(model):
            kwargs.pop("temperature", None)
            kwargs.pop("top_p", None)

        # 2. Moonshot (Kimi) models often strictly require temperature=1
        if self._is_moonshot_model(model, base_url):
            kwargs["temperature"] = 1

        super().__init__(**kwargs)

    @staticmethod
    def _extract_text_from_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for block in content:
                if isinstance(block, dict):
                    text = (
                        block.get("text")
                        or block.get("content")
                        or block.get("output_text")
                        or ""
                    )
                    if isinstance(text, list):
                        parts.append(UnifiedChatOpenAI._extract_text_from_content(text))
                    elif text:
                        parts.append(str(text))
                elif block:
                    parts.append(str(block))
            return "".join(parts)
        if content is None:
            return ""
        return str(content)

    def _normalize_content(self, response: Any) -> Any:
        if hasattr(response, "content"):
            response.content = self._extract_text_from_content(response.content)
        return response

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        try:
            result = super().invoke(input=input, config=config, **kwargs)
        except AttributeError as exc:
            if "model_dump" not in str(exc):
                raise
            result = self._invoke_with_compat_request(input, **kwargs)
        result = self._normalize_content(result)
        if _logger.isEnabledFor(logging.DEBUG):
            content = result.content if hasattr(result, "content") else str(result)
            _logger.debug(f"[LLM Response] model={self.model_name} length={len(content)}\n{content}")
        return result

    async def ainvoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        result = await super().ainvoke(input=input, config=config, **kwargs)
        return self._normalize_content(result)

    def _normalize_chunk(self, chunk: Any) -> Any:
        if isinstance(chunk, AIMessageChunk) or hasattr(chunk, "content"):
            chunk.content = self._extract_text_from_content(chunk.content)
        return chunk

    def stream(self, input: Any, config: Any = None, **kwargs: Any):
        for chunk in super().stream(input=input, config=config, **kwargs):
            yield self._normalize_chunk(chunk)

    async def astream(self, input: Any, config: Any = None, **kwargs: Any):
        async for chunk in super().astream(input=input, config=config, **kwargs):
            yield self._normalize_chunk(chunk)

    def _invoke_with_compat_request(self, input: Any, **kwargs: Any) -> AIMessage:
        """Fallback for OpenAI-compatible gateways with non-standard message JSON.

        Some gateways return ``choices[0].message`` as a plain string instead of
        the OpenAI object shape. The OpenAI/LangChain parser then raises
        ``'str' object has no attribute 'model_dump'`` even though the HTTP
        response is otherwise usable.
        """
        payload = {
            "model": self.model_name,
            "messages": self._compat_messages(input),
        }
        if kwargs.get("stop"):
            payload["stop"] = kwargs["stop"]

        url = (self.openai_api_base or "https://api.openai.com/v1").rstrip("/")
        use_responses = bool(getattr(self, "use_responses_api", False))
        if use_responses:
            payload = self._compat_responses_payload(input)
            if not url.endswith("/responses"):
                url = f"{url}/responses"
        elif not url.endswith("/chat/completions"):
            url = f"{url}/chat/completions"

        timeout = getattr(self, "request_timeout", None) or 300.0
        api_key = self.openai_api_key.get_secret_value() if self.openai_api_key else ""
        response = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        try:
            data = response.json()
        except ValueError as exc:
            content_type = response.headers.get("content-type", "unknown")
            preview = response.text.strip().replace("\n", " ")[:200] or "<empty>"
            raise ValueError(
                "OpenAI-compatible gateway returned a non-JSON response "
                f"(HTTP {response.status_code}, content-type={content_type}, preview={preview}). "
                "Check the base URL; many gateways require a /v1 suffix."
            ) from exc
        content = self._compat_extract_content(data)
        return AIMessage(content=content, response_metadata={"raw_response": data})

    @staticmethod
    def _compat_messages(input: Any) -> list[dict[str, str]]:
        if isinstance(input, str):
            return [{"role": "user", "content": input}]
        if isinstance(input, BaseMessage):
            return [UnifiedChatOpenAI._compat_message(input)]
        if isinstance(input, list):
            return [
                UnifiedChatOpenAI._compat_message(item)
                if isinstance(item, BaseMessage)
                else {"role": "user", "content": str(item)}
                for item in input
            ]
        return [{"role": "user", "content": str(input)}]

    @staticmethod
    def _compat_message(message: BaseMessage) -> dict[str, str]:
        role = {
            "human": "user",
            "ai": "assistant",
            "system": "system",
            "tool": "tool",
        }.get(message.type, message.type)
        content = message.content
        if isinstance(content, list):
            content = "\n".join(
                block.get("text", "") if isinstance(block, dict) else str(block)
                for block in content
            )
        return {"role": role, "content": str(content)}

    def _compat_responses_payload(self, input: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "input": self._compat_input_text(input),
        }
        reasoning_effort = getattr(self, "reasoning_effort", None)
        if reasoning_effort:
            payload["reasoning"] = {"effort": reasoning_effort}
        if getattr(self, "store", None) is not None:
            payload["store"] = bool(self.store)
        return payload

    @staticmethod
    def _compat_input_text(input: Any) -> str:
        if isinstance(input, str):
            return input
        if isinstance(input, BaseMessage):
            return UnifiedChatOpenAI._extract_text_from_content(input.content)
        if isinstance(input, list):
            parts = []
            for item in input:
                if isinstance(item, BaseMessage):
                    parts.append(UnifiedChatOpenAI._extract_text_from_content(item.content))
                else:
                    parts.append(str(item))
            return "\n".join(parts)
        return str(input)

    @staticmethod
    def _compat_extract_content(data: Any) -> str:
        if not isinstance(data, dict):
            return str(data)
        output_text = data.get("output_text")
        if output_text is not None:
            return str(output_text)
        output = data.get("output")
        if isinstance(output, list):
            parts = []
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
            if parts:
                return "\n".join(parts)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            return str(data.get("content") or data.get("message") or data)
        choice = choices[0]
        if not isinstance(choice, dict):
            return str(choice)
        message = choice.get("message")
        if isinstance(message, str):
            return message
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, list):
                return "\n".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                )
            if content is not None:
                return str(content)
        text = choice.get("text")
        return "" if text is None else str(text)

    @staticmethod
    def _is_reasoning_model(model: str) -> bool:
        """Check if model is a reasoning model."""
        model_lower = str(model).lower()
        return (
            model_lower.startswith("o1")
            or model_lower.startswith("o3")
            or "gpt-5" in model_lower
            or "-r1" in model_lower
            or "thinking" in model_lower
            or "reasoning" in model_lower
        )

    @staticmethod
    def _is_moonshot_model(model: str, base_url: Optional[str] = None) -> bool:
        """Check if model or base_url is from Moonshot (Kimi)."""
        m = str(model).lower()
        b = (base_url or "").lower()
        return "moonshot" in m or "kimi" in m or "moonshot" in b or "kimi" in b


class OpenAIClient(BaseLLMClient):
    """Client for OpenAI, Ollama, OpenRouter, and xAI providers."""

    def __init__(
        self,
        model: str,
        base_url: Optional[str] = None,
        provider: str = "openai",
        **kwargs,
    ):
        super().__init__(model, base_url, **kwargs)
        self.provider = provider.lower()

    def get_llm(self) -> Any:
        """Return configured ChatOpenAI instance with long timeout and no retries."""
        llm_kwargs = {"model": self.model}

        if not UnifiedChatOpenAI._is_reasoning_model(self.model):
            llm_kwargs["temperature"] = self.kwargs.get("temperature", 0)

        # ── 极致稳定性配置 ──
        # 1. 禁用一切重试：避免 Thinking 模型重复扣费或因重连导致的状态丢失
        llm_kwargs["max_retries"] = 0
        
        # 2. 超长超时：默认 300 秒，给足推理模型思考时间
        llm_kwargs["timeout"] = self.kwargs.get("timeout", 300.0)
        
        target_url = self.base_url or "https://api.openai.com/v1"
        if self.provider == "xai": target_url = "https://api.x.ai/v1"
        elif self.provider == "openrouter": target_url = "https://openrouter.ai/api/v1"
        elif self.provider == "ollama": target_url = "http://localhost:11434/v1"
        
        print(f"[LLM Client] Init {self.provider} ({self.model}) at {target_url} (Retries=0, Timeout={llm_kwargs['timeout']}s)")

        if self.provider == "xai":
            llm_kwargs["base_url"] = "https://api.x.ai/v1"
            api_key = os.environ.get("XAI_API_KEY")
            if api_key: llm_kwargs["api_key"] = api_key
        elif self.provider == "openrouter":
            llm_kwargs["base_url"] = "https://openrouter.ai/api/v1"
            api_key = os.environ.get("OPENROUTER_API_KEY")
            if api_key: llm_kwargs["api_key"] = api_key
        elif self.provider == "ollama":
            llm_kwargs["base_url"] = "http://localhost:11434/v1"
            llm_kwargs["api_key"] = "ollama"
        elif self.base_url:
            llm_kwargs["base_url"] = self.base_url

        # Pass remaining keys
        for key in ("api_key", "callbacks", "reasoning_effort", "store", "use_responses_api"):
            if key in self.kwargs:
                llm_kwargs[key] = self.kwargs[key]

        if self.base_url and "easynet.cc" in self.base_url.lower():
            llm_kwargs.setdefault("use_responses_api", True)
            llm_kwargs.setdefault("store", False)

        return UnifiedChatOpenAI(**llm_kwargs)

    def validate_model(self) -> bool:
        return validate_model(self.provider, self.model)
