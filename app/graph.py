from langgraph.graph import END, StateGraph
from langgraph.types import RetryPolicy

from app.nodes.analyze_image import (
    ANALYZE_IMAGE_MAX_ATTEMPTS,
    ANALYZE_IMAGE_TIMEOUT_SECONDS,
    analyze_image_node,
    build_analyze_image_error,
)
from app.nodes.clean_tags import clean_tags_node
from app.nodes.save_result import save_result_node
from app.nodes.validate_image import validate_image_node
from app.retry_policy import should_retry_analyze_image
from app.state import AutoTagState


def should_continue_after_validation(state):
    """图片校验失败时提前结束，避免继续调用大模型产生费用。"""
    if state.get("error"):
        return "end"
    return "analyze"


def should_continue_after_analysis(state):
    """模型识别完成后的路由逻辑，支持人工审核。
    
    路由规则：
    1. 如果有错误 → END
    2. 如果人工审核结果为None（首次执行）→ clean_tags（LangGraph的interrupt_after会在analyze_image后自动暂停）
    3. 如果人工审核批准 → clean_tags（继续处理）
    4. 如果人工审核拒绝且重试次数<3 → 回到analyze_image（重新分析）
    5. 如果人工审核拒绝且重试次数≥3 → END（达到重试上限）
    """
    if state.get("error"):
        return "end"
    
    human_approved = state.get("human_approved")
    
    # 首次执行（human_approved为None）或人工批准 → 继续到clean_tags
    # 注意：interrupt_after会在analyze_image执行完后自动中断，无需在此处理
    if human_approved is None or human_approved:
        return "clean_tags"
    
    # 人工拒绝 → 根据重试次数决定
    retry_count = state.get("retry_count", 0)
    if retry_count < 3:
        return "analyze"  # 回到分析节点重试
    
    return "end"  # 达到重试上限，结束


def analyze_image_error_handler(state, error: Exception):
    """大模型节点重试耗尽后，把失败信息写回状态并优雅结束流程。"""
    original_error = getattr(error, "error", error)
    result = build_analyze_image_error(
        original_error,
        retry_exhausted=should_retry_analyze_image(original_error),
    )
    print(f"[错误] {result['error']}")
    return result


def build_graph():
    """创建并编译 LangGraph 工作流。
    
    工作流执行流程：
    validate_image (校验图片)
         ↓
    [条件判断] 是否出错？
         ├─ 否 → analyze_image (分析图片)
         │        ↓
         │   [条件判断] 是否出错？
         │        ├─ 否 → clean_tags (清理标签) → save_result (保存结果) → END
         │        └─ 是 → END (错误提前结束)
         └─ 是 → END (错误提前结束)
    """
    # 初始化状态图，传入共享状态类型 AutoTagState
    # AutoTagState 定义了各节点之间传递的所有共享数据结构
    graph = StateGraph(AutoTagState)

    # 添加工作流的 4 个处理节点
    # 每个节点是一个函数，接收当前状态，返回状态的更新部分
    graph.add_node("validate_image", validate_image_node)      # 节点 1: 校验图片是否有效
    graph.add_node(                                            # 节点 2: 调用大模型分析图片
        "analyze_image",
        analyze_image_node,
        retry_policy=RetryPolicy(
            max_attempts=ANALYZE_IMAGE_MAX_ATTEMPTS,
            retry_on=should_retry_analyze_image,
        ),
        error_handler=analyze_image_error_handler,
    )
    graph.add_node("clean_tags", clean_tags_node)              # 节点 3: 清理和优化识别出的标签
    graph.add_node("save_result", save_result_node)            # 节点 4: 将结果保存到数据库

    # 设置工作流的入口点，所有执行都从这个节点开始
    graph.set_entry_point("validate_image")
    
    # ========== 条件边 1: validate_image 之后的条件路由 ==========
    # 根据 should_continue_after_validation 函数的返回值决定下一步去哪
    graph.add_conditional_edges(
        source="validate_image",  # 从这个节点出发
        path=should_continue_after_validation,  # 条件判断函数
        path_map={
            # 函数返回 "analyze" 时，路由到 analyze_image 节点
            "analyze": "analyze_image",
            # 函数返回 "end" 时，直接结束工作流（校验失败，避免调用大模型产生费用）
            "end": END,
        },
    )
    
    # ========== 条件边 2: analyze_image 之后的条件路由 ==========
    # 根据 should_continue_after_analysis 函数的返回值决定下一步
    # 支持人工审核中断（由interrupt_after自动处理）和条件重试
    graph.add_conditional_edges(
        source="analyze_image",  # 从这个节点出发
        path=should_continue_after_analysis,  # 条件判断函数
        path_map={
            # 函数返回 "clean_tags" 时，路由到 clean_tags 节点（人工批准或首次执行）
            "clean_tags": "clean_tags",
            # 函数返回 "analyze" 时，回到 analyze_image 节点重试（人工拒绝且未达重试上限）
            "analyze": "analyze_image",
            # 函数返回 "end" 时，直接结束工作流（人工拒绝且达到重试上限，或识别失败）
            "end": END,
        },
    )
    
    # ========== 普通边：无条件路由 ==========
    # clean_tags 处理完后，无条件地传递到下一个节点
    graph.add_edge("clean_tags", "save_result")
    
    # save_result 处理完后，无条件地结束工作流
    graph.add_edge("save_result", END)

    # 编译图：将 StateGraph 转换为可执行的 CompiledStateGraph
    # 编译后的图才能通过 .invoke() 方法执行
    # 
    # interrupt_after=["analyze_image"] 配置：
    # 在 analyze_image 节点执行完毕后暂停，等待人工审核反馈
    # LangGraph 会自动保存此时的 state checkpoint
    from langgraph.checkpoint.memory import MemorySaver
    
    return graph.compile(
        checkpointer=MemorySaver(),  # 使用内存存储checkpoint（生产环境可升级为SQLite）
        interrupt_after=["analyze_image"],  # 在analyze_image后中断，等待人工审核
    )
