from app.nodes.clean_tags import clean_tags


def test_clean_tags_removes_duplicates_and_noise():
    raw_tags = ["城市夜景", "夜晚", "夜景", "建筑物", "灯 光", "", "图片", "建筑"]

    assert clean_tags(raw_tags) == ["城市夜景", "夜景", "建筑", "灯光"]
