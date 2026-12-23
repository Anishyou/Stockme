import asyncio
from decimal import ROUND_UP, Decimal

from stockme.forecasting.plan import RunStopped

SMALLEST = Decimal("0.00000001")


def usd(amount: Decimal) -> Decimal:
    """Rounded up to what the database stores, so that both add up to the same total."""
    return amount.quantize(SMALLEST, ROUND_UP)


class Budget:
    """Money for one run. It is set aside before a call and settled after it.

    Nothing here awaits between looking and booking, so parallel calls cannot
    both take the last dollar.
    """

    def __init__(self, limit: Decimal) -> None:
        self.limit = limit
        self.spent = Decimal(0)
        self.held = Decimal(0)
        self._settled = asyncio.Event()

    async def reserve(self, amount: Decimal) -> None:
        """Waits while other calls hold money that they may give back."""
        while self.spent + self.held + amount > self.limit:
            if self.spent + amount > self.limit:
                raise RunStopped(
                    f"The budget of ${self.limit:.4f} is reached: ${self.spent:.4f} is spent "
                    f"and the next call could cost up to ${amount:.4f}"
                )
            await self._settled.wait()
        self.held += amount

    def settle(self, reserved: Decimal, cost: Decimal) -> None:
        self.held -= reserved
        self.spent += cost
        self._settled.set()
        self._settled = asyncio.Event()

    def check(self) -> None:
        """A call can still cost more than its provider promised. Then nothing counts any more."""
        if self.spent > self.limit:
            raise RunStopped(
                f"${self.spent:.4f} is spent, more than the budget of ${self.limit:.4f}, because "
                "a call cost more than the listed prices allow"
            )
