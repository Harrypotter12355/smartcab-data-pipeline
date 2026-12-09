"""Request validation (Pydantic)."""
from typing import Literal

from pydantic import BaseModel, Field

VehicleType = Literal["mini", "sedan", "suv"]


class BookingCreate(BaseModel):
    customer_id: int = Field(gt=0)
    pickup_address: str = Field(min_length=3, max_length=200)
    pickup_lat: float = Field(ge=-90, le=90)
    pickup_lng: float = Field(ge=-180, le=180)
    destination_address: str = Field(min_length=3, max_length=200)
    dest_lat: float = Field(ge=-90, le=90)
    dest_lng: float = Field(ge=-180, le=180)
    vehicle_type: VehicleType
