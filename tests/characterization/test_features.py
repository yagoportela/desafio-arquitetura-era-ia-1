import json
import time

import httpx
import pytest

from conftest import PROVIDER_ADMIN_URL, load_fixture

TICKET = {
    "ticket_id": "TK-00042",
    "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
}

EXTRACTION_TICKET = {
    "ticket_id": "TK-00042",
    "text": "Nota fiscal 530720, pedido #605065, produto smartwatch veio quebrado",
}


def string_too_short(field: str) -> dict:
    return {
        "detail": [
            {
                "type": "string_too_short",
                "loc": ["body", field],
                "msg": "String should have at least 1 character",
                "input": "",
                "ctx": {"min_length": 1},
            }
        ]
    }


def collect_sse(response: httpx.Response) -> tuple[list[str], dict | None, list[dict]]:
    chunks: list[str] = []
    end: dict | None = None
    errors: list[dict] = []
    event = None
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[7:].strip()
            continue
        if not line.startswith("data: "):
            continue
        payload = json.loads(line[6:])
        if event == "end":
            end = payload
            event = None
        elif event == "error":
            errors.append(payload)
            event = None
        elif "chunk" in payload:
            chunks.append(payload["chunk"])
    return chunks, end, errors


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_f1_classification(client):
    response = client.post("/tickets/classification", json=TICKET)
    assert response.status_code == 200
    assert response.json() == load_fixture("f1_success.json")


def test_f1_invalid_ticket_id(client):
    response = client.post(
        "/tickets/classification",
        json={"ticket_id": "", "text": "texto"},
    )
    assert response.status_code == 422
    assert response.json() == string_too_short("ticket_id")


def test_f2_reply_suggestion_streaming(client):
    with client.stream("POST", "/tickets/reply-suggestion", json=TICKET) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        chunks, end, errors = collect_sse(response)

    expected = load_fixture("f2_success.json")
    assert "".join(chunks) == expected["suggestion"]
    assert end == {"ticket_id": "TK-00042"}
    assert errors == []


def test_f2_midstream_error(client):
    httpx.post(
        f"{PROVIDER_ADMIN_URL}/admin/failures",
        json={
            "provider": "anthropic",
            "model": "claude-fake-large",
            "mode": "midstream_error",
        },
        timeout=5.0,
    ).raise_for_status()

    with client.stream("POST", "/tickets/reply-suggestion", json=TICKET) as response:
        assert response.status_code == 200
        chunks, end, errors = collect_sse(response)

    assert chunks
    assert end is None
    assert errors == [
        {
            "ticket_id": "TK-00042",
            "message": "A geração foi interrompida",
        }
    ]


def test_f2_invalid_text(client):
    response = client.post(
        "/tickets/reply-suggestion",
        json={"ticket_id": "TK-1", "text": ""},
    )
    assert response.status_code == 422
    assert response.json() == string_too_short("text")


def test_f3_topics_async(client):
    response = client.post(
        "/reports/topics",
        json={"start": "2026-08-01", "end": "2026-08-01"},
    )
    assert response.status_code == 202
    location = response.headers["location"]
    assert location.startswith("/reports/topics/status/")
    assert response.headers["retry-after"] == "2"

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        status = client.get(location)
        if status.status_code == 303:
            result = client.get(status.headers["location"])
            assert result.status_code == 200
            assert result.json() == load_fixture("f3_success.json")
            return
        assert status.status_code == 200
        body = status.json()
        assert body["state"] in {"pending", "running"}
        assert "progress" in body
        time.sleep(0.5)
    pytest.fail("relatório não ficou pronto em 30s")


def test_f3_invalid_period_order(client):
    response = client.post(
        "/reports/topics",
        json={"start": "2026-08-31", "end": "2026-08-01"},
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "A data inicial é posterior à data final"}


def test_f3_invalid_date(client):
    response = client.post(
        "/reports/topics",
        json={"start": "2026-13-01", "end": "2026-08-01"},
    )
    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "date_from_datetime_parsing",
                "loc": ["body", "start"],
                "msg": (
                    "Input should be a valid date or datetime, month value is "
                    "outside expected range of 1-12"
                ),
                "input": "2026-13-01",
                "ctx": {"error": "month value is outside expected range of 1-12"},
            }
        ]
    }


def test_f3_failure_when_providers_down(client):
    httpx.post(
        f"{PROVIDER_ADMIN_URL}/admin/failures",
        json={"provider": "openai", "mode": "error_500"},
        timeout=5.0,
    ).raise_for_status()
    httpx.post(
        f"{PROVIDER_ADMIN_URL}/admin/failures",
        json={"provider": "anthropic", "mode": "error_500"},
        timeout=5.0,
    ).raise_for_status()

    started = time.monotonic()
    response = client.post(
        "/reports/topics",
        json={"start": "2026-08-01", "end": "2026-08-01"},
    )
    assert response.status_code == 202
    location = response.headers["location"]

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status = client.get(location)
        assert status.status_code == 200
        body = status.json()
        if body["state"] == "failed":
            assert body["reason"]
            assert time.monotonic() - started < 60
            return
        time.sleep(0.5)
    pytest.fail("relatório ficou preso em running/pending")


def test_f4_extraction(client):
    response = client.post("/tickets/extraction", json=EXTRACTION_TICKET)
    assert response.status_code == 200
    assert response.json() == load_fixture("f4_success.json")


def test_f4_invalid_text(client):
    response = client.post(
        "/tickets/extraction",
        json={"ticket_id": "TK-1", "text": ""},
    )
    assert response.status_code == 422
    assert response.json() == string_too_short("text")
