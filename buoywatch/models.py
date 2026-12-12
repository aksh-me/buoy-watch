"""The buoys we watch, and what one reading looks like."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Buoy:
    id: str  # used in our own web addresses
    dataset: str  # SmartAtlantic's name for it
    name: str
    area: str
    place: str  # fits after a level: "Rough off St. John's"
    longitude: float
    latitude: float


BUOYS = (
    Buoy(
        "st-johns", "SMA_st_johns", "St. John's", "Off Cape Spear", "off St. John's",
        -52.631, 47.567,
    ),
    Buoy(
        "holyrood", "SMA_Holyrood_Buoy2", "Holyrood", "Conception Bay", "at Holyrood",
        -53.108, 47.462,
    ),
    Buoy(
        "mamka", "SMA_MAMKA_Buoy", "MAMKA", "South coast", "on the south coast",
        -56.112, 47.594,
    ),
    Buoy(
        "red-island-shoal", "SMA_red_island_shoal", "Red Island Shoal", "Placentia Bay",
        "at Red Island Shoal", -54.122, 47.318,
    ),
)


@dataclass(frozen=True)
class Reading:
    """One report from a buoy. None means the sensor gave no usable value."""

    measured_at: datetime
    wave_height_m: float | None = None  # typical wave: the average of the highest third
    wave_max_m: float | None = None
    wind_speed_ms: float | None = None
    wind_gust_ms: float | None = None
    wind_direction_deg: float | None = None  # where the wind comes from
    air_temp_c: float | None = None
    water_temp_c: float | None = None
