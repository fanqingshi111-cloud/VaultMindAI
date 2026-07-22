from collections.abc import Callable
from datetime import datetime, timezone

from app.schemas import MarketOpportunity, MarketSnapshot


class MarketService:
    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def get_snapshot(self) -> MarketSnapshot:
        return MarketSnapshot(
            timestamp=self._clock(),
            opportunities=[
                MarketOpportunity(
                    name="Reserve preservation",
                    summary="Maintain the demo ETH reserve before any execution.",
                    confidence=1.0,
                ),
                MarketOpportunity(
                    name="Sepolia transfer demo",
                    summary="A small Sepolia ETH transfer can demonstrate the approved route.",
                    confidence=0.75,
                ),
            ],
        )
