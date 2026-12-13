import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from .ports import Gateway, Ticket, TicketRepository
from .schemas import PeriodInput, Topic, TopicsReport

TICKETS_PER_CALL = 150
ProgressCallback = Callable[[int, int], None]


def _batch_content(batch: list[Ticket]) -> str:
    return "\n".join(f"[{ticket.id}] {ticket.text}" for ticket in batch)


def build(
    period: PeriodInput,
    gateway: Gateway,
    repository: TicketRepository,
    progress: ProgressCallback | None = None,
    max_workers: int = 1,
    selected: list[Ticket] | None = None,
) -> TopicsReport:
    if period.start > period.end:
        raise ValueError("A data inicial é posterior à data final")

    if selected is None:
        selected = repository.in_period(period.start, period.end)

    batches = [
        selected[first:first + TICKETS_PER_CALL]
        for first in range(0, len(selected), TICKETS_PER_CALL)
    ]
    totals: dict[str, dict] = {}
    processed = 0
    answers: dict[int, dict] = {}

    def fetch(index_and_batch: tuple[int, list[Ticket]]) -> tuple[int, dict, int]:
        index, batch = index_and_batch
        answer = json.loads(
            gateway.complete(
                "helpdesk-topics", "topics", _batch_content(batch), timeout=50.0
            )
        )
        return index, answer, len(batch)

    if max_workers > 1 and len(batches) > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(fetch, (index, batch))
                for index, batch in enumerate(batches)
            ]
            try:
                for future in as_completed(futures):
                    index, answer, size = future.result()
                    answers[index] = answer
                    processed += size
                    if progress is not None:
                        progress(processed, len(selected))
            except Exception:
                for future in futures:
                    future.cancel()
                raise
    else:
        for index, batch in enumerate(batches):
            _, answer, size = fetch((index, batch))
            answers[index] = answer
            processed += size
            if progress is not None:
                progress(processed, len(selected))

    for index in range(len(batches)):
        for item in answers[index]["topics"]:
            current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
            current["count"] += item["count"]
            current["examples"] = (current["examples"] + item["examples"])[:3]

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
