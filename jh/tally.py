"""How much each stage did each day, in the `tallies` table: found, new, read, judged. The doctor compares days with it and
the app shows it."""

from datetime import timedelta

from jh.timeutil import iso


def add(conn, now, **counts):
    """add(conn, now, read=1) or add(conn, now, **{"found:naukri": 20}). Zeros are left out."""
    day = iso(now)[:10]
    for stage, count in counts.items():
        if count:
            conn.execute("INSERT INTO tallies VALUES (?, ?, ?) ON CONFLICT (day, stage) DO UPDATE SET count = count + excluded.count", (day, stage, count))


def total(conn, stage, now, days):
    """The stage's sum over the last `days` days, today included; `found:` sums every board."""
    since = iso(now - timedelta(days=days - 1))[:10]
    match, value = ("stage LIKE ?", stage + "%") if stage.endswith(":") else ("stage = ?", stage)
    return conn.execute(f"SELECT COALESCE(SUM(count), 0) FROM tallies WHERE {match} AND day >= ?", (value, since)).fetchone()[0]
