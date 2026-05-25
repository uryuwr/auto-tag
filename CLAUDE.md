# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Auto Tag (资源自动打标系统) — a Python image auto-tagging agent built with LangGraph. It accepts an image path, invokes a multimodal LLM to analyze the image content, generates structured tags, and saves results into SQLite. It runs in two modes:

- **CLI mode**: `python main.py <image_path>` — direct LangGraph workflow
- **Web API + WebSocket mode**: `uvicorn app.api:app` — async job queue with real-time event streaming and human-in-the-loop review

## Quick Start

```bash
# Setup
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # then fill in API keys

# Run CLI
python main.py examples/demo.webp

# Run Web server
.venv/bin/uvicorn app.api:app --host 127.0.0.1 --port 8000

# Run WebSocket test client
.venv/bin/python websocket_test_client.py --image-path examples/demo.webp [--simulate-disconnect]
```

## Test Commands

```bash
# Run all tests
pytest tests/

# Run a specific test file
pytest tests/test_api.py

# Run a specific test function
pytest tests/test_retry_policy.py -k test_retry_on_timeout

# Run tests with verbose output
pytest tests/ -v
```

## Environment Variables

Configured via `.env` (see `.env.example` for template):

| Variable | Description |
|---|---|
| `LLM_PROVIDER` | `openrouter` or `openai` |
| `OPENAI_API_KEY` | OpenAI API key |
| `OPENAI_MODEL` | e.g. `gpt-4.1-mini` |
| `OPENROUTER_API_KEY` | OpenRouter API key |
| `OPENROUTER_MODEL` | e.g. `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` |
| `DATABASE_PATH` | SQLite db path, default `data/auto_tag.db` |

## Architecture

### LangGraph Workflow (4 nodes)

```
validate_image ──error──→ END
     │
     ▼ (valid)
analyze_image ──error──→ END
     │
     ├─ human_approved=None (first run) → interrupt_after pauses here, waits for human review
     ├─ human_approved=True → clean_tags
     ├─ human_approved=False, retry_count<3 → analyze_image (retry)
     └─ human_approved=False, retry_count≥3 → END
          │
          ▼
     clean_tags → save_result → END
```

### State Schema (`AutoTagState` in `app/state.py`)

- `image_path`, `image_valid`, `description`, `raw_tags`, `clean_tags`, `category`, `confidence`
- `saved`, `record_id`, `error`
- `human_approved` (None/True/False), `human_feedback`, `retry_count`

### API Endpoints (`app/api.py`)

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check |
| `/api/auto-tag/jobs` | POST | Create a tagging job (returns `job_id` + `websocket_url`) |
| `/api/auto-tag/jobs/{job_id}` | GET | Get job status and result data |
| `/api/auto-tag/jobs/{job_id}/submit-human-check` | POST | Submit human review decision |
| `/ws/auto-tag/jobs/{job_id}` | WebSocket | Real-time event stream (`node_completed`, `workflow_completed`, `pending_human_review`, `error`), supports event replay on reconnect |

### Directory Layout

```
├── main.py                          # CLI entry point
├── app/
│   ├── api.py                       # FastAPI app (REST + WebSocket endpoints)
│   ├── config.py                    # Settings dataclass, loaded from env vars
│   ├── graph.py                     # LangGraph StateGraph definition + compile
│   ├── models.py                    # Pydantic models (request/response schemas)
│   ├── state.py                     # AutoTagState TypedDict
│   ├── retry_policy.py              # Retry logic for LLM calls
│   ├── nodes/
│   │   ├── validate_image.py        # Node 1: image path validation
│   │   ├── analyze_image.py         # Node 2: multimodal LLM analysis
│   │   ├── clean_tags.py            # Node 3: dedup/normalize tags
│   │   └── save_result.py           # Node 4: SQLite persistence
│   ├── services/
│   │   ├── llm_service.py           # OpenAI & OpenRouter integration
│   │   └── db_service.py            # SQLite CRUD operations
│   └── utils/
│       └── image_utils.py           # Image validation helpers
├── tests/
│   ├── test_api.py                  # FastAPI + WebSocket integration tests
│   ├── test_clean_tags.py           # Tag cleaning unit test
│   ├── test_image_utils.py          # Image validation unit test
│   ├── test_llm_service.py          # LLM response parsing tests
│   └── test_retry_policy.py         # Retry policy unit tests
└── data/
    └── auto_tag.db                  # SQLite database (gitignored)
```

### LLM Service (`app/services/llm_service.py`)

