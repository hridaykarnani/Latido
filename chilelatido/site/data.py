"""Data access for the site: tidy series, their frequencies, INE outputs, the calendar and release dates."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from chilelatido.calendar import COLUMNS, read_calendar
from chilelatido.releases import Releases
from chilelatido.site.fmt import DASH, F
from chilelatido.tidy import read_checked, read_meta, read_series

ROOT = Path(__file__).resolve().parents[2]


class Released(str):
    """A release date as shown in a table (a date, 'daily' or a dash) that keeps the date it shows."""

    date = None

    def __new__(cls, text: str, day=None):
        obj = super().__new__(cls, text)
        obj.date = day
        return obj


# Daily prices the Banco Central dates by the day they apply in its table of indicators, the business day after the
# market's: the site shows none dated after its own day (Santiago's), as the masthead does with the UF.
DATED_AHEAD = {"copper_lme", "gold"}


class Data:
    """Reads tidy series and their frequencies; caches each file once. ``today`` (Santiago's date when the site is
    built) drops the DATED_AHEAD prices dated after it."""

    def __init__(self, root: str | Path, calendar_path: str | Path | None = None, today=None):
        self.root = Path(root)
        self.meta = read_meta(self.root)
        self.calendar = read_calendar(calendar_path) if calendar_path else pd.DataFrame(columns=COLUMNS)
        self.releases = Releases(self.calendar, self.meta)
        self.today = pd.Timestamp(today) if today is not None else None
        self._cache: dict[str, pd.Series | None] = {}

    def __call__(self, key: str) -> pd.Series | None:
        if key not in self._cache:
            series = read_series(key, self.root)
            if series is not None and key in DATED_AHEAD and self.today is not None:
                series = series[series.index <= self.today]
            self._cache[key] = series if series is not None and len(series) else None
        return self._cache[key]

    def freq(self, key: str) -> str:
        return self.meta.loc[key, "frequency"] if key in self.meta.index else ""

    def as_of(self) -> str:
        """When a BDE series last changed (ISO, UTC), or ""."""
        if self.meta.empty or "changed_at" not in self.meta:
            return ""
        stamps = [s for s in self.meta["changed_at"] if s]
        return max(stamps) if stamps else ""

    def checked_at(self) -> str:
        """When a full pull last checked every BDE series, changed or not (ISO, UTC), or ""."""
        return read_checked(self.root)

    def current_as_of(self) -> str:
        """The later of the last change and the last check: how current the page's data are."""
        stamps = [pd.Timestamp(s) for s in (self.as_of(), self.checked_at()) if s]
        return max(stamps).isoformat() if stamps else ""

    def ine(self, name: str) -> pd.DataFrame | None:
        """A CSV from data/ine/ (beside data/series/), or None."""
        path = self.root.parent / "ine" / f"{name}.csv"
        return pd.read_csv(path) if path.exists() else None

    def ene(self, name: str) -> pd.DataFrame | None:
        """One of INE's ENE tables (data/ine/ene_<name>.csv: underutilization, informality), indexed by the
        last month of each moving quarter, or None."""
        key = f"_ene_{name}"
        if key not in self._cache:
            path = self.root.parent / "ine" / f"ene_{name}.csv"
            frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index() if path.exists() else None
            self._cache[key] = frame if frame is not None and not frame.empty else None
        return self._cache[key]

    def ipsa_daily(self) -> pd.Series | None:
        """The IPSA day by day: the official closes the build read from the Santiago exchange's daily bulletins
        (data/licensed/, not committed; chilelatido.bolsa), else the estimate from the CMF's index-fund values scaled to
        the Banco Central's monthly averages (data/cmf/ipsa_fund.csv), else None. See ipsa_source(). A closes file
        from an earlier source (findic.cl, Yahoo) is ignored."""
        if "_ipsa_daily" not in self._cache:
            from chilelatido.bolsa import SOURCE
            from chilelatido.cmf import scale_to_monthly
            from chilelatido.markets import read_closes, read_meta

            path = self.root.parent / "licensed" / "ipsa_daily.csv"
            series, source = (read_closes(path), "bolsa") if read_meta(path).get("source") == SOURCE else (None, None)
            if series is None:
                fund = read_closes(self.root.parent / "cmf" / "ipsa_fund.csv", column="value")
                monthly = self("ipsa")
                estimate = scale_to_monthly(fund, monthly)[0] if fund is not None and monthly is not None else None
                series, source = (estimate, "cmf") if estimate is not None and len(estimate) > 1 else (None, None)
            self._cache["_ipsa_daily"], self._ipsa_source = series, source
        return self._cache["_ipsa_daily"]

    def ipsa_source(self) -> str | None:
        """Where ipsa_daily() comes from: "bolsa" (the exchange's closes), "cmf" (the estimate) or None."""
        self.ipsa_daily()
        return self._ipsa_source

    def ipsa_history(self) -> pd.Series | None:
        """ipsa_daily() with the Banco Central's monthly averages before its first day (dated on the 1st), for a long
        chart of levels: the exchange's bulletins reach back to December 2020, the monthly series to 1990."""
        daily, monthly = self.ipsa_daily(), self("ipsa")
        if daily is None or monthly is None:
            return daily
        first = daily.index[0]
        before = monthly[monthly.index < pd.Timestamp(first.year, first.month, 1)]
        return pd.concat([before, daily]).sort_index() if len(before) else daily

    def licensed(self, name: str, source: str) -> pd.Series | None:
        """Licensed market closes the site workflow keeps in data/licensed/<name>.csv (never committed), when the JSON
        beside them names ``source`` (chilelatido.globalmarkets.SOURCES)."""
        key = f"_licensed_{name}"
        if key not in self._cache:
            from chilelatido.markets import read_closes, read_meta

            path = self.root.parent / "licensed" / f"{name}.csv"
            self._cache[key] = read_closes(path) if read_meta(path).get("source") == source else None
        return self._cache[key]

    def fred(self, name: str) -> pd.Series | None:
        """A public-domain Federal Reserve series from FRED (data/fred/<name>.csv: date, value)."""
        key = f"_fred_{name}"
        if key not in self._cache:
            from chilelatido.markets import read_closes

            self._cache[key] = read_closes(self.root.parent / "fred" / f"{name}.csv", column="value")
        return self._cache[key]

    def global_series(self, name: str, column: str) -> pd.Series | None:
        """A column of a public world-markets file the morning pull writes to data/global/<name>.csv
        (chilelatido.globalmarkets: the Federal Reserve Board's excess bond premium, the OFR's stress index)."""
        key = f"_global_{name}"
        if key not in self._cache:
            path = self.root.parent / "global" / f"{name}.csv"
            frame = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index() if path.exists() else None
            self._cache[key] = frame if frame is not None and not frame.empty else None
        frame = self._cache[key]
        if frame is None or column not in frame:
            return None
        s = pd.to_numeric(frame[column], errors="coerce").dropna()
        return s if len(s) else None

    def imf_fci(self) -> pd.Series | None:
        """The IMF's financial conditions index for Chile (data/imf/fci_chile.csv: date, fci), from the April 2017
        GFSR's Figure 3.2 (chilelatido.imf.parse_gfsr_fci), monthly from January 1999 to June 2016, standard deviations,
        higher is tighter. Read only when data/imf/fci_source.json names that figure."""
        if "_imf_fci" not in self._cache:
            import json

            from chilelatido.imf import GFSR_FCI_NAME

            folder = self.root.parent / "imf"
            path, meta = folder / "fci_chile.csv", folder / "fci_source.json"
            out = None
            if path.exists() and meta.exists() and json.loads(meta.read_text()).get("source") == GFSR_FCI_NAME:
                frame = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
                s = pd.to_numeric(frame.get("fci"), errors="coerce").dropna() if "fci" in frame else None
                out = s if s is not None and len(s) else None
            self._cache["_imf_fci"] = out
        return self._cache["_imf_fci"]

    def us_yield(self, name: str) -> pd.Series | None:
        """A Treasury yield from FRED (``dgs2``, ``dgs5``, ``dgs10``) with the days FRED does not have yet from Treasury's daily
        par yield curve (data/treasury/par_yields.csv, chilelatido.treasury): the same yields, posted the same afternoon
        instead of the next business day."""
        key = f"_us_yield_{name}"
        if key not in self._cache:
            from chilelatido import treasury

            par = treasury.read(self.root.parent / "treasury" / "par_yields.csv")
            self._cache[key] = treasury.extend(self.fred(name), par, treasury.FRED_TENOR[name])
        return self._cache[key]

    def broad_dollar(self) -> pd.Series | None:
        """The Fed's broad dollar index (FRED DTWEXBGS, published weekly) carried day by day past its last release with
        the Banco Central's parities and the Fed's weights (chilelatido.dollar). ``broad_dollar_fed_end`` says where
        the Fed's own values end."""
        if "_broad_dollar" not in self._cache:
            from chilelatido import dollar

            w = dollar.weights()
            parities = {k: dollar.market_days(self(k)) for k in w.index}
            self._cache["_broad_dollar"] = dollar.extend(self.fred("dtwexbgs"), parities, w)
        return self._cache["_broad_dollar"]

    def broad_dollar_fed_end(self):
        fed = self.fred("dtwexbgs")
        return None if fed is None or fed.dropna().empty else fed.dropna().index[-1]

    def copper(self) -> pd.Series | None:
        """Copper in US$ a pound by trading day: the LME's official cash price from Cochilco (data/cochilco/copper.csv,
        chilelatido.cochilco, out each day at about 10:30 in Santiago), and before its first day the Banco Central's
        daily reference price (``copper_lme``)."""
        if "_copper" not in self._cache:
            from chilelatido import cochilco

            lme = cochilco.cash_usd_lb(cochilco.read(self.root.parent / "cochilco" / "copper.csv"))
            bcch = self("copper_lme")
            if lme is None or lme.empty:
                series = bcch
            elif bcch is None:
                series = lme
            else:
                series = pd.concat([bcch[bcch.index < lme.index[0]], lme]).sort_index()
            self._cache["_copper"] = series
        return self._cache["_copper"]

    def copper_from_cochilco(self):
        """The first day of Cochilco's prices in ``copper()``, or None when the site shows only the Banco Central's."""
        from chilelatido import cochilco

        lme = cochilco.cash_usd_lb(cochilco.read(self.root.parent / "cochilco" / "copper.csv"))
        return None if lme is None or lme.empty else lme.index[0]

    def embig(self) -> pd.DataFrame | None:
        """EMBIG sovereign spreads in basis points (data/bcrp/embig.csv): one column per country or group, by day."""
        path = self.root.parent / "bcrp" / "embig.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
        return frame if not frame.empty else None

    def rpm(self) -> pd.DataFrame | None:
        """The Banco Central's monetary policy statements (data/bcch/rpm.csv, chilelatido.rpm): one row per meeting with
        its date, decision, vote and tone."""
        path = self.root.parent / "bcch" / "rpm.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
        return frame if not frame.empty else None

    def rpm_phrases(self) -> pd.DataFrame | None:
        """Every scored word of the statements and minutes as the words it was read from (data/bcch/rpm_phrases.csv):
        date, source (statement or minutes), sign and phrase, in the order of the text."""
        path = self.root.parent / "bcch" / "rpm_phrases.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["date"], dtype={"phrase": str})
        return frame if not frame.empty else None

    def sp(self) -> pd.DataFrame | None:
        """Formal jobs (data/sp/contributors.csv): total and by contract type, indexed by month."""
        path = self.root.parent / "sp" / "contributors.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
        return frame if not frame.empty else None

    def sp_claims(self) -> pd.Series | None:
        """Accepted unemployment-insurance claims per month (data/sp/claims.csv)."""
        path = self.root.parent / "sp" / "claims.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
        return frame["claims"] if not frame.empty else None

    def sp_trigger(self) -> pd.DataFrame | None:
        """The extra-payments trigger by quarter (data/sp/extra_payments_trigger.csv)."""
        path = self.root.parent / "sp" / "extra_payments_trigger.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
        return frame if not frame.empty else None

    def sp_seen(self, f: F, when) -> str:
        """When the latest SP month first appeared in a pull (Santiago date), or a dash."""
        import json

        path = self.root.parent / "sp" / "source.json"
        if when is None or not path.exists():
            return Released(DASH)
        state = json.loads(path.read_text())
        if state.get("last_month") != pd.Timestamp(when).strftime("%Y-%m") or not state.get("last_month_seen_at"):
            return Released(DASH)
        stamp = pd.Timestamp(state["last_month_seen_at"])
        stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp
        day = stamp.tz_convert("America/Santiago").date()
        return Released(f.short_day(day), day)

    def dipres_seen(self, f: F, year: int | None) -> str:
        """When Dipres's structural balance for ``year`` first appeared in a pull (Santiago date), or a dash: unknown
        for the year the first pull found, which was published before it (data/dipres/source.json)."""
        import json

        path = self.root.parent / "dipres" / "source.json"
        if year is None or not path.exists():
            return Released(DASH)
        state = json.loads(path.read_text())
        if state.get("last_year") != int(year) or not state.get("last_year_seen_at"):
            return Released(DASH)
        stamp = pd.Timestamp(state["last_year_seen_at"])
        stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp
        day = stamp.tz_convert("America/Santiago").date()
        return Released(f.short_day(day), day)

    def released(self, f: F, key: str, when) -> str:
        """When the figure for ``when`` was released: a date, 'daily', or a dash."""
        if when is None:
            return Released(DASH)
        day, how = self.releases.lookup(key, pd.Timestamp(when), self.freq(key) or "MONTHLY")
        if how == "daily":
            return Released(f.t("a diario", "daily"))
        return Released(f.short_day(day), day) if day is not None else Released(DASH)
