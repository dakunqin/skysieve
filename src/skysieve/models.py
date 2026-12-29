from datetime import datetime
from typing import List
from pydantic import BaseModel, Field


class FlightSegment(BaseModel):
    source: str = "google_flights"
    airline: str
    flight_no: str
    origin: str
    destination: str
    depart_time: datetime
    arrive_time: datetime
    duration_minutes: int | None = None
    stops: int = 0
    price: float = Field(gt=0, allow_inf_nan=False)
    currency: str = "USD"
    baggage_included: bool = False
    booking_url: str = ""


class ItineraryOption(BaseModel):
    segments: List[FlightSegment]
    total_price: float
    currency: str = "USD"
    total_duration_minutes: int
    is_self_transfer: bool = False
    warnings: List[str] = Field(default_factory=list)

    @property
    def route_summary(self) -> str:
        codes = [self.segments[0].origin] + [s.destination for s in self.segments]
        return " -> ".join(codes)


class RoundTripOption(BaseModel):
    outbound: ItineraryOption
    inbound: ItineraryOption
    total_price: float
    currency: str = "USD"
    stay_days: int
    is_open_jaw: bool = False
    warnings: List[str] = Field(default_factory=list)

    @property
    def summary(self) -> str:
        return f"[去] {self.outbound.route_summary}  ||  [返] {self.inbound.route_summary}"
