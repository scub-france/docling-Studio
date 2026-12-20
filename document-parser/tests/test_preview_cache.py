from infra.preview_cache import PreviewCache


def test_preview_cache_evicts_oldest_image_to_stay_within_byte_budget():
    cache = PreviewCache(max_bytes=6)
    first = ("org-a", "a.pdf", 1, 1, 1, 150, "png")
    second = ("org-a", "a.pdf", 1, 1, 2, 150, "png")
    third = ("org-a", "a.pdf", 1, 1, 3, 150, "png")

    cache.put(first, b"aaa")
    cache.put(second, b"bb")
    assert cache.get(first) == b"aaa"  # A recently used page survives eviction.
    cache.put(third, b"ccc")

    assert cache.get(first) == b"aaa"
    assert cache.get(second) is None
    assert cache.get(third) == b"ccc"


def test_preview_cache_skips_image_larger_than_budget():
    cache = PreviewCache(max_bytes=2)
    key = ("org-a", "a.pdf", 1, 1, 1, 150, "png")
    cache.put(key, b"abc")
    assert cache.get(key) is None


def test_preview_cache_isolates_identical_paths_across_orgs():
    cache = PreviewCache(max_bytes=1024)
    key_a = ("org-a", "shared.pdf", 10, 100, 1, 150, "png")
    key_b = ("org-b", "shared.pdf", 10, 100, 1, 150, "png")

    cache.put(key_a, b"org-a-bytes")
    assert cache.get(key_a) == b"org-a-bytes"
    assert cache.get(key_b) is None

    cache.put(key_b, b"org-b-bytes")
    assert cache.get(key_a) == b"org-a-bytes"
    assert cache.get(key_b) == b"org-b-bytes"
