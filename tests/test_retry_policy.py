from app.retry_policy import should_retry_analyze_image


class FakeAPIConnectionError(Exception):
    pass


class FakeAPITimeoutError(Exception):
    pass


class FakeRateLimitError(Exception):
    status_code = 429


class FakeServerError(Exception):
    status_code = 500


def test_retry_on_timeout_error():
    assert should_retry_analyze_image(TimeoutError("timeout")) is True


def test_retry_on_network_error_name():
    FakeAPIConnectionError.__name__ = "APIConnectionError"
    assert should_retry_analyze_image(FakeAPIConnectionError("network")) is True


def test_retry_on_api_timeout_error_name():
    FakeAPITimeoutError.__name__ = "APITimeoutError"
    assert should_retry_analyze_image(FakeAPITimeoutError("timeout")) is True


def test_do_not_retry_value_error():
    assert should_retry_analyze_image(ValueError("bad json")) is False


def test_do_not_retry_quota_or_rate_limit_error():
    FakeRateLimitError.__name__ = "RateLimitError"
    assert should_retry_analyze_image(FakeRateLimitError("quota")) is False


def test_retry_on_5xx_status_error():
    assert should_retry_analyze_image(FakeServerError("server error")) is True
