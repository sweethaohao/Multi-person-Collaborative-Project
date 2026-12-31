import os

import httpx


class ModelUnavailable(RuntimeError):
    pass


def chat(prompt: str, *, transport=None) -> str:
    provider = os.getenv("MODEL_PROVIDER", "ollama")
    headers = {}
    if provider == "ollama":
        url = "http://127.0.0.1:11434/api/chat"
        model = os.getenv("OLLAMA_MODEL", "qwen3.5:9b")
    elif provider == "deepseek":
        url = "https://api.deepseek.com/chat/completions"
        key = os.getenv("DEEPSEEK_API_KEY")
        model = os.getenv("DEEPSEEK_MODEL")
        if not key or not model:
            raise ModelUnavailable("缺少 DeepSeek 密钥或模型名")
        headers["Authorization"] = f"Bearer {key}"
    else:
        raise ModelUnavailable("未知模型提供方")

    payload = dict(model=model, stream=False,
                   messages=[{"role": "user", "content": prompt}])
    if provider == "ollama" and model.startswith("qwen3.5"):
        payload["think"] = False
    try:
        timeout = httpx.Timeout(120 if provider == "ollama" else 30, connect=5)
        with httpx.Client(timeout=timeout, transport=transport, trust_env=False) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            if provider == "deepseek":
                data = data["choices"][0]
            text = data["message"]["content"]
            if isinstance(text, str) and text.strip():
                return text.strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        pass
    raise ModelUnavailable("模型不可用或响应无效")
