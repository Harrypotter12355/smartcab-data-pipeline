"""Fare rules (same numbers the trip simulator uses)."""
BASE_FARE = {"mini": 40, "sedan": 60, "suv": 90}   # rupees
PER_KM = {"mini": 11, "sedan": 14, "suv": 19}      # rupees per km


def calculate_fare(vehicle_type, km):
    return round(BASE_FARE[vehicle_type] + PER_KM[vehicle_type] * km, 2)
