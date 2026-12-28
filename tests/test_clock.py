from datetime import datetime
from zoneinfo import ZoneInfo

from backend import clock


def test_clock():
    ist = ZoneInfo("Asia/Kolkata")
    assert clock.utcnow().tzinfo is None
    assert clock.to_utc(datetime(2026, 12, 28, 9, 0, tzinfo=ist)) == datetime(2026, 12, 28, 3, 30)
    assert clock.aware(datetime(2026, 12, 28, 3, 30)).isoformat() == "2026-12-28T03:30:00+00:00"
    assert clock.aware(None) is None
