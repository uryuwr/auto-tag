from pathlib import Path


SUPPORTED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_IMAGE_SIZE_MB = 10


def is_supported_image(image_path):
    """检查图片是否存在、扩展名是否支持、大小是否合理。"""
    path = Path(image_path)

    if not path.exists():
        return False, "图片不存在：{}".format(image_path)

    if not path.is_file():
        return False, "路径不是文件：{}".format(image_path)

    if path.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
        return False, "不支持的图片格式：{}".format(path.suffix)

    size_mb = path.stat().st_size / 1024 / 1024
    if size_mb > MAX_IMAGE_SIZE_MB:
        return False, "图片过大：{:.2f}MB，最大支持 {}MB".format(size_mb, MAX_IMAGE_SIZE_MB)

    return True, None
