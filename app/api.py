import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.graph import build_graph


app = FastAPI(title="Auto Tag API")


class CreateAutoTagJobRequest(BaseModel):
    image_path: str


@dataclass
class AutoTagJob:
    job_id: str
    state: dict[str, Any]
    status: str = "running"
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


jobs: dict[str, AutoTagJob] = {}


def build_initial_state(image_path):
    """Build the initial LangGraph state shared by CLI and Web API flows."""
    return {
        "image_path": str(Path(image_path).expanduser()),
        "image_valid": False,
        "description": "",
        "raw_tags": [],
        "clean_tags": [],
        "category": "",
        "confidence": 0.0,
        "saved": False,
        "record_id": None,
        "error": None,
    }


async def publish_job_event(job, event):
    async with job.lock:
        job.events.append(event)
        for queue in list(job.subscribers):
            queue.put_nowait(event)


async def run_auto_tag_job(job):
    graph = build_graph()

    try:
        async for update in graph.astream(job.state, stream_mode="updates"):
            if not isinstance(update, dict):
                continue

            for node, data in update.items():
                if isinstance(data, dict):
                    job.state.update(data)

                await publish_job_event(
                    job,
                    {
                        "type": "node_completed",
                        "job_id": job.job_id,
                        "node": node,
                        "status": "completed",
                        "data": data,
                    },
                )

        job.status = "completed"
        await publish_job_event(
            job,
            {
                "type": "workflow_completed",
                "job_id": job.job_id,
                "status": "completed",
                "data": job.state,
            },
        )
    except Exception as exc:
        job.status = "failed"
        job.state["error"] = "工作流执行失败：{}".format(exc)
        await publish_job_event(
            job,
            {
                "type": "error",
                "job_id": job.job_id,
                "status": "failed",
                "message": job.state["error"],
            },
        )


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/auto-tag/jobs", status_code=202)
async def create_auto_tag_job(request: CreateAutoTagJobRequest):
    load_dotenv()

    job_id = uuid4().hex
    job = AutoTagJob(
        job_id=job_id,
        state=build_initial_state(request.image_path),
    )
    jobs[job_id] = job
    asyncio.create_task(run_auto_tag_job(job))

    return {
        "job_id": job_id,
        "status": job.status,
        "websocket_url": "/ws/auto-tag/jobs/{}".format(job_id),
    }


@app.get("/api/auto-tag/jobs/{job_id}")
async def get_auto_tag_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在：{}".format(job_id))

    return {
        "job_id": job.job_id,
        "status": job.status,
        "data": job.state,
    }


@app.websocket("/ws/auto-tag/jobs/{job_id}")
async def auto_tag_job_websocket(websocket: WebSocket, job_id: str):
    await websocket.accept()

    job = jobs.get(job_id)
    if not job:
        await websocket.send_json(
            {
                "type": "error",
                "job_id": job_id,
                "status": "failed",
                "message": "任务不存在：{}".format(job_id),
            }
        )
        return

    queue = asyncio.Queue()
    async with job.lock:
        replay_events = list(job.events)
        should_subscribe = job.status == "running"
        if should_subscribe:
            job.subscribers.add(queue)

    try:
        for event in replay_events:
            await websocket.send_json(event)

        if not should_subscribe:
            return

        while True:
            event = await queue.get()
            await websocket.send_json(event)

            if event.get("type") in {"workflow_completed", "error"}:
                return
    except WebSocketDisconnect:
        return
    finally:
        async with job.lock:
            job.subscribers.discard(queue)
