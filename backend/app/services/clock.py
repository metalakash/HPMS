"""Today's date for business rules (overdue, upcoming), in one place so tests can hold it still.

Call these through the module (``clock.today()``), not by importing the functions, so a test that replaces
them is seen everywhere.
"""

from datetime import date, datetime, timezone


def today() -> date:
    """The server's local date."""
    return date.today()


def utc_today() -> date:
    """The date in UTC."""
    return datetime.now(timezone.utc).date()
