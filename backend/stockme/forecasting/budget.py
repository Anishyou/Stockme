import asyncio
from decimal import ROUND_UP, Decimal

from stockme.chat.phrases import exact
from stockme.forecasting.plan import RunStopped

SMALLEST = Decimal("0.00000001")


def usd(amount: Decimal) -> Decimal:
    """Rounded up to what the database stores, so that both add up to the same total."""
    return amount.quantize(SMALLEST, ROUND_UP)


class Budget:
    """Money for one run or look back. It is set aside before a call and settled after it.

    Nothing here awaits between looking and booking, so parallel calls cannot
    both take the last dollar.
    """

    def __init__(self, limit: Decimal, what: str = "run") -> None:
        self.limit = limit
        self.what = what
        self.spent = Decimal(0)
        self.held = Decimal(0)
        self._settled = asyncio.Event()

    async def reserve(self, amount: Decimal) -> None:
        """Waits while other calls hold money that they may give back."""
        while self.spent + self.held + amount > self.limit:
            if self.spent + amount > self.limit:
                raise RunStopped(
                    f"The limit of {exact(self.limit)} for this {self.what} is reached: "
                    f"{exact(self.spent)} is spent and the next call could cost up to "
                    f"{exact(amount)}"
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
                f"{exact(self.spent)} is spent, more than the limit of {exact(self.limit)}, "
                "because a call cost more than the listed prices allow"
            )
