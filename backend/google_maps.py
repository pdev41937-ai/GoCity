import math
import os
from urllib.parse import quote

from fastapi import HTTPException


def maps_key():
    key = os.getenv("GOOGLE_MAPS_SERVER_KEY")
    if not key or os.getenv("GOOGLE_MAPS_APPROVED_FOR_BOOKING") != "1":
        raise HTTPException(status_code=503, detail="Google Maps routing is unavailable")
    return key


def coordinate_pair(address):
    try:
        lat, lon = map(float, address.split(","))
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(status_code=422, detail="Invalid pickup or destination coordinates")
    return [lon, lat]


def google_route(client, key, pickup, dropoff):
    def geocode(address):
        coordinates = coordinate_pair(address)
        if coordinates is not None:
            return coordinates
        response = client.get("https://geocode.googleapis.com/v4/geocode/address/" + quote(address, safe=""),
            params={"regionCode": "in"}, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "results.location"})
        response.raise_for_status()
        rows = response.json().get("results", [])
        if not rows:
            raise HTTPException(status_code=422, detail="Address could not be found. Try a landmark or pick a point on the map.")
        point = rows[0]["location"]
        lon, lat = point["longitude"], point["latitude"]
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Invalid geocoded coordinates")
        return [lon, lat]

    def waypoint(coordinates):
        lon, lat = coordinates
        return {"location": {"latLng": {"latitude": lat, "longitude": lon}}}

    origin, destination = geocode(pickup), geocode(dropoff)
    response = client.post("https://routes.googleapis.com/directions/v2:computeRoutes",
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "routes.distanceMeters,routes.duration"},
        json={"origin": waypoint(origin), "destination": waypoint(destination), "travelMode": "DRIVE"})
    response.raise_for_status()
    routes = response.json().get("routes", [])
    if not routes:
        raise HTTPException(status_code=502, detail="The routing provider could not calculate a route")
    meters = routes[0].get("distanceMeters", 0) if origin == destination else routes[0]["distanceMeters"]
    seconds = float(routes[0]["duration"].removesuffix("s"))
    if type(meters) is not int or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Invalid Google Maps route")
    return {"provider": "Google Maps", "pickup": pickup, "dropoff": dropoff, "distance_km": meters / 1000,
        "duration_minutes": max(1, round(seconds / 60)), "pickup_coordinates": origin, "dropoff_coordinates": destination}
