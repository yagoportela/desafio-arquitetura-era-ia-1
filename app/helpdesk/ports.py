from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterator, Protocol


@dataclass(frozen=True)
class Ticket:
    id: str
    created_at: date
    text: str


class Gateway(Protocol):
    """Capacidade lógica que a aplicação consome, sem conhecer o provider."""

    def complete(
        self, capability: str, task: str, content: str, timeout: float = 14.0
    ) -> str: ...

    def stream(self, capability: str, task: str, content: str) -> Iterator[str]: ...


class TicketRepository(Protocol):
    def in_period(self, start: date, end: date) -> list[Ticket]: ...
