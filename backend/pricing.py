from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

PAISE = Decimal("0.01")


def money(value):
    return Decimal(str(value)).quantize(PAISE, rounding=ROUND_HALF_UP)


def fare_breakdown(rule, distance_km):
    try:
        distance = Decimal(str(distance_km))
        if not distance.is_finite() or distance < 0 or distance > 100000:
            raise ValueError("Invalid route distance")
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid route distance") from None
    included = Decimal(str(rule.included_km))
    rate = money(rule.per_km)
    base = money(rule.base_fare)
    additional = max(Decimal(0), distance - included)
    surcharge = money(additional * rate)
    return {
        "pricing_version": rule.pricing_version,
        "distance_km": float(distance),
        "included_km": float(included),
        "additional_km": float(additional),
        "base_fare": float(base),
        "per_km": float(rate),
        "distance_fare": float(surcharge),
        "total": float(base + surcharge),
    }
