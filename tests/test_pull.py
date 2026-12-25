"""Offline tests for chilelatido.pull. Payloads are synthetic (built in the test, not real data)."""

from datetime import date, datetime, timezone

import pandas as pd
import pytest

from chilelatido.bde import InvalidCredentials, InvalidRequest, SeriesNotFound, parse_getseries
from chilelatido.pull import merge_window, payload_digest, pull_registry, write_run_log
from chilelatido.tidy import read_meta, read_series
from chilelatido.vintage import VintageStore

TODAY = date(2026, 12, 22)


def payload(code, points):
    """A GetSeries response with (DD-MM-YYYY, value) points. Synthetic."""
    return {
        "Codigo": 0,
        "Descripcion": "Success",
        "Series": {
            "descripEsp": f"Serie sintética {code}",
            "descripIng": f"Synthetic series {code}",
            "seriesId": code,
            "Obs": [{"indexDateString": d, "value": v, "statusCode": "OK"} for d, v in points],
        },
        "SeriesInfos": [],
    }


class FakeClient:
    """Stands in for BDEClient; responses keyed by code, every call recorded."""

    def __init__(self, responses, refuse_windows=False):
        self.responses = responses
        self.refuse_windows = refuse_windows
        self.calls = []

    def get_series(self, code, first=None, last=None, *, snapshot=True):
        self.calls.append((code, first))
        if self.refuse_windows and first is not None:
            raise InvalidRequest("synthetic refusal")
        response = self.responses[code]
        if isinstance(response, Exception):
            raise response
        return parse_getseries(response, code)


REGISTRY = pd.DataFrame(
    {
        "key": ["usd", "cpi", "web"],
        "source": ["BDE", "BDE", "INE"],
        "bde_code": ["X.D", "Y.M", ""],
    }
)
FREQ = {"X.D": "DAILY", "Y.M": "MONTHLY"}


@pytest.fixture
def paths(tmp_path):
    clock = lambda: datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)  # noqa: E731
    return tmp_path / "series", VintageStore(tmp_path / "vintages", clock=clock)


def run(client, paths, **kwargs):
    series_root, store = paths
    return pull_registry(
        client, store, REGISTRY, series_root=series_root, catalog_frequency=FREQ, today=TODAY, **kwargs
    )


def test_first_pull_archives_raw_then_writes_tidy_files(paths):
    client = FakeClient(
        {
            "X.D": payload("X.D", [("19-12-2026", "1010.5"), ("20-12-2026", "NaN"), ("22-12-2026", "1005.62")]),
            "Y.M": payload("Y.M", [("01-10-2026", "0.4"), ("01-11-2026", "0.6")]),
        }
    )
    outcomes = run(client, paths)
    assert [o.status for o in outcomes] == ["saved", "saved"]
    series_root, store = paths
    assert len(store.paths("bde", "X.D")) == 1
    usd = read_series("usd", series_root)
    assert list(usd.round(2)) == [1010.5, 1005.62]  # the NaN day is dropped
    meta = read_meta(series_root)
    assert meta.loc["usd", "last_date"] == "2026-12-22"
    assert meta.loc["cpi", "title_es"] == "Serie sintética Y.M"
    assert client.calls == [("X.D", None), ("Y.M", None)]  # no stored history yet: full pulls


def test_a_full_pull_records_when_it_checked_even_without_changes(paths):
    import json

    client = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1005.62")]), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths, clock=lambda: datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc))
    series_root, _ = paths
    later = lambda: datetime(2026, 12, 24, 8, 46, tzinfo=timezone.utc)  # noqa: E731
    run(client, paths, clock=later)  # nothing new
    record = json.loads((series_root / "_checked.json").read_text())
    assert record == {"checked_at": "2026-12-24T08:46:00+00:00", "checked": 2, "changed": 0, "failed": 0}
    assert read_meta(series_root).loc["usd", "changed_at"] == "2026-12-22T12:00:00+00:00"  # the change stays put


def test_a_pull_of_a_few_keys_or_a_failed_one_is_not_a_check(paths):
    series_root, _ = paths
    client = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1005.62")]), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths, keys=["usd"])
    assert not (series_root / "_checked.json").exists()
    down = FakeClient({"X.D": SeriesNotFound("synthetic"), "Y.M": SeriesNotFound("synthetic")})
    run(down, paths)
    assert not (series_root / "_checked.json").exists()


def test_unchanged_response_is_not_archived_again(paths):
    client = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1005.62")]), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths)
    second = run(client, paths)
    assert [o.status for o in second] == ["unchanged", "unchanged"]
    assert len(paths[1].paths("bde", "Y.M")) == 1


