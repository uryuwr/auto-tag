import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from app.graph import build_graph


def parse_args():
    parser = argparse.ArgumentParser(description="图片资源自动打标系统")
    parser.add_argument("image_path", help="需要打标的图片路径")
    return parser.parse_args()


async def run():
    load_dotenv()
    args = parse_args()

    image_path = str(Path(args.image_path).expanduser())
    graph = build_graph()

    # LangGraph 的 ainvoke 会从初始状态开始，依次执行图中的节点。
    result = await graph.ainvoke(
        {
            "image_path": image_path,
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
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    asyncio.run(run())


if __name__ == "__main__":
    main()
