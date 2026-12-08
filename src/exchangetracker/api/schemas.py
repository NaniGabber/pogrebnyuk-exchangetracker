from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from exchangetracker.domain.models import ExchangeRate


class ExchangeRateCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    asset: str = Field(min_length=1, max_length=50)
    asset_type: str = Field(min_length=1, max_length=30)
    rate: float | None = Field(default=None, gt=0, le=1_000_000)
    date: date

    def to_domain(self) -> ExchangeRate:
        return ExchangeRate(
            asset=self.asset,
            asset_type=self.asset_type,
            rate=self.rate,
            date=self.date.isoformat(),
        )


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


class AssetCountOut(BaseModel):
    asset: str
    count: int


class ExchangeRateStatsOut(BaseModel):
    count: int
    average_rate: float
    top_assets: list[AssetCountOut]
