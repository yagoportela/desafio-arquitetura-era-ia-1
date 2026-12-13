#!/usr/bin/env python3
"""Provisiona a chave virtual do app no LiteLLM, sem passo manual.

O container `gateway-init` roda este script depois que o gateway está saudável.
Ele grava a chave em /keys/app.key; o serviço `app` monta esse diretório e lê a
chave. Se o arquivo já existir e a chave ainda for válida, nada é recriado.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://gateway:4000").rstrip("/")
MASTER_KEY = os.environ["LITELLM_MASTER_KEY"]
KEY_DIR = Path(os.environ.get("KEY_DIR", "/keys"))

APP_KEY_ALIAS = "helpdesk-app"
APP_KEY_FILE = KEY_DIR / "app.key"
APP_MODELS = [
    "helpdesk-classify",
    "helpdesk-classify-fallback",
    "helpdesk-classify-weak",
    "helpdesk-suggest",
    "helpdesk-suggest-fallback",
    "helpdesk-suggest-weak",
    "helpdesk-topics",
    "helpdesk-topics-fallback",
    "helpdesk-topics-weak",
    "helpdesk-extract",
    "helpdesk-extract-fallback",
]


def _request(
    method: str, path: str, body: dict | None = None, timeout: float = 10.0
) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(f"{GATEWAY_URL}{path}", data=data, method=method)
    request.add_header("Authorization", f"Bearer {MASTER_KEY}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else {}
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            body_json = json.loads(payload) if payload else {}
        except json.JSONDecodeError:
            body_json = {"raw": payload.decode("utf-8", errors="replace")}
        return exc.code, body_json
    except urllib.error.URLError as exc:
        return 0, {"error": str(exc)}


def wait_for_gateway(timeout: float = 180.0) -> None:
    deadline = time.monotonic() + timeout
    last = "sem resposta"
    paths = ["/health/liveliness", "/health/readiness", "/health"]
    while time.monotonic() < deadline:
        for path in paths:
            status, _ = _request("GET", path, timeout=3.0)
            if status == 200:
                return
            last = f"{path} -> {status}"
        time.sleep(1.0)
    raise RuntimeError(f"gateway não ficou saudável em {timeout}s ({last})")


def key_is_valid(key: str) -> bool:
    query = urllib.parse.urlencode({"key": key})
    status, _ = _request("GET", f"/key/info?{query}", timeout=5.0)
    return status == 200


def create_app_key() -> str:
    status, payload = _request(
        "POST",
        "/key/generate",
        {
            "key_alias": APP_KEY_ALIAS,
            "models": APP_MODELS,
            "max_budget": 50.0,
            "budget_duration": "30d",
            "rpm_limit": 300,
            "metadata": {"service": "helpdesk", "managed_by": "gateway-init"},
        },
    )
    if status != 200 or "key" not in payload:
        raise RuntimeError(f"falha ao gerar chave do app: status={status} body={payload}")
    return payload["key"]


def main() -> None:
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    wait_for_gateway()

    if APP_KEY_FILE.exists():
        current = APP_KEY_FILE.read_text(encoding="utf-8").strip()
        if current and key_is_valid(current):
            print(f"chave existente válida: {APP_KEY_ALIAS}")
            return
        print(f"chave existente inválida; gerando nova: {APP_KEY_ALIAS}")

    key = create_app_key()
    APP_KEY_FILE.write_text(key, encoding="utf-8")
    os.chmod(APP_KEY_FILE, 0o600)
    print(f"chave criada: {APP_KEY_ALIAS} -> {APP_KEY_FILE}")


if __name__ == "__main__":
    main()
