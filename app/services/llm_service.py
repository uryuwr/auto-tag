import base64
import json
import mimetypes
from pathlib import Path

from openai import OpenAI

from app.config import get_settings
from app.models import ImageAnalysisResult


def encode_image_to_data_url(image_path):
    """把本地图片转换成大模型可读取的 data URL。"""
    path = Path(image_path)
    mime_type = mimetypes.guess_type(str(path))[0] or "image/jpeg"
    image_base64 = base64.b64encode(path.read_bytes()).decode("utf-8")
    return "data:{};base64,{}".format(mime_type, image_base64)


def parse_json_from_text(text):
    """尽量从模型文本中解析 JSON，兼容模型偶尔包裹代码块的情况。"""
    if not text:
        raise ValueError("模型没有返回可解析的文本内容")

    content = text.strip()
    if content.startswith("```"):
        content = content.strip("`")
        if content.lower().startswith("json"):
            content = content[4:]
    return json.loads(content.strip())


def extract_openrouter_text(response):
    """从 OpenRouter 响应中提取文本，遇到空响应时给出可读错误。"""
    if not getattr(response, "choices", None):
        raise ValueError("OpenRouter 没有返回 choices，请检查模型是否可用")

    choice = response.choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    message = getattr(choice, "message", None)
    content = getattr(message, "content", None)

    if isinstance(content, str) and content.strip():
        return content

    if isinstance(content, list):
        text_parts = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
            else:
                text = getattr(item, "text", None)
            if text:
                text_parts.append(text)

        if text_parts:
            return "\n".join(text_parts)

    refusal = getattr(message, "refusal", None)
    if refusal:
        raise ValueError("OpenRouter 模型拒绝响应：{}".format(refusal))

    raise ValueError(
        "OpenRouter 返回了空内容，finish_reason={}。"
        "当前模型可能不支持图片输入或免费路由没有选到可用视觉模型，"
        "请换用明确支持 vision 的模型。".format(finish_reason)
    )


def build_prompt():
    return (
        "请分析这张图片，并只返回 JSON。"
        "JSON 字段必须包含：description、tags、category、confidence。"
        "description 使用中文，tags 是中文字符串数组，"
        "category 是简短中文分类，confidence 是 0 到 1 的数字。"
        "不要返回 Markdown，不要返回代码块。"
    )


def analyze_image(image_path):
    """根据配置调用多模态模型分析图片，并返回结构化结果。"""
    settings = get_settings()
    image_data_url = encode_image_to_data_url(image_path)

    if settings.llm_provider == "openrouter":
        return analyze_image_with_openrouter(settings, image_data_url)

    if settings.llm_provider == "openai":
        return analyze_image_with_openai(settings, image_data_url)

    raise RuntimeError("不支持的 LLM_PROVIDER：{}".format(settings.llm_provider))


def analyze_image_with_openai(settings, image_data_url):
    """调用 OpenAI Responses API。"""
    if not settings.openai_api_key:
        raise RuntimeError("缺少 OPENAI_API_KEY，请先在 .env 中配置")

    print("  [LLM] 连接到 OpenAI...")
    client = OpenAI(api_key=settings.openai_api_key, timeout=60.0)
    print(f"  [LLM] 使用模型: {settings.openai_model}")
    print("  [LLM] 发送请求...")
    response = client.responses.create(
        model=settings.openai_model,
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": build_prompt(),
                    },
                    {
                        "type": "input_image",
                        "image_url": image_data_url,
                    },
                ],
            }
        ],
    )

    print("  [LLM] 收到响应，正在解析 JSON...")
    data = parse_json_from_text(response.output_text)
    print("  [LLM] JSON 解析成功")
    return ImageAnalysisResult(**data)


def analyze_image_with_openrouter(settings, image_data_url):
    """调用 OpenRouter 的 OpenAI 兼容 Chat Completions API。"""
    if not settings.openrouter_api_key:
        raise RuntimeError("缺少 OPENROUTER_API_KEY，请先在 .env 中配置")

    print("  [LLM] 连接到 OpenRouter...")
    client = OpenAI(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        timeout=60.0,
    )
    print(f"  [LLM] 使用模型: {settings.openrouter_model}")
    print("  [LLM] 发送请求...")
    response = client.chat.completions.create(
        model=settings.openrouter_model,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": build_prompt(),
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image_data_url,
                        },
                    },
                ],
            }
        ],
    )

    print("  [LLM] 收到响应，正在解析 JSON...")
    text = extract_openrouter_text(response)
    data = parse_json_from_text(text)
    print("  [LLM] JSON 解析成功")
    return ImageAnalysisResult(**data)
