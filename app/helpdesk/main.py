import os
from pathlib import Path

from fastapi import FastAPI, HTTPException

from . import classification, extraction, report, suggestion
from .adapters.gateway import GatewayClient
from .ports import Gateway, TicketRepository
from .schemas import (Classification, OrderData, PeriodInput, ReplySuggestion, TicketInput,
                      TopicsReport)
from .tickets import JsonlTicketRepository

app = FastAPI(title="Helpdesk")


def _gateway_key() -> str:
    key_file = os.environ.get("GATEWAY_API_KEY_FILE")
    if key_file and Path(key_file).exists():
        return Path(key_file).read_text(encoding="utf-8").strip()
    return os.environ.get("GATEWAY_API_KEY", "")


gateway: Gateway = GatewayClient(
    base_url=os.environ.get("GATEWAY_BASE_URL", "http://gateway:4000"),
    api_key=_gateway_key(),
)
repository: TicketRepository = JsonlTicketRepository(
    os.environ.get("TICKETS_FILE", "/data/tickets.jsonl")
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    try:
        return classification.classify(ticket, gateway)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/tickets/reply-suggestion")
def suggest_reply(ticket: TicketInput) -> ReplySuggestion:
    try:
        return suggestion.suggest(ticket, gateway)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    try:
        return extraction.extract(ticket, gateway)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/reports/topics")
def topics_report(period: PeriodInput) -> TopicsReport:
    if period.start > period.end:
        raise HTTPException(
            status_code=422, detail="A data inicial é posterior à data final"
        )
    try:
        return report.topics(period, gateway, repository)
    except (RuntimeError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
