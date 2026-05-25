import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from langgraph.errors import GraphInterrupt

from app.graph import build_graph

app = FastAPI(title="Auto Tag API")


class CreateAutoTagJobRequest(BaseModel):
    image_path: str


class SubmitHumanCheckRequest(BaseModel):
    """用户提交人工审核结果的请求"""
    approved: bool  # 是否批准
    feedback: Optional[str] = None  # 反馈信息（可选）


@dataclass
class AutoTagJob:
    job_id: str
    thread_id: str  # LangGraph thread ID，用于checkpoint和resume
    state: dict[str, Any]
    status: str = "running"  # running, pending_human_review, completed, failed
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    graph: Optional[Any] = None  # LangGraph 实例，用于 resume 时共享 MemorySaver checkpoint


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
        # Human-in-the-loop 审核字段初始化
        "human_approved": None,  # 待审核
        "human_feedback": None,
        "retry_count": 0,
    }


async def publish_job_event(job, event):
    async with job.lock:
        job.events.append(event)
        for queue in list(job.subscribers):
            queue.put_nowait(event)


async def run_auto_tag_job(job):
    graph = build_graph()
    job.graph = graph  # 保存给 resume 用，共享 MemorySaver checkpoint

    try:
        async for update in graph.astream(
            job.state,
            stream_mode="updates",
            config={"configurable": {"thread_id": job.thread_id}},
        ):
            if not isinstance(update, dict):
                continue

            # 检测中断信号：LangGraph 1.2.1 不抛 GraphInterrupt，
            # 而是产出 {'__interrupt__': ()} 事件
            if "__interrupt__" in update:
                job.status = "pending_human_review"
                await publish_job_event(
                    job,
                    {
                        "type": "pending_human_review",
                        "job_id": job.job_id,
                        "status": "pending_human_review",
                        "data": {
                            "description": job.state.get("description", ""),
                            "raw_tags": job.state.get("raw_tags", []),
                            "category": job.state.get("category", ""),
                            "confidence": job.state.get("confidence", 0.0),
                        },
                    },
                )
                return  # 退出，不设 completed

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
    except GraphInterrupt as e:
        # 捕获LangGraph的中断信号 - 表示流程在analyze_image后暂停，等待人工审核
        job.status = "pending_human_review"
        await publish_job_event(
            job,
            {
                "type": "pending_human_review",
                "job_id": job.job_id,
                "status": "pending_human_review",
                "data": {
                    "description": job.state.get("description", ""),
                    "raw_tags": job.state.get("raw_tags", []),
                    "category": job.state.get("category", ""),
                    "confidence": job.state.get("confidence", 0.0),
                },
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
    thread_id = uuid4().hex  # 创建LangGraph thread ID用于checkpoint
    job = AutoTagJob(
        job_id=job_id,
        thread_id=thread_id,
        state=build_initial_state(request.image_path),
    )
    jobs[job_id] = job
    asyncio.create_task(run_auto_tag_job(job))

    return {
        "job_id": job_id,
        "thread_id": thread_id,  # 返回给客户端，用于后续submit_human_check
        "status": job.status,
        "websocket_url": "/ws/auto-tag/jobs/{}".format(job_id),
    }


@app.get("/api/auto-tag/jobs/{job_id}")
async def get_auto_tag_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在：{}".format(job_id))
    # 返回当前进行到哪个节点，以及当前状态值，方便调试验证
    current_node = None
    if job.events:
        for event in reversed(job.events):
            if event.get("type") == "node_completed":
                current_node = event.get("node")
                break
    return {
        "job_id": job.job_id,
        "status": job.status,
        "current_node": current_node,
        "data": job.state,
    }


@app.post("/api/auto-tag/jobs/{job_id}/submit-human-check")
async def submit_human_check(job_id: str, request: SubmitHumanCheckRequest):
    """
    提交人工审核结果，恢复暂停的流程执行。
    
    当status为pending_human_review时，调用此端点提交审核结果。
    - approved=true：批准结果，继续处理
    - approved=false：拒绝结果，重新调用LLM分析（最多3次重试）
    """
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在：{}".format(job_id))
    
    if job.status != "pending_human_review":
        raise HTTPException(
            status_code=400,
            detail="任务状态不是待人工审核，当前状态：{}".format(job.status),
        )
    
    # 更新state中的审核结果
    update_state = {
        "human_approved": request.approved,
        "human_feedback": request.feedback,
    }
    
    # 如果拒绝，增加重试计数
    if not request.approved:
        update_state["retry_count"] = job.state.get("retry_count", 0) + 1
    
    job.state.update(update_state)

    # 将审核结果写入 LangGraph checkpoint，供 resume 时重新评估条件边
    job.graph.update_state(
        {"configurable": {"thread_id": job.thread_id}},
        update_state,
    )

    # 恢复执行：使用 update_state 更新 checkpoint，再用 astream(None) 从中断点 resume
    job.status = "running"

    async def resume_execution():
        try:
            async for update in job.graph.astream(
                None,  # 关键：传 None 表示 resume，传 state 会从入口重新运行
                stream_mode="updates",
                config={"configurable": {"thread_id": job.thread_id}},
            ):
                if not isinstance(update, dict):
                    continue

                # 检测重试后的再次中断
                if "__interrupt__" in update:
                    job.status = "pending_human_review"
                    await publish_job_event(
                        job,
                        {
                            "type": "pending_human_review",
                            "job_id": job.job_id,
                            "status": "pending_human_review",
                            "data": {
                                "description": job.state.get("description", ""),
                                "raw_tags": job.state.get("raw_tags", []),
                                "category": job.state.get("category", ""),
                                "confidence": job.state.get("confidence", 0.0),
                            },
                        },
                    )
                    return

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
        except GraphInterrupt:
            # 如果再次中断（比如重试后又被拒绝），恢复到pending状态等待下一次审核
            job.status = "pending_human_review"
            await publish_job_event(
                job,
                {
                    "type": "pending_human_review",
                    "job_id": job.job_id,
                    "status": "pending_human_review",
                    "data": {
                        "description": job.state.get("description", ""),
                        "raw_tags": job.state.get("raw_tags", []),
                        "category": job.state.get("category", ""),
                        "confidence": job.state.get("confidence", 0.0),
                    },
                },
            )
        except Exception as exc:
            job.status = "failed"
            job.state["error"] = "恢复执行失败：{}".format(exc)
            await publish_job_event(
                job,
                {
                    "type": "error",
                    "job_id": job.job_id,
                    "status": "failed",
                    "message": job.state["error"],
                },
            )
    
    # 异步恢复执行
    asyncio.create_task(resume_execution())
    
    return {
        "job_id": job_id,
        "status": "running",
        "message": "已提交审核结果，继续执行工作流",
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
        should_subscribe = job.status in ("running", "pending_human_review")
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
