import datetime as dt

DAY_STARTS = 4  # a learning day turns at 4 am local time, so late nights count as one day


class Clock:
    """Times are aware and in UTC; the local zone matters only to where a learning day begins."""

    def now(self) -> dt.datetime:
        return dt.datetime.now(dt.timezone.utc)

    def zone(self) -> dt.tzinfo:
        return dt.datetime.now().astimezone().tzinfo

    def day(self, at: dt.datetime | None = None) -> dt.date:
        local = (at or self.now()).astimezone(self.zone())
        return (local - dt.timedelta(hours=DAY_STARTS)).date()

    def start(self, day: dt.date | None = None) -> dt.datetime:
        local = dt.datetime.combine(day or self.day(), dt.time(DAY_STARTS), self.zone())
        return local.astimezone(dt.timezone.utc)

    def bounds(self, at: dt.datetime | None = None) -> tuple[dt.datetime, dt.datetime]:
        day = self.day(at)
        return self.start(day), self.start(day + dt.timedelta(days=1))


class FixedClock(Clock):
    def __init__(self, at: dt.datetime, zone: dt.tzinfo = dt.timezone.utc):
        self.at, self._zone = at.astimezone(dt.timezone.utc), zone

    def now(self):
        return self.at

    def zone(self):
        return self._zone

    def advance(self, **delta):
        self.at += dt.timedelta(**delta)
