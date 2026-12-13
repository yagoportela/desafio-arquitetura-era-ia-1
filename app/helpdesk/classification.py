import json

from .ports import Gateway
from .schemas import Classification, TicketInput

CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


def classify(ticket: TicketInput, gateway: Gateway) -> Classification:
    text = gateway.complete("helpdesk-classify", "classify", ticket.text)
    data = json.loads(text)
    if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
        raise ValueError("Classificação fora dos valores permitidos")
    return Classification(ticket_id=ticket.ticket_id, **data)
