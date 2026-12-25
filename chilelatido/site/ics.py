"""An iCalendar file (RFC 5545) of the upcoming releases that update Latido, so readers can subscribe.

Releases with a time (INE's own, 8:30 for the Banco Central's statistics, 18:00 and 9:00 for its policy meetings and
reports) become one-hour events in America/Santiago; a release without one is an all-day event. Names stay in Spanish,
as on the page.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import pandas as pd

from chilelatido.calendar import read_calendar
from chilelatido.site.fmt import SITE
from chilelatido.site.home import is_key, release_page


def _escape(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after a space (RFC 5545, 3.1)."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, current = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(current) + len(b) > (75 if not parts else 74):
            parts.append(current.decode("utf-8"))
            current = b""
        current += b
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def calendar_ics(calendar_path, today, days: int = 120, now: datetime | None = None, site: str = SITE) -> str:
    """The site's releases from ``today`` for ``days`` days as an iCalendar document."""
    now = now or datetime.now(timezone.utc)
    cal = read_calendar(calendar_path)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Latido//Calendario//ES", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:Latido: publicaciones", "X-WR-TIMEZONE:America/Santiago",
             "BEGIN:VTIMEZONE", "TZID:America/Santiago", "BEGIN:STANDARD", "DTSTART:19700405T000000",
             "TZOFFSETFROM:-0300", "TZOFFSETTO:-0400", "RRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU", "END:STANDARD",
             "BEGIN:DAYLIGHT", "DTSTART:19700906T000000", "TZOFFSETFROM:-0400", "TZOFFSETTO:-0300",
             "RRULE:FREQ=YEARLY;BYMONTH=9;BYDAY=1SU", "END:DAYLIGHT", "END:VTIMEZONE"]
    if not cal.empty:
        when = pd.to_datetime(cal["date"], errors="coerce")
        start, end = pd.Timestamp(today), pd.Timestamp(today) + pd.Timedelta(days=days)
        picked = cal[(when >= start) & (when <= end)]
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        for _, row in picked.iterrows():
            release = str(row["release"])
            if not is_key(release):
                continue
            day = pd.Timestamp(row["date"])
            uid = hashlib.sha1(f"{row['date']}|{row['source']}|{release}".encode("utf-8")).hexdigest()[:20]
            page = release_page(release)
            event = ["BEGIN:VEVENT", f"UID:{uid}@chilelatido", f"DTSTAMP:{stamp}"]
            time = str(row.get("time") or "").strip()
            if time and time.lower() != "nan" and ":" in time:
                hour, minute = (int(x) for x in time.split(":")[:2])
                begin = day + pd.Timedelta(hours=hour, minutes=minute)
                event += [f"DTSTART;TZID=America/Santiago:{begin:%Y%m%dT%H%M%S}",
                          f"DTEND;TZID=America/Santiago:{(begin + timedelta(hours=1)):%Y%m%dT%H%M%S}"]
            else:
                event += [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{(day + timedelta(days=1)):%Y%m%d}",
                          "TRANSP:TRANSPARENT"]
            event += [f"SUMMARY:{_escape(release)}", f"DESCRIPTION:{_escape(str(row['source']) + ' · ' + site + (page + '/' if page else ''))}",
                      f"URL:{site}{page + '/' if page else ''}", "END:VEVENT"]
            lines += event
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
