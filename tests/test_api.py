import asyncio

from fastapi.testclient import TestClient

from app import api


class FakeGraph:
    async def astream(self, state, stream_mode, config=None):
        assert stream_mode == "updates"
        assert state["image_path"] == "examples/demo.webp"

        yield {
            "validate_image": {
                "image_valid": True,
                "error": None,
            }
        }
        yield {
            "analyze_image": {
                "description": "测试图片",
                "raw_tags": ["测试", "图片"],
                "category": "测试分类",
                "confidence": 0.9,
                "error": None,
            }
        }
        yield {
            "clean_tags": {
                "clean_tags": ["测试"],
                "error": None,
            }
        }
        yield {
            "save_result": {
                "saved": True,
                "record_id": 1,
                "error": None,
            }
        }


class SlowFakeGraph:
    async def astream(self, state, stream_mode, config=None):
        assert stream_mode == "updates"

        yield {
            "validate_image": {
                "image_valid": True,
                "error": None,
            }
        }
        await asyncio.sleep(0.05)
        yield {
            "save_result": {
                "saved": True,
                "record_id": 7,
                "error": None,
            }
        }


def setup_function():
    api.jobs.clear()


def test_health():
    with TestClient(api.app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_job_websocket_streams_node_events_and_final_state(monkeypatch):
    monkeypatch.setattr(api, "build_graph", lambda: FakeGraph())

    with TestClient(api.app) as client:
        response = client.post(
            "/api/auto-tag/jobs",
            json={"image_path": "examples/demo.webp"},
        )
        assert response.status_code == 202

        job_id = response.json()["job_id"]
        with client.websocket_connect(f"/ws/auto-tag/jobs/{job_id}") as websocket:
            first_event = websocket.receive_json()
            events = [websocket.receive_json() for _ in range(4)]

    assert first_event["type"] == "node_completed"
    assert first_event["node"] == "validate_image"
    assert first_event["job_id"] == job_id
    assert first_event["data"] == {
        "image_valid": True,
        "error": None,
    }

    final_event = events[-1]
    assert final_event["type"] == "workflow_completed"
    assert final_event["status"] == "completed"
    assert final_event["job_id"] == job_id
    assert final_event["data"]["description"] == "测试图片"
    assert final_event["data"]["clean_tags"] == ["测试"]
    assert final_event["data"]["saved"] is True
    assert final_event["data"]["record_id"] == 1


def test_job_websocket_replays_events_after_reconnect(monkeypatch):
    monkeypatch.setattr(api, "build_graph", lambda: SlowFakeGraph())

    with TestClient(api.app) as client:
        response = client.post(
            "/api/auto-tag/jobs",
            json={"image_path": "examples/demo.webp"},
        )
        job_id = response.json()["job_id"]

        with client.websocket_connect(f"/ws/auto-tag/jobs/{job_id}") as websocket:
            first_event = websocket.receive_json()

        with client.websocket_connect(f"/ws/auto-tag/jobs/{job_id}") as websocket:
            replayed_event = websocket.receive_json()
            next_event = websocket.receive_json()
            final_event = websocket.receive_json()

    assert first_event["node"] == "validate_image"
    assert replayed_event == first_event
    assert next_event["type"] == "node_completed"
    assert next_event["node"] == "save_result"
    assert final_event["type"] == "workflow_completed"


def test_create_job_rejects_missing_image_path():
    with TestClient(api.app) as client:
        response = client.post("/api/auto-tag/jobs", json={})

    assert response.status_code == 422


def test_missing_file_job_completes_with_error():
    with TestClient(api.app) as client:
        response = client.post("/api/auto-tag/jobs", json={"image_path": "missing.jpg"})
        job_id = response.json()["job_id"]

        with client.websocket_connect(f"/ws/auto-tag/jobs/{job_id}") as websocket:
            node_event = websocket.receive_json()
            final_event = websocket.receive_json()

    assert node_event["type"] == "node_completed"
    assert node_event["node"] == "validate_image"
    assert node_event["job_id"] == job_id
    assert node_event["data"]["image_valid"] is False
    assert "图片不存在" in node_event["data"]["error"]

    assert final_event["type"] == "workflow_completed"
    assert final_event["job_id"] == job_id
    assert final_event["data"]["image_valid"] is False
    assert "图片不存在" in final_event["data"]["error"]


def test_unknown_job_websocket_reports_error():
    with TestClient(api.app) as client:
        with client.websocket_connect("/ws/auto-tag/jobs/missing-job") as websocket:
            event = websocket.receive_json()

    assert event == {
        "type": "error",
        "job_id": "missing-job",
        "status": "failed",
        "message": "任务不存在：missing-job",
    }
