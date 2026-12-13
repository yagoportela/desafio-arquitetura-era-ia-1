from __future__ import annotations

import json
from typing import Iterator

import httpx

from ..ports import Gateway


class GatewayClient(Gateway):
    """Único ponto de app/ que fala HTTP com o AI Gateway."""

    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _payload(self, capability: str, task: str, content: str, stream: bool) -> dict:
        return {
            "model": capability,
            "max_tokens": 2000,
            "stream": stream,
            "messages": [
                {"role": "user", "content": f"TASK: {task}\n{content}"},
            ],
        }

    def complete(
        self, capability: str, task: str, content: str, timeout: float = 14.0
    ) -> str:
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(
                    f"{self.base_url}/v1/chat/completions",
                    headers=self._headers(),
                    json=self._payload(capability, task, content, stream=False),
                )
        except httpx.HTTPError as exc:
            raise RuntimeError(f"falha ao chamar o gateway: {exc}") from exc
        if response.status_code != 200:
            raise RuntimeError(
                f"gateway respondeu {response.status_code}: {response.text[:300]}"
            )
        try:
            return response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("resposta inesperada do gateway") from exc

    def stream(self, capability: str, task: str, content: str) -> Iterator[str]:
        timeout = httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)
        finished = False
        try:
            with httpx.Client(timeout=timeout) as client:
                with client.stream(
                    "POST",
                    f"{self.base_url}/v1/chat/completions",
                    headers=self._headers(),
                    json=self._payload(capability, task, content, stream=True),
                ) as response:
                    if response.status_code != 200:
                        response.read()
                        raise RuntimeError(
                            f"gateway respondeu {response.status_code}: "
                            f"{response.text[:300]}"
                        )
                    for line in response.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        data = line[6:]
                        if data == "[DONE]":
                            finished = True
                            return
                        try:
                            event = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if "error" in event:
                            message = event["error"].get("message", "erro no stream")
                            raise RuntimeError(message)
                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        chunk = delta.get("content")
                        if chunk:
                            yield chunk
        except httpx.HTTPError as exc:
            raise RuntimeError(f"falha no stream do gateway: {exc}") from exc
        if not finished:
            raise RuntimeError("stream terminou sem [DONE]")
