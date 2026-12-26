"""Independent bounded UTC/DST time-boundary fixture, not an optimizer.

Physical elapsed UTC intervals are authoritative. Europe/Berlin wall labels,
UTC offsets and fold are representation-only. No heuristic/Rattle imports,
live clocks, devices or production data. Incomplete materialization is always
`not_completed`.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
import zoneinfo
from zoneinfo import ZoneInfo

PROFILE = "v04-conservative"
FIXTURE_LIMITATION = (
    "Expected offsets and folds are fixed 2026 Europe/Berlin transitions; "
    "future tzdata may change and must be reviewed rather than silently accepted."
)
SLOT_SECONDS = 3600
MAX_SLOTS = 48
MAX_POWER_W = 8000
MAX_UTC_S = 253402300799  # 9999-12-31T23:59:59Z
ALLOWED_TIMEZONES = frozenset(("Europe/Berlin",))


def timezone_provenance():
    """Return local zoneinfo source/version metadata without network or clock use."""
    try:
        package_version = metadata.version("tzdata")
    except metadata.PackageNotFoundError:
        package_version = None
    system_version = None
    system_file = None
    for directory in zoneinfo.TZPATH:
        candidate = Path(directory) / "tzdata.zi"
        try:
            with candidate.open("rt", encoding="ascii") as stream:
                for line in stream:
                    if line.startswith("# version "):
                        system_version = line.strip().split(" ", 2)[2]
                        system_file = str(candidate)
                        break
        except OSError:
            continue
        if system_version is not None:
            break
    return {
        "provider": "Python zoneinfo",
        "search_path": tuple(zoneinfo.TZPATH),
        "python_package_version": package_version,
        "system_version": system_version,
        "system_version_file": system_file,
        "fixture_limitation": FIXTURE_LIMITATION,
    }


@dataclass(frozen=True)
class TimeScenario:
    start_utc_s: int
    slot_count: int
    base_w: int
    buy_ue_per_kwh: int
    timezone_name: str = "Europe/Berlin"

    def __post_init__(self):
        if type(self.start_utc_s) is not int or self.start_utc_s < 0:
            raise ValueError("start must be a nonnegative integer")
        if self.start_utc_s % SLOT_SECONDS:
            raise ValueError("start must be an hourly UTC boundary")
        if type(self.slot_count) is not int or not 1 <= self.slot_count <= MAX_SLOTS:
            raise ValueError("slot count outside admission bounds")
        if self.start_utc_s + self.slot_count * SLOT_SECONDS > MAX_UTC_S:
            raise ValueError("horizon exceeds representable UTC range")
        if type(self.base_w) is not int or not 0 <= self.base_w <= MAX_POWER_W:
            raise ValueError("base power outside admission bounds")
        if type(self.buy_ue_per_kwh) is not int:
            raise ValueError("price must be an integer")
        if type(self.timezone_name) is not str or self.timezone_name not in ALLOWED_TIMEZONES:
            raise ValueError("timezone outside explicit synthetic admission")


@dataclass(frozen=True)
class LocalSlot:
    utc_start_s: int
    local_iso: str
    wall_iso: str
    offset_seconds: int
    fold: int


@dataclass(frozen=True)
class Assessment:
    physical_seconds: int
    utc_starts: tuple[int, ...]
    local_slots: tuple[LocalSlot, ...]
    base_wh: int
    import_wh: int
    cost_nano_eur: int
    profile: str = PROFILE


@dataclass(frozen=True)
class Result:
    status: str
    assessment: Assessment | None
    examined: int


def evaluate(scenario, budget):
    """Materialize every UTC slot or return no assessment."""
    if type(scenario) is not TimeScenario:
        raise ValueError("scenario must be a TimeScenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, 0)
    zone = ZoneInfo(scenario.timezone_name)
    utc_starts = []
    local_slots = []
    for index in range(scenario.slot_count):
        if index >= budget:
            return Result("not_completed", None, index)
        utc_start = scenario.start_utc_s + index * SLOT_SECONDS
        local = datetime.fromtimestamp(utc_start, timezone.utc).astimezone(zone)
        utc_starts.append(utc_start)
        local_slots.append(LocalSlot(
            utc_start,
            local.isoformat(),
            local.strftime("%Y-%m-%dT%H:%M:%S"),
            int(local.utcoffset().total_seconds()),
            local.fold,
        ))
    physical = scenario.slot_count * SLOT_SECONDS
    base = scenario.base_w * scenario.slot_count  # exactly one hour per slot
    assessment = Assessment(
        physical,
        tuple(utc_starts),
        tuple(local_slots),
        base,
        base,
        base * scenario.buy_ue_per_kwh,
    )
    return Result("feasible", assessment, scenario.slot_count)


def validation_errors(scenario, assessment):
    """Independently recompute UTC, local representation, energy and cost."""
    if type(scenario) is not TimeScenario or type(assessment) is not Assessment:
        return ("input types",)
    errors = []
    scalar_values = (assessment.physical_seconds, assessment.base_wh,
                     assessment.import_wh, assessment.cost_nano_eur)
    if any(type(value) is not int for value in scalar_values):
        return ("assessment integer type",)
    if (assessment.physical_seconds < 0 or assessment.base_wh < 0
            or assessment.import_wh < 0):
        errors.append("negative assessment quantity")
    if type(assessment.utc_starts) is not tuple or type(assessment.local_slots) is not tuple:
        return tuple(errors + ["slot container type"])
    count = scenario.slot_count
    if len(assessment.utc_starts) != count or len(assessment.local_slots) != count:
        return tuple(errors + ["slot count"])
    if any(type(value) is not int for value in assessment.utc_starts):
        return tuple(errors + ["UTC element type"])
    if assessment.physical_seconds != count * SLOT_SECONDS:
        errors.append("physical elapsed duration")
    if len(set(assessment.utc_starts)) != count:
        errors.append("duplicate UTC start")
    zone = ZoneInfo(scenario.timezone_name)
    for index, (utc_start, reported) in enumerate(zip(
            assessment.utc_starts, assessment.local_slots)):
        expected_utc = scenario.start_utc_s + index * SLOT_SECONDS
        if type(utc_start) is not int or utc_start != expected_utc:
            errors.append(f"UTC contiguity at {index}")
        if type(reported) is not LocalSlot:
            errors.append(f"local slot type at {index}")
            continue
        if (type(reported.utc_start_s) is not int
                or type(reported.local_iso) is not str
                or type(reported.wall_iso) is not str
                or type(reported.offset_seconds) is not int
                or type(reported.fold) is not int):
            errors.append(f"reported local field type at {index}")
            continue
        if reported.utc_start_s != expected_utc:
            errors.append(f"reported local UTC start at {index}")
        local = datetime.fromtimestamp(expected_utc, timezone.utc).astimezone(zone)
        expected_offset = int(local.utcoffset().total_seconds())
        if reported.local_iso != local.isoformat():
            errors.append(f"local ISO at {index}")
        if reported.wall_iso != local.strftime("%Y-%m-%dT%H:%M:%S"):
            errors.append(f"local wall representation at {index}")
        if reported.offset_seconds != expected_offset:
            errors.append(f"UTC offset at {index}")
        if reported.fold not in (0, 1) or reported.fold != local.fold:
            errors.append(f"local fold at {index}")
    expected_energy = scenario.base_w * count
    if assessment.base_wh != expected_energy:
        errors.append("reported base energy")
    if assessment.import_wh != expected_energy:
        errors.append("reported import energy")
    expected_cost = expected_energy * scenario.buy_ue_per_kwh
    if assessment.cost_nano_eur != expected_cost:
        errors.append("reported cost")
    if assessment.profile != PROFILE:
        errors.append("profile")
    return tuple(errors)
