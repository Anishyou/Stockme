"""Which companies can be asked about right now, for all of them in one look."""

from datetime import datetime

from sqlalchemy import ColumnElement, and_, exists, false, or_

from stockme.closing_prices import DailyPrice
from stockme.models import Company
from stockme.questions.calendar import EXCHANGES
from stockme.questions.terms import CannotAsk, oldest_fresh


def has_current_close(now: datetime) -> ColumnElement[bool]:
    """Whether a close of a company is known that a question can start from. The same rules as
    in asking.py, where a question is worked out."""
    known = []
    for country, exchange in EXCHANGES.items():
        try:
            oldest = oldest_fresh(exchange, now)
        except CannotAsk:
            continue
        known.append(
            and_(
                Company.country == country,
                exists().where(
                    DailyPrice.company_id == Company.id,
                    DailyPrice.trading_day >= oldest,
                    DailyPrice.currency == exchange.currency,
                ),
            )
        )
    return or_(false(), *known)
