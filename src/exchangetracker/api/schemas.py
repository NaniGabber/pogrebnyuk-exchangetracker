from pydantic import BaseModel, ConfigDict

from exchangetracker.domain.models import ExchangeRate


class ExchangeRateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    asset: str
    asset_type: str
    rate: float | None = None
    date: str

    @classmethod
    def of(
        cls,
        record: ExchangeRate,
    ) -> "ExchangeRateOut":
        return cls.model_validate(record)
