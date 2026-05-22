# 资源自动打标系统

基于 Python 和 LangGraph 构建的图片资源自动打标 Agent。系统接收一张图片，调用多模态大模型识别图片内容，自动生成结构化标签，并将识别结果保存到数据库中。

本项目的主要目的：

- 学习 Python 项目开发的基础语法和工程结构
- 学习 LangGraph 的节点、边、状态流转和 Agent 编排方式
- 实践多模态大模型在图片理解和自动标注场景中的使用
- 通过详细中文注释理解每一步代码的作用

## 功能概览

当前计划实现的核心流程如下：

1. 用户输入一张图片
2. 系统读取图片并进行基础校验
3. 多模态大模型分析图片内容
4. 根据识别结果生成标签
5. 对标签进行清洗、去重和结构化
6. 将最终打标结果保存到数据库
7. 返回图片标签、描述和入库状态

## 应用场景

本系统可用于以下场景：

- 素材库图片自动分类
- 电商商品图自动生成标签
- 内容管理系统资源归档
- 图库搜索关键词生成
- AI 视觉能力和 Agent 工作流学习

## 技术栈

计划使用的主要技术：

- Python：主开发语言
- LangGraph：构建 Agent 工作流
- LangChain：封装模型调用和工具能力
- OpenAI / 其他多模态模型：识别图片内容
- SQLite：本地轻量级数据存储
- Pydantic：定义结构化数据模型
- python-dotenv：管理环境变量

## 工作流设计

```text
输入图片
   |
   v
图片校验节点
   |
   v
图片内容识别节点
   |
   v
标签生成节点
   |
   v
标签清洗节点
   |
   v
数据库写入节点
   |
   v
输出打标结果
```

## 目录结构

```text
auto-tag/
├── readme.MD
├── requirements.txt
├── .env.example
├── main.py
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── graph.py
│   ├── state.py
│   ├── models.py
│   ├── nodes/
│   │   ├── __init__.py
│   │   ├── validate_image.py
│   │   ├── analyze_image.py
│   │   ├── generate_tags.py
│   │   ├── clean_tags.py
│   │   └── save_result.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── llm_service.py
│   │   └── db_service.py
│   └── utils/
│       ├── __init__.py
│       └── image_utils.py
├── data/
│   └── auto_tag.db
├── examples/
└── tests/
```

## 数据结构设计

一次打标结果可以包含以下字段：

```json
{
  "image_path": "examples/demo.jpg",
  "description": "一张展示城市夜景的图片，包含高楼、灯光和道路。",
  "tags": ["城市", "夜景", "建筑", "灯光", "道路"],
  "category": "城市风景",
  "confidence": 0.92,
  "created_at": "2026-05-20 10:30:00"
}
```

## 环境准备

建议使用 Python 3.11 或更高版本。

创建虚拟环境：

```bash
python -m venv .venv
```

激活虚拟环境：

```bash
source .venv/bin/activate
```

安装依赖：

```bash
pip install -r requirements.txt
```

创建环境变量文件：

```bash
cp .env.example .env
```

在 `.env` 中配置模型 API Key：

```bash
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=your_openrouter_api_key_here
OPENROUTER_MODEL=openrouter/auto
```

如果使用 OpenAI 官方接口，也可以配置为：

```bash
LLM_PROVIDER=openai
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4.1-mini
```

## 使用方式

命令行运行示例：

```bash
python main.py examples/demo.jpg
```

期望输出：

```text
图片路径：examples/demo.jpg
图片描述：一张展示城市夜景的图片，包含高楼、灯光和道路。
标签：城市、夜景、建筑、灯光、道路
分类：城市风景
入库状态：成功
```

## Job + WebSocket API

启动 Web 服务：

```bash
.venv/bin/uvicorn app.api:app --host 127.0.0.1 --port 8000
```

健康检查：

```text
GET http://127.0.0.1:8000/health
```

创建后台任务：

```bash
curl -X POST http://127.0.0.1:8000/api/auto-tag/jobs \
  -H "Content-Type: application/json" \
  -d '{"image_path":"examples/demo.webp"}'
```

返回示例：

```json
{
  "job_id": "f17f0c6f4a3f46a9a2d45f2e2b9b8b8a",
  "status": "running",
  "websocket_url": "/ws/auto-tag/jobs/f17f0c6f4a3f46a9a2d45f2e2b9b8b8a"
}
```

订阅任务事件：

```text
ws://127.0.0.1:8000/ws/auto-tag/jobs/{job_id}
```

每个 LangGraph 节点完成后，服务端会推送一次节点状态：

```json
{
  "type": "node_completed",
  "job_id": "f17f0c6f4a3f46a9a2d45f2e2b9b8b8a",
  "node": "validate_image",
  "status": "completed",
  "data": {
    "image_valid": true,
    "error": null
  }
}
```

工作流结束后，服务端会推送最终状态：

```json
{
  "type": "workflow_completed",
  "job_id": "f17f0c6f4a3f46a9a2d45f2e2b9b8b8a",
  "status": "completed",
  "data": {
    "image_path": "examples/demo.webp",
    "description": "",
    "raw_tags": [],
    "clean_tags": [],
    "category": "",
    "confidence": 0.0,
    "saved": false,
    "record_id": null,
    "error": null
  }
}
```

如果 WebSocket 客户端意外断开，服务端后台任务会继续运行。客户端重新连接同一个 `job_id` 的 WebSocket 地址后，服务端会先回放已经产生的事件，再继续推送新事件。

本地测试客户端：

```bash
.venv/bin/python websocket_test_client.py --image-path examples/demo.webp --simulate-disconnect
```

## LangGraph 状态设计

Agent 工作流中的状态可以设计为：

```python
from typing import TypedDict


class AutoTagState(TypedDict):
    image_path: str
    image_valid: bool
    description: str
    raw_tags: list[str]
    clean_tags: list[str]
    category: str
    confidence: float
    error: str | None
```

每个节点只负责处理状态中的一部分字段，让工作流更清晰，也更方便调试。

## 已实现功能

- [x] 初始化 Python 项目结构
- [x] 编写图片路径校验逻辑
- [x] 编写 LangGraph 工作流
- [x] 实现标签清洗节点
- [x] 实现 SQLite 入库
- [x] 增加命令行调用入口
- [x] 增加基础测试用例

## 开发计划

- [ ] 接入多模态大模型
- [ ] 生成结构化标签结果
- [ ] 补充示例图片和运行说明
- [ ] 增加错误处理和日志输出
- [ ] 增加更多测试用例

## 学习重点

开发过程中建议重点关注：

- Python 函数、类型注解、模块导入和异常处理
- LangGraph 中 StateGraph 的使用方式
- 节点函数如何读取和更新状态
- 大模型输出如何转换为稳定的数据结构
- 数据库表结构如何设计
- 如何写清楚、可维护的中文注释

## 注意事项

- 不要将真实 API Key 提交到代码仓库
- 图片文件建议限制大小，避免模型调用成本过高
- 大模型返回结果可能不稳定，需要增加格式校验
- 标签生成后应进行去重、清洗和统一命名
- 入库前应记录图片路径、标签、描述、分类和创建时间

## 项目状态

当前项目已经具备基础工程结构和可运行入口。配置 `.env` 并放入待识别图片后，可以通过命令行触发完整 LangGraph 工作流。
