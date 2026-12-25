"""Pure fixture decoders; zero sockets, device requests, writes or real identity data."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import math
import struct


class InvalidTelemetry(ValueError):
    pass


@dataclass(frozen=True)
class ReadExpectation:
    transaction: int
    unit: int
    function: int
    words: int


def decode_read_reply(frame: bytes, expected: ReadExpectation) -> tuple:
    """Parse one complete Modbus TCP response (functions 03/04 only)."""
    if type(frame) is not bytes or len(frame) < 9 or len(frame) > 259:
        raise InvalidTelemetry("invalid frame size")
    if (expected.function not in (3, 4) or not 1 <= expected.words <= 125
            or not 0 <= expected.transaction <= 65535 or not 0 <= expected.unit <= 255):
        raise InvalidTelemetry("invalid read expectation")
    tx, protocol, length, unit, function, count = struct.unpack(">HHHBBB", frame[:9])
    if (tx != expected.transaction or protocol != 0 or unit != expected.unit
            or function != expected.function or length != len(frame) - 6
            or count != 2 * expected.words or len(frame) != 9 + count):
        raise InvalidTelemetry("reply does not match the outstanding read")
    return struct.unpack(">" + "H" * expected.words, frame[9:])


def u32(words):
    if len(words) != 2 or any(type(w) is not int or not 0 <= w <= 65535 for w in words):
        raise InvalidTelemetry("expected exactly two words")
    return (words[0] << 16) | words[1]


def sma_u32(words):
    """SMA generic U32 wire decoding; X25 register identity not validated."""
    raw = u32(words)
    return None if raw == 0xFFFFFFFF else raw


def sma_s32(words):
    raw = u32(words)
    if raw == 0x80000000:
        return None
    return raw - (1 << 32) if raw >= (1 << 31) else raw


def sma_x25_measurement(words, *, exact_profile_confirmed=False):
    """Never infer X25 capabilities from another SMA register map."""
    if not exact_profile_confirmed:
        return {"available": False, "reason": "X25_REGISTER_MAP_UNVERIFIED"}
    return {"available": False, "reason": "NO_X25_MEASUREMENT_REGISTER_IMPLEMENTED"}


def goe_car_state(word):
    if type(word) is not int or word not in (1, 2, 3, 4):
        raise InvalidTelemetry("unknown or faulty go-e state")
    return {"connected": word in (2, 3, 4), "charging": word == 2,
            "vehicle_identity_confirmed": False}


def goe_power_cw(words, *, approved_max_cw):
    raw = u32(words)
    if type(approved_max_cw) is not int or not 0 <= raw <= approved_max_cw <= 0xFFFFFFFF:
        raise InvalidTelemetry("power out of configured measurement bounds")
    return raw  # maintain exact centiwatts; 360000 = 3600 W


def goe_fw_ascii(words):
    raw = u32(words).to_bytes(4, "big")
    try:
        version = raw.decode("ascii").rstrip("\x00")
    except UnicodeError as exc:
        raise InvalidTelemetry("non-ASCII firmware") from exc
    if not version or any(c not in "0123456789." for c in version):
        raise InvalidTelemetry("unrecognized four-byte firmware representation")
    return version  # observed version is not a declaration that it is stable


def idm_power_4122(words):
    """Vendor confirms RO register 4122; exact encoding/unit/word order not proven."""
    if not words or any(type(w) is not int or not 0 <= w <= 65535 for w in words):
        raise InvalidTelemetry("invalid raw IDM words")
    return {"available": False, "reason": "IDM_POWER_ENCODING_NOT_VERIFIED"}


def zehnder_link(status, fault):
    if type(status) is not int or status not in (0, 30, 40, 50) or type(fault) is not bool:
        raise InvalidTelemetry("unknown Zehnder status")
    return {"healthy": status == 0 and not fault, "status": status, "fault": fault}


def tesla_soc_tenths_pct(value, *, identity_verified, observed_at_s, now_s, max_age_s):
    """Normalized Fleet Telemetry Soc real value, not raw Fleet JSON or authentication."""
    if type(identity_verified) is not bool or not identity_verified:
        raise InvalidTelemetry("unknown vehicle identity")
    if any(type(x) is not int for x in (observed_at_s, now_s, max_age_s)) or not 0 <= now_s - observed_at_s <= max_age_s:
        raise InvalidTelemetry("missing, future or stale observation")
    if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)) or not 0 <= value <= 100:
        raise InvalidTelemetry("invalid Soc")
    try:
        number = Decimal(str(value))
        if not 0 <= number <= 100:
            raise InvalidTelemetry("Soc out of range")
        return int(number * 10)  # intentionally conservative floor for readiness
    except InvalidOperation as exc:
        raise InvalidTelemetry("invalid Soc") from exc
