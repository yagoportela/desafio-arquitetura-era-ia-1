from conftest import load_fixture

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


def test_f2_reply_suggestion(client):
    response = client.post("/tickets/reply-suggestion", json=TICKET)
    assert response.status_code == 200
    assert response.json() == load_fixture("f2_success.json")


def test_f2_invalid_text(client):
    response = client.post(
        "/tickets/reply-suggestion",
        json={"ticket_id": "TK-1", "text": ""},
    )
    assert response.status_code == 422
    assert response.json() == string_too_short("text")


def test_f3_topics(client):
    response = client.post(
        "/reports/topics",
        json={"start": "2026-08-01", "end": "2026-08-01"},
    )
    assert response.status_code == 200
    assert response.json() == load_fixture("f3_success.json")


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
