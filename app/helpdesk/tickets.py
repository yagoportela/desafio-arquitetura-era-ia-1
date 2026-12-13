import json
import os
from datetime import date, datetime

from .ports import Ticket, TicketRepository


class JsonlTicketRepository(TicketRepository):
    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.environ.get("TICKETS_FILE", "/data/tickets.jsonl")

    def in_period(self, start: date, end: date) -> list[Ticket]:
        selected: list[Ticket] = []
        with open(self.path, encoding="utf-8") as file:
            for line in file:
                data = json.loads(line)
                day = datetime.fromisoformat(data["created_at"]).date()
                if start <= day <= end:
                    selected.append(
                        Ticket(id=data["id"], created_at=day, text=data["text"])
                    )
        return selected
