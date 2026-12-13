import json
from typing import Callable

from .ports import Gateway, TicketRepository
from .schemas import PeriodInput, Topic, TopicsReport

TICKETS_PER_CALL = 150
ProgressCallback = Callable[[int, int], None]


def build(
    period: PeriodInput,
    gateway: Gateway,
    repository: TicketRepository,
    progress: ProgressCallback | None = None,
) -> TopicsReport:
    if period.start > period.end:
        raise ValueError("A data inicial é posterior à data final")

    selected = repository.in_period(period.start, period.end)
    totals: dict[str, dict] = {}
    processed = 0

    for first in range(0, len(selected), TICKETS_PER_CALL):
        batch = selected[first:first + TICKETS_PER_CALL]
        content = "\n".join(f"[{ticket.id}] {ticket.text}" for ticket in batch)
        answer = json.loads(
            gateway.complete("helpdesk-topics", "topics", content, timeout=50.0)
        )
        for item in answer["topics"]:
            current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
            current["count"] += item["count"]
            current["examples"] = (current["examples"] + item["examples"])[:3]
        processed += len(batch)
        if progress is not None:
            progress(processed, len(selected))

    items = [Topic(topic=name, **data) for name, data in totals.items()]
    items.sort(key=lambda topic: (-topic.count, topic.topic))
    return TopicsReport(
        start=period.start,
        end=period.end,
        total_tickets=len(selected),
        topics=items,
    )


def topics(
    period: PeriodInput, gateway: Gateway, repository: TicketRepository
) -> TopicsReport:
    return build(period, gateway, repository)
