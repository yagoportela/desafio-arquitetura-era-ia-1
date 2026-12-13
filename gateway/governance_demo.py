#!/usr/bin/env python3
"""Demonstra governança do gateway: budget e RPM recusam antes do provider.

Uso (com o compose no ar):

    python gateway/governance_demo.py

O script lê LITELLM_MASTER_KEY do ambiente ou do .env da raiz. Ele cria duas
chaves virtuais temporárias e verifica, com /admin/calls, que as requisições
recusadas não chegaram ao provider.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://localhost:4000").rstrip("/")
PROVIDER_ADMIN_URL = os.environ.get(
    "PROVIDER_ADMIN_URL", "http://localhost:8090"
).rstrip("/")
ROOT = Path(__file__).resolve().parents[1]


def read_master_key() -> str:
    if os.environ.get("LITELLM_MASTER_KEY"):
        return os.environ["LITELLM_MASTER_KEY"]
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("LITELLM_MASTER_KEY="):
                return line.split("=", 1)[1].strip()
    raise RuntimeError("LITELLM_MASTER_KEY não encontrada no ambiente nem no .env")


MASTER_KEY = read_master_key()


def request(
    method: str,
    url: str,
    body: dict | None = None,
    token: str | None = None,
    timeout: float = 20.0,
) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else {}
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            parsed = json.loads(payload) if payload else {}
        except json.JSONDecodeError:
            parsed = {"raw": payload.decode("utf-8", errors="replace")}
        return exc.code, parsed
    except urllib.error.URLError as exc:
        return 0, {"error": str(exc)}


def generate_key(alias: str, **params) -> str:
    status, payload = request(
        "POST",
        f"{GATEWAY_URL}/key/generate",
        {"key_alias": alias, "models": ["helpdesk-classify"], **params},
        token=MASTER_KEY,
    )
    if status != 200 or "key" not in payload:
        raise RuntimeError(f"falha ao gerar chave {alias}: {status} {payload}")
    return payload["key"]


def chat(key: str) -> tuple[int, dict]:
    return request(
        "POST",
        f"{GATEWAY_URL}/v1/chat/completions",
        {
            "model": "helpdesk-classify",
            "max_tokens": 50,
            "messages": [
                {
                    "role": "user",
                    "content": "TASK: classify\nMeu pedido não chegou e é urgente",
                }
            ],
        },
        token=key,
    )


def provider_calls() -> int:
    status, payload = request("GET", f"{PROVIDER_ADMIN_URL}/admin/calls?last=5000")
    if status != 200:
        raise RuntimeError(f"falha ao ler /admin/calls: {status} {payload}")
    return len(payload)


def reset_provider() -> None:
    status, _ = request("POST", f"{PROVIDER_ADMIN_URL}/admin/reset")
    if status != 200:
        raise RuntimeError(f"falha ao resetar provider: {status}")


def error_code(payload: dict) -> str:
    error = payload.get("error") or {}
    return str(error.get("type") or error.get("code") or "")


def main() -> None:
    suffix = int(time.time())
    failures: list[str] = []

    print("== governança: orçamento ==")
    budget_key = generate_key(
        f"governance-budget-{suffix}",
        max_budget=0.00001,
        budget_duration="30d",
        rpm_limit=1000,
    )
    reset_provider()
    first_status, first_body = chat(budget_key)
    print(f"  primeira chamada: {first_status} {error_code(first_body)}")
    reset_provider()
    second_status, second_body = chat(budget_key)
    print(f"  chamada seguinte: {second_status} {error_code(second_body)}")
    after = provider_calls()
    print(f"  chamadas no provider depois da recusa: {after}")
    if second_status not in (422, 429) or error_code(second_body) != "budget_exceeded":
        failures.append("orçamento não recusou com budget_exceeded")
    if after != 0:
        failures.append("chamada recusada por orçamento chegou ao provider")

    print("== governança: limite de requisições ==")
    rpm_key = generate_key(
        f"governance-rpm-{suffix}",
        max_budget=50.0,
        rpm_limit=1,
    )
    reset_provider()
    first_status, first_body = chat(rpm_key)
    print(f"  primeira chamada: {first_status}")
    reset_provider()
    second_status, second_body = chat(rpm_key)
    print(f"  chamada seguinte: {second_status} {error_code(second_body)}")
    after = provider_calls()
    print(f"  chamadas no provider depois da recusa: {after}")
    if first_status != 200:
        failures.append(f"primeira chamada da chave de RPM não foi 200 ({first_status})")
    if second_status != 429:
        failures.append(f"limite de RPM não recusou com 429 ({second_status})")
    if after != 0:
        failures.append("chamada recusada por RPM chegou ao provider")

    print()
    if failures:
        print("FALHOU:")
        for failure in failures:
            print(f"  - {failure}")
        raise SystemExit(1)
    print("OK: orçamento e RPM recusaram antes do provider.")


if __name__ == "__main__":
    main()
