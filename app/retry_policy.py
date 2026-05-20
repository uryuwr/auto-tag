RETRYABLE_EXCEPTION_NAMES = {
    "NodeTimeoutError",
    "APITimeoutError",
    "APIConnectionError",
    "ConnectError",
    "ReadTimeout",
    "ConnectTimeout",
    "TimeoutException",
}

NON_RETRYABLE_EXCEPTION_NAMES = {
    "AuthenticationError",
    "BadRequestError",
    "PermissionDeniedError",
    "RateLimitError",
}


def unwrap_node_error(exc):
    """LangGraph 的 NodeError 会把原始异常放在 error 字段里。"""
    return getattr(exc, "error", exc)


def should_retry_analyze_image(exc):
    """只重试超时和网络异常，避免对鉴权、额度、参数错误做无意义重试。"""
    exc = unwrap_node_error(exc)

    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True

    exc_name = exc.__class__.__name__
    if exc_name in NON_RETRYABLE_EXCEPTION_NAMES:
        return False

    status_code = getattr(exc, "status_code", None)
    if status_code is not None:
        return 500 <= int(status_code) < 600

    return exc_name in RETRYABLE_EXCEPTION_NAMES
