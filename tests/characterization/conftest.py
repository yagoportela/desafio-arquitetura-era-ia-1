import json
import os
import time
from pathlib import Path

import httpx
import pytest

BASE_URL = os.getenv("HELPDESK_BASE_URL", "http://localhost:8000")
PROVIDER_ADMIN_URL = os.getenv("PROVIDER_ADMIN_URL", "http://localhost:8090")
FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def wait_for_health(timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{BASE_URL}/health", timeout=2.0)
            if response.status_code == 200:
                return
            last_error = f"status {response.status_code}"
        except httpx.HTTPError as exc:
            last_error = str(exc)
        time.sleep(0.5)
    raise RuntimeError(f"Helpdesk não respondeu em {timeout}s: {last_error}")


@pytest.fixture(scope="session", autouse=True)
def _wait_for_helpdesk():
    wait_for_health()


@pytest.fixture(autouse=True)
def _reset_provider():
    response = httpx.post(f"{PROVIDER_ADMIN_URL}/admin/reset", timeout=5.0)
    response.raise_for_status()
    yield


@pytest.fixture
def client():
    with httpx.Client(base_url=BASE_URL, timeout=60.0) as http:
        yield http
