from decimal import Decimal
from typing import Literal

from app.schemas import PortfolioState


class PortfolioService:
    def get_state(self, risk_profile: Literal["LOW", "MEDIUM", "HIGH"]) -> PortfolioState:
        return PortfolioState(
            vault_id="demo-vault",
            owner_label="VaultMind demo portfolio",
            base_asset="ETH",
            total_balance=Decimal("0.01"),
            available_balance=Decimal("0.008"),
            reserved_balance=Decimal("0.002"),
            risk_profile=risk_profile,
        )