def test_daily_series_with_history_are_pulled_from_january_of_last_year(paths):
    old = payload("X.D", [("02-01-2020", "800"), ("03-01-2025", "950"), ("19-12-2026", "1010")])
    client = FakeClient({"X.D": old, "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths)
    # The window returns a revision on 03-01-2025 and a new day.
    client.responses["X.D"] = payload("X.D", [("03-01-2025", "951"), ("19-12-2026", "1010"), ("22-12-2026", "1005")])
    outcomes = run(client, paths)
    assert client.calls[-2] == ("X.D", date(2025, 1, 1))
    assert outcomes[0].window_start == "2025-01-01"
    usd = read_series("usd", paths[0])
    assert list(usd) == [800.0, 951.0, 1010.0, 1005.0]


def test_a_new_code_for_a_key_replaces_its_history(paths):
    series_root, store = paths
    client = FakeClient({"X.D": payload("X.D", [("02-01-2020", "800"), ("19-12-2026", "1010")]),
                         "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths)
    registry = REGISTRY.copy()
    registry.loc[registry["key"] == "usd", "bde_code"] = "Z.D"
    new = FakeClient({"Z.D": payload("Z.D", [("21-12-2026", "4.75"), ("22-12-2026", "4.5")]),
                      "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    pull_registry(new, store, registry, series_root=series_root, catalog_frequency={**FREQ, "Z.D": "DAILY"}, today=TODAY)
    assert new.calls[0] == ("Z.D", None)  # the stored file was another series: full history, no window
    assert list(read_series("usd", series_root)) == [4.75, 4.5]  # nothing of the old series is kept
    assert read_meta(series_root).loc["usd", "code"] == "Z.D"


def test_full_runs_ignore_the_window(paths):
    client = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1")]), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths)
    run(client, paths, full=True)
    assert client.calls[-2] == ("X.D", None)


def test_refused_window_falls_back_to_full_history(paths):
    client = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1")]), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    run(client, paths)
    client.refuse_windows = True
    client.responses["X.D"] = payload("X.D", [("22-12-2026", "1"), ("23-12-2026", "2")])
    outcomes = run(client, paths)
    assert outcomes[0].status == "saved"
    assert outcomes[0].message == "window refused, pulled in full"


def test_one_failed_series_does_not_stop_the_others(paths):
    client = FakeClient({"X.D": SeriesNotFound("gone (synthetic)"), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    outcomes = run(client, paths)
    assert [o.status for o in outcomes] == ["error", "saved"]
    assert "gone" in outcomes[0].message


def test_rejected_token_stops_the_run(paths):
    client = FakeClient({"X.D": InvalidCredentials("rejected (synthetic)"), "Y.M": payload("Y.M", [])})
    with pytest.raises(InvalidCredentials):
        run(client, paths)


def test_keys_must_be_bde_rows(paths):
    with pytest.raises(ValueError):
        run(FakeClient({}), paths, keys=["web"])


def test_run_log_lists_every_series(paths, tmp_path):
    client = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1")]), "Y.M": payload("Y.M", [("01-11-2026", "0.6")])})
    outcomes = run(client, paths)
    log = write_run_log(outcomes, paths[1], datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    frame = pd.read_csv(log)
    assert list(frame["key"]) == ["usd", "cpi"]
    assert log.parent.name == "_runs"


def test_merge_window_keeps_older_history():
    idx = pd.to_datetime(["2020-01-02", "2025-01-03"])
    existing = pd.Series([800.0, 950.0], index=idx)
    pulled = pd.Series([951.0], index=pd.to_datetime(["2025-01-03"]))
    merged = merge_window(existing, pulled, date(2025, 1, 1))
    assert list(merged) == [800.0, 951.0]


def test_digest_ignores_key_order():
    assert payload_digest({"a": 1, "b": [1, 2]}) == payload_digest({"b": [1, 2], "a": 1})


def test_last_seen_marks_when_the_latest_observation_arrives():
    from chilelatido.pull import last_seen

    now = "2026-12-24T12:17:00+00:00"
    # First pull of a series: published before the archive began, so unknown.
    assert last_seen("", "", "2026-11-01", now) == ""
    # A new observation: this pull's time.
    assert last_seen("2026-10-01", "", "2026-11-01", now) == now
    # Same last date (a revision): keep the earlier time.
    assert last_seen("2026-11-01", "2026-12-08T00:17:00+00:00", "2026-11-01", now) == "2026-12-08T00:17:00+00:00"
    # The last observation was withdrawn: unknown again.
    assert last_seen("2026-11-01", "2026-12-08T00:17:00+00:00", "2026-10-01", now) == ""


def test_new_observations_are_logged_with_the_check_before_them(paths):
    from chilelatido.tidy import read_arrivals

    series_root, _ = paths
    first = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1005.62")]), "Y.M": payload("Y.M", [("01-10-2026", "0.6")])})
    run(first, paths, clock=lambda: datetime(2026, 12, 24, 13, 26, tzinfo=timezone.utc))
    assert read_arrivals(series_root).empty  # a first pull is history, not an arrival
    later = FakeClient({"X.D": payload("X.D", [("22-12-2026", "1005.62")]),
                        "Y.M": payload("Y.M", [("01-10-2026", "0.6"), ("01-11-2026", "-4.3")])})
    run(later, paths, clock=lambda: datetime(2026, 12, 24, 22, 47, tzinfo=timezone.utc))
    log = read_arrivals(series_root)
    assert log.to_dict("records") == [{"key": "cpi", "period": "2026-11-01", "seen_at": "2026-12-24T22:47:00+00:00",
                                       "not_seen_at": "2026-12-24T13:26:00+00:00"}]
