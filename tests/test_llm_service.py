from types import SimpleNamespace

import pytest

from app.services.llm_service import extract_openrouter_text, parse_json_from_text


def test_parse_json_from_text_rejects_empty_content():
    with pytest.raises(ValueError, match="模型没有返回"):
        parse_json_from_text(None)


def test_extract_openrouter_text_from_string_content():
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content='{"description": "demo"}'),
            )
        ]
    )

    assert extract_openrouter_text(response) == '{"description": "demo"}'


def test_extract_openrouter_text_reports_empty_content():
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content=None),
            )
        ]
    )

    with pytest.raises(ValueError, match="OpenRouter 返回了空内容"):
        extract_openrouter_text(response)
