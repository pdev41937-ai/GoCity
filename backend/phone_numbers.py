"""Phone validation and the identity used for legacy and international accounts."""
import re

import phonenumbers
from sqlalchemy import case, func, literal_column
from sqlalchemy.sql.elements import ColumnElement


def normalize_mobile(value: str) -> str:
    if not re.fullmatch(r"\+?[0-9][0-9 .()\-]{5,30}", value):
        raise ValueError("Enter a valid mobile number with its country calling code.")
    try:
        number = phonenumbers.parse(value, None if value.startswith("+") else "IN")
    except phonenumbers.NumberParseException:
        raise ValueError("Enter a valid mobile number with its country calling code.") from None
    allowed = (phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE)
    if not phonenumbers.is_valid_number(number) or phonenumbers.number_type(number) not in allowed:
        raise ValueError("Enter a valid mobile number with its country calling code.")
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def stored_phone_key(value: str) -> str:
    """Older account and challenge rows used Indian national numbers."""
    if value.startswith("+"):
        return value
    if len(value) == 10:
        return "+91" + value
    if len(value) == 12 and value.startswith("91"):
        return "+" + value
    return value


def phone_identity(column: ColumnElement[str]) -> ColumnElement[str]:
    return case(
        ((func.length(column) == literal_column("10")) & (func.substr(column, literal_column("1"), literal_column("1")) != literal_column("'+'")),
         literal_column("'+91'") + column),
        ((func.length(column) == literal_column("12")) & (func.substr(column, literal_column("1"), literal_column("2")) == literal_column("'91'")),
         literal_column("'+'") + column),
        else_=column,
    )
