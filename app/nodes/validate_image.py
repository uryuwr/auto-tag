from app.utils.image_utils import is_supported_image


def validate_image_node(state):
    """校验图片路径和类型，保证后续节点拿到的是可处理图片。"""
    image_path = state["image_path"]

    valid, error = is_supported_image(image_path)
    if not valid:
        return {
            "image_valid": False,
            "error": error,
        }

    return {
        "image_valid": True,
        "error": None,
    }
