import json
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, StreamingResponse

from . import classification, extraction, report, suggestion
from .adapters.gateway import GatewayClient
from .ports import Gateway, Ticket, TicketRepository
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


@dataclass
class ReportJob:
    id: str
    period: PeriodInput
    state: str = "pending"
    processed: int = 0
    total: int = 0
    report: TopicsReport | None = None
    reason: str | None = None


_jobs: dict[str, ReportJob] = {}
_jobs_lock = threading.Lock()


def _get_job(job_id: str) -> ReportJob:
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    return job


def _run_report(job: ReportJob, selected: list[Ticket]) -> None:
    with _jobs_lock:
        job.state = "running"

    def progress(processed: int, total: int) -> None:
        with _jobs_lock:
            job.processed = processed
            job.total = total

    try:
        result = report.build(
            job.period,
            gateway,
            repository,
            progress=progress,
            max_workers=4,
            selected=selected,
        )
    except Exception as exc:  # a tarefa nunca pode ficar presa em running
        with _jobs_lock:
            job.state = "failed"
            job.reason = f"Falha ao gerar o relatório: {str(exc)[:500]}"
        return

    with _jobs_lock:
        job.report = result
        job.state = "done"
        job.processed = job.total


def _sse(data: dict, event: str | None = None) -> str:
    prefix = f"event: {event}\n" if event else ""
    return f"{prefix}data: {json.dumps(data, ensure_ascii=False)}\n\n"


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
def suggest_reply(ticket: TicketInput):
    try:
        stream = suggestion.text_stream(ticket, gateway)
        first = next(stream)
    except StopIteration as exc:
        raise HTTPException(status_code=502, detail="Sugestão vazia") from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    def events():
        yield _sse({"chunk": first})
        try:
            for chunk in stream:
                yield _sse({"chunk": chunk})
        except Exception:
            yield _sse(
                {"ticket_id": ticket.ticket_id, "message": "A geração foi interrompida"},
                event="error",
            )
            return
        yield _sse({"ticket_id": ticket.ticket_id}, event="end")

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    try:
        return extraction.extract(ticket, gateway)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/reports/topics", status_code=202)
def topics_report(period: PeriodInput):
    if period.start > period.end:
        raise HTTPException(
            status_code=422, detail="A data inicial é posterior à data final"
        )

    selected = repository.in_period(period.start, period.end)
    job_id = uuid.uuid4().hex[:12]
    job = ReportJob(id=job_id, period=period, total=len(selected))
    with _jobs_lock:
        _jobs[job_id] = job

    threading.Thread(target=_run_report, args=(job, selected), daemon=True).start()
    return Response(
        status_code=202,
        headers={
            "Location": f"/reports/topics/status/{job_id}",
            "Retry-After": "2",
        },
    )


@app.get("/reports/topics/status/{job_id}")
def report_status(job_id: str):
    job = _get_job(job_id)
    with _jobs_lock:
        state = job.state
        processed = job.processed
        total = job.total
        reason = job.reason

    if state == "done":
        return Response(
            status_code=303,
            headers={"Location": f"/reports/topics/{job_id}"},
        )
    if state == "failed":
        return {"state": "failed", "reason": reason}
    return {"state": state, "progress": f"{processed}/{total}"}


@app.get("/reports/topics/{job_id}", response_model=TopicsReport)
def report_result(job_id: str) -> TopicsReport:
    job = _get_job(job_id)
    with _jobs_lock:
        state = job.state
        result = job.report
    if state != "done" or result is None:
        raise HTTPException(status_code=409, detail="Relatório ainda não está disponível")
    return result
