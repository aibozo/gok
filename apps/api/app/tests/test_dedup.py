from app.services.kg.dedup import should_merge


def test_should_merge_deterministic():
    assert isinstance(should_merge("Python", "Python"), bool)
    # Same text should merge
    assert should_merge("Python", "Python", threshold=0.90) is True
    # Different strings likely not merge at high threshold
    assert should_merge("Python", "Banana", threshold=0.99) is False
