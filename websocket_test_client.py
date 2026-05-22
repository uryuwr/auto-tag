"""
Auto Tag WebSocket 测试客户端。

启动服务：
    .venv/bin/uvicorn app.api:app --host 127.0.0.1 --port 8000

验证缺失图片，不会调用大模型：
    .venv/bin/python websocket_test_client.py

验证真实图片，会调用大模型，需要先配置 .env：
    .venv/bin/python websocket_test_client.py --image-path examples/demo.webp

验证断线重连：
    .venv/bin/python websocket_test_client.py --image-path examples/demo.webp --simulate-disconnect
"""

import argparse
import asyncio
import json
from urllib import request

import websockets


TERMINAL_EVENT_TYPES = {"workflow_completed", "error"}


class AutoTagJobTester:
    """先创建后台任务，再订阅任务事件，支持用同一个 job_id 断线重连。"""

    def __init__(
        self,
        api_base_url,
        ws_base_url,
        image_path,
        max_retries=5,
        retry_delay=2,
        simulate_disconnect=False,
    ):
        self.api_base_url = api_base_url.rstrip("/")
        self.ws_base_url = ws_base_url.rstrip("/")
        self.image_path = image_path
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.simulate_disconnect = simulate_disconnect
        self.job_id = None

    def create_job(self):
        """调用 POST /api/auto-tag/jobs 创建后台任务，并保存 job_id。"""
        url = "{}/api/auto-tag/jobs".format(self.api_base_url)
        body = json.dumps({"image_path": self.image_path}).encode("utf-8")
        http_request = request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with request.urlopen(http_request) as response:
            data = json.loads(response.read().decode("utf-8"))

        self.job_id = data["job_id"]
        print("created job:", json.dumps(data, ensure_ascii=False, indent=2))

    async def run(self):
        if not self.job_id:
            self.create_job()

        for attempt in range(1, self.max_retries + 1):
            try:
                completed = await self.subscribe_once(attempt)
                if completed:
                    return
            except Exception as exc:
                print("connection failed: attempt {}/{}: {}".format(attempt, self.max_retries, exc))

            if attempt < self.max_retries:
                await asyncio.sleep(self.retry_delay)

        raise RuntimeError("重试次数耗尽，任务仍未完成：{}".format(self.job_id))

    async def subscribe_once(self, attempt):
        """订阅 WS /ws/auto-tag/jobs/{job_id}，服务端会先回放历史事件。"""
        url = "{}/ws/auto-tag/jobs/{}".format(self.ws_base_url, self.job_id)
        received_count = 0

        async with websockets.connect(url) as websocket:
            print("connected:", url)

            while True:
                message = await websocket.recv()
                event = json.loads(message)
                received_count += 1
                print(json.dumps(event, ensure_ascii=False, indent=2))

                if self.should_simulate_disconnect(attempt, received_count, event):
                    print("simulate disconnect, reconnecting with same job_id:", self.job_id)
                    return False

                if event.get("type") in TERMINAL_EVENT_TYPES:
                    return True

    def should_simulate_disconnect(self, attempt, received_count, event):
        """第一次连接收到第一个非终态事件后主动断开，用来验证事件回放。"""
        return (
            self.simulate_disconnect
            and attempt == 1
            and received_count == 1
            and event.get("type") not in TERMINAL_EVENT_TYPES
        )


def parse_args():
    parser = argparse.ArgumentParser(description="Auto Tag Job WebSocket 测试客户端")
    parser.add_argument(
        "--api-base-url",
        default="http://127.0.0.1:8000",
        help="HTTP API 基础地址",
    )
    parser.add_argument(
        "--ws-base-url",
        default="ws://127.0.0.1:8000",
        help="WebSocket 基础地址",
    )
    parser.add_argument(
        "--image-path",
        default="missing.jpg",
        help="需要提交给自动打标服务的图片路径",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=5,
        help="WebSocket 断线后的最大重连次数",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=2.0,
        help="每次重连前等待的秒数",
    )
    parser.add_argument(
        "--simulate-disconnect",
        action="store_true",
        help="收到第一个节点事件后主动断开，再用同一个 job_id 重连",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    tester = AutoTagJobTester(
        api_base_url=args.api_base_url,
        ws_base_url=args.ws_base_url,
        image_path=args.image_path,
        max_retries=args.max_retries,
        retry_delay=args.retry_delay,
        simulate_disconnect=args.simulate_disconnect,
    )
    asyncio.run(tester.run())


if __name__ == "__main__":
    main()
