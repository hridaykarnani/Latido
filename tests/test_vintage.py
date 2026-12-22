from datetime import datetime, timedelta, timezone

from chilelatido.vintage import VintageStore

T0 = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def test_save_latest_and_as_of(tmp_path):
    times = iter([T0, T0 + timedelta(days=1), T0 + timedelta(days=2)])
    store = VintageStore(tmp_path, clock=lambda: next(times))
    for version in (1, 2, 3):
        store.save("bde", "A.B", {"v": version})
    assert [store.load(p)["payload"]["v"] for p in store.paths("bde", "A.B")] == [1, 2, 3]
    assert store.as_of("bde", "A.B", T0 + timedelta(days=1, hours=1))["payload"]["v"] == 2
    assert store.as_of("bde", "A.B", T0 - timedelta(seconds=1)) is None
    assert store.latest("bde", "A.B")["payload"]["v"] == 3


def test_same_instant_never_overwrites_and_keeps_order(tmp_path):
    store = VintageStore(tmp_path, clock=lambda: T0)
    store.save("bde", "K", {"v": 1})
    store.save("bde", "K", {"v": 2})
    store.save("bde", "K", {"v": 3})
    assert [store.load(p)["payload"]["v"] for p in store.paths("bde", "K")] == [1, 2, 3]


def test_unknown_series_is_empty(tmp_path):
    store = VintageStore(tmp_path)
    assert store.paths("bde", "NOPE") == []
    assert store.latest("bde", "NOPE") is None
