"""Audit 3: the in-memory render cache keeps only the newest images."""

from onshape_mcp.api import rendering


def test_cache_drops_oldest(monkeypatch):
    monkeypatch.setattr(rendering, "_IMAGE_CACHE", {})
    monkeypatch.setattr(rendering, "_IMAGE_META", {})
    monkeypatch.setattr(rendering, "_IMAGE_CACHE_MAX", 3)
    ids = [rendering._put_image(f"png{i}".encode(), {}) for i in range(5)]
    assert list(rendering._IMAGE_CACHE) == ids[2:]
    assert set(rendering._IMAGE_META) == set(ids[2:])


def test_reput_same_image_refreshes_it(monkeypatch):
    monkeypatch.setattr(rendering, "_IMAGE_CACHE", {})
    monkeypatch.setattr(rendering, "_IMAGE_META", {})
    monkeypatch.setattr(rendering, "_IMAGE_CACHE_MAX", 2)
    a = rendering._put_image(b"a", {})
    rendering._put_image(b"b", {})
    rendering._put_image(b"a", {})
    rendering._put_image(b"c", {})
    assert a in rendering._IMAGE_CACHE
