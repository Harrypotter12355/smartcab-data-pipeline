"""Request shapes for the web platform."""
from typing import Optional

from pydantic import BaseModel, Field

from app.models import VehicleType


class RegisterRequest(BaseModel):
    role: str = Field(pattern="^(customer|driver)$")
    name: str = Field(min_length=2, max_length=100)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=20)
    vehicle_type: Optional[VehicleType] = None      # drivers only
    plate_number: Optional[str] = Field(default=None, max_length=20)   # drivers only


class LoginRequest(BaseModel):
    username: str
    password: str


class RideRequest(BaseModel):
    pickup_address: str = Field(min_length=3, max_length=200)
    pickup_lat: float = Field(ge=-90, le=90)
    pickup_lng: float = Field(ge=-180, le=180)
    destination_address: str = Field(min_length=3, max_length=200)
    dest_lat: float = Field(ge=-90, le=90)
    dest_lng: float = Field(ge=-180, le=180)
    vehicle_type: VehicleType


class StatusRequest(BaseModel):
    online: bool


class LocationRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
