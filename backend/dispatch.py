from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from os import getenv

RIDE_CATEGORIES = {"Bike Taxi", "Auto Rickshaw", "Mini Car", "Sedan", "SUV", "Premium Car"}
DELIVERY_LIMITS = {
    "Bike Courier": (10, 45), "Small Parcel": (15, 60), "Auto Cargo": (250, 150),
    "Mini Tempo": (750, 230), "Pickup Truck": (1500, 300),
    "Large Tempo": (4000, 550), "Truck": (12000, 1200),
}
SEARCHING = ("requested", "matching")
ASSIGNED = ("accepted", "arriving", "arrived", "in_progress", "package_picked_up", "out_for_delivery")


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def search_age(booking):
    return (utc_now() - (booking.scheduled_at or booking.created_at)).total_seconds()


def search_duration():
    return int(getenv("MATCH_TIMEOUT_SECONDS", "180"))


def pickup_distance(booking, driver):
    pickup = (booking.route or {}).get("pickup_coordinates")
    if not pickup or driver.latitude is None or driver.longitude is None:
        return None
    lon, lat, target_lon, target_lat = map(radians, (driver.longitude, driver.latitude, *pickup))
    angle = sin((target_lat - lat) / 2) ** 2 + cos(lat) * cos(target_lat) * sin((target_lon - lon) / 2) ** 2
    return 12742 * asin(min(1, sqrt(angle)))


def location_fresh(driver):
    return driver.location_updated_at and (utc_now() - driver.location_updated_at).total_seconds() <= 120


def eligible(booking, driver):
    age = search_age(booking)
    if (driver.document_status != "approved" or not driver.is_online or not location_fresh(driver)
        or driver.role not in {booking.service, "both"} or driver.vehicle_category != booking.option_name
        or not 0 <= age < search_duration()):
        return False
    distance = pickup_distance(booking, driver)
    radius = float(getenv("MATCH_RADIUS_KM", "3"))
    return distance is not None and distance <= radius * (2 if age >= search_duration() / 2 else 1)
