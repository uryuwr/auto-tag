from app.utils.image_utils import is_supported_image


def test_is_supported_image_rejects_missing_file():
    valid, error = is_supported_image("missing.jpg")

    assert valid is False
    assert "图片不存在" in error
