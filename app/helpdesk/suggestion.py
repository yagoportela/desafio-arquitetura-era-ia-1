from typing import Iterator

from .ports import Gateway
from .schemas import ReplySuggestion, TicketInput


def suggest(ticket: TicketInput, gateway: Gateway) -> ReplySuggestion:
    # No v2 a F2 ainda é síncrona; o provider large leva ~16 s para o texto inteiro.
    text = gateway.complete("helpdesk-suggest", "suggest", ticket.text, timeout=30.0)
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)


def text_stream(ticket: TicketInput, gateway: Gateway) -> Iterator[str]:
    yield from gateway.stream("helpdesk-suggest", "suggest", ticket.text)
