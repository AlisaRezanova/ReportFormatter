import json
import logging

import httpx

from app.config import settings


logger = logging.getLogger(__name__)


class DocumentModelUnavailable(RuntimeError):
    pass


def request_document_json(system_prompt: str, data: dict | list, *, max_tokens: int, timeout: float, required: bool = False) -> dict:
    if not settings.llm_base_url or not settings.llm_model:
        if required:
            raise DocumentModelUnavailable("Настройте LLM_BASE_URL и LLM_MODEL для разбора методичек")
        return {}

    key = settings.llm_api_key.get_secret_value()
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        response = httpx.post(
            f"{settings.llm_base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json={
                "model": settings.llm_model,
                "temperature": 0,
                "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": "/no_think\n" + json.dumps(data, ensure_ascii=False)},
                ],
            },
            timeout=httpx.Timeout(timeout, connect=3),
        )
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        logger.info("Optional DOCX model request unavailable")
        if required:
            raise DocumentModelUnavailable("Модель недоступна или вернула некорректный ответ. Повторите разбор") from None
        return {}
    if required and not isinstance(result, dict):
        raise DocumentModelUnavailable("Модель вернула некорректный ответ. Повторите разбор")
    return result if isinstance(result, dict) else {}
