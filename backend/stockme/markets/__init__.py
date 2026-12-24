"""What an outside market thinks of the same question, saved once a forecast is locked.

polymarket.py  asks Polymarket, and finds the market with the same earnings question
close_markets.py  the same for questions about a closing price
answers.py     what Polymarket sends
prices.py      saves its price beside the forecast
models.py      the table

Agents must never see any of this. Nothing in stockme/forecasting may import it.
"""

from stockme.markets.models import MarketPrice, MarketStatus
from stockme.markets.polymarket import Polymarket
from stockme.markets.prices import PriceSaver, is_thin

__all__ = ["MarketPrice", "MarketStatus", "Polymarket", "PriceSaver", "is_thin"]
