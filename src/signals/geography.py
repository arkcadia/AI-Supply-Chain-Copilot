"""Maritime hub anchorages, supplier origin coordinates, and chokepoint corridor mappings."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class HubGeoSpec:
    """Warehouse hub coordinates plus offshore maritime anchorage for Open-Meteo Marine."""

    warehouse_id: str
    name: str
    region: str
    lat: float
    lon: float
    anchorage_lat: float
    anchorage_lon: float
    port_query_terms: tuple[str, ...]


@dataclass(frozen=True)
class ChokepointSpec:
    """IMF PortWatch maritime chokepoint coordinates and identifiers."""

    chokepoint_id: str
    name: str
    lat: float
    lon: float
    portwatch_names: tuple[str, ...]


HUB_GEO: dict[str, HubGeoSpec] = {
    "WH-001": HubGeoSpec(
        warehouse_id="WH-001",
        name="Rotterdam EuroHub",
        region="EU-West",
        lat=51.9244,
        lon=4.4777,
        anchorage_lat=52.05,
        anchorage_lon=3.85,  # North Sea offshore approach
        port_query_terms=("Port of Rotterdam", "Rotterdam port"),
    ),
    "WH-002": HubGeoSpec(
        warehouse_id="WH-002",
        name="Hamburg Port Distribution",
        region="EU-North",
        lat=53.5511,
        lon=9.9937,
        anchorage_lat=54.05,
        anchorage_lon=8.10,  # Helgoland Bight offshore
        port_query_terms=("Port of Hamburg", "Hamburg port"),
    ),
    "WH-003": HubGeoSpec(
        warehouse_id="WH-003",
        name="Los Angeles Gateway DC",
        region="US-West",
        lat=33.7701,
        lon=-118.2437,
        anchorage_lat=33.65,
        anchorage_lon=-118.35,  # San Pedro Channel offshore
        port_query_terms=("Port of Los Angeles", "Port of Long Beach"),
    ),
    "WH-004": HubGeoSpec(
        warehouse_id="WH-004",
        name="Savannah Atlantic Hub",
        region="US-East",
        lat=32.0809,
        lon=-81.0912,
        anchorage_lat=31.95,
        anchorage_lon=-80.65,  # Tybee Roads offshore Atlantic
        port_query_terms=("Port of Savannah", "Savannah port"),
    ),
    "WH-005": HubGeoSpec(
        warehouse_id="WH-005",
        name="Singapore Strait Logistics",
        region="APAC-South",
        lat=1.3521,
        lon=103.8198,
        anchorage_lat=1.22,
        anchorage_lon=103.85,  # Singapore Strait offshore
        port_query_terms=("Port of Singapore", "Singapore port"),
    ),
    "WH-006": HubGeoSpec(
        warehouse_id="WH-006",
        name="Tokyo Bay Fulfillment",
        region="APAC-East",
        lat=35.6586,
        lon=139.7454,
        anchorage_lat=35.15,
        anchorage_lon=139.78,  # Uraga Channel / Tokyo Bay mouth
        port_query_terms=("Port of Tokyo", "Port of Yokohama"),
    ),
}

HUB_NAME_TO_ID: dict[str, str] = {spec.name: spec.warehouse_id for spec in HUB_GEO.values()}

COUNTRY_COORDS_LAT_LON: dict[str, tuple[float, float]] = {
    "Taiwan": (25.0330, 121.5654),
    "China": (22.5431, 114.0579),  # Shenzhen / Pearl River Delta
    "Sweden": (59.3293, 18.0686),
    "Germany": (48.1351, 11.5820),  # Bavaria
    "Vietnam": (10.8231, 106.6297),  # Ho Chi Minh
    "Japan": (34.6937, 135.5023),  # Osaka
    "India": (19.0760, 72.8777),  # Mumbai
    "Mexico": (25.6866, -100.3161),  # Monterrey
    "Netherlands": (51.9244, 4.4777),
    "South Korea": (35.1796, 129.0756),  # Busan
    "Poland": (54.3520, 18.6466),  # Gdansk
    "Brazil": (-23.9608, -46.3336),  # Santos
}

COUNTRY_MACRO_REGION: dict[str, str] = {
    "Taiwan": "APAC",
    "China": "APAC",
    "Vietnam": "APAC",
    "Japan": "APAC",
    "South Korea": "APAC",
    "India": "SOUTH_ASIA",
    "Sweden": "EU",
    "Germany": "EU",
    "Netherlands": "EU",
    "Poland": "EU",
    "Mexico": "AMERICAS",
    "Brazil": "AMERICAS",
}

CHOKEPOINTS: dict[str, ChokepointSpec] = {
    "chokepoint1": ChokepointSpec(
        chokepoint_id="chokepoint1",
        name="Suez Canal",
        lat=30.5852,
        lon=32.2654,
        portwatch_names=("Suez Canal",),
    ),
    "chokepoint2": ChokepointSpec(
        chokepoint_id="chokepoint2",
        name="Panama Canal",
        lat=9.0800,
        lon=-79.6800,
        portwatch_names=("Panama Canal",),
    ),
    "chokepoint4": ChokepointSpec(
        chokepoint_id="chokepoint4",
        name="Bab el-Mandeb Strait",
        lat=12.5833,
        lon=43.3333,
        portwatch_names=("Bab el-Mandeb Strait", "Bab el-Mandeb"),
    ),
    "chokepoint5": ChokepointSpec(
        chokepoint_id="chokepoint5",
        name="Malacca Strait",
        lat=2.5000,
        lon=101.2000,
        portwatch_names=("Malacca Strait", "Strait of Malacca"),
    ),
    "chokepoint6": ChokepointSpec(
        chokepoint_id="chokepoint6",
        name="Strait of Hormuz",
        lat=26.5667,
        lon=56.2500,
        portwatch_names=("Strait of Hormuz", "Hormuz"),
    ),
}

# Maritime corridors mapped to the strategic chokepoints traversed by ocean freight
CORRIDOR_CHOKEPOINTS: dict[tuple[str, str], tuple[str, ...]] = {
    ("APAC", "EU-West"): ("chokepoint5", "chokepoint4", "chokepoint1"),
    ("APAC", "EU-North"): ("chokepoint5", "chokepoint4", "chokepoint1"),
    ("APAC", "US-East"): ("chokepoint2",),
    ("APAC", "APAC-South"): ("chokepoint5",),
    ("SOUTH_ASIA", "EU-West"): ("chokepoint4", "chokepoint1"),
    ("SOUTH_ASIA", "EU-North"): ("chokepoint4", "chokepoint1"),
    ("SOUTH_ASIA", "US-East"): ("chokepoint4", "chokepoint1"),
    ("SOUTH_ASIA", "APAC-South"): ("chokepoint5",),
    ("SOUTH_ASIA", "APAC-East"): ("chokepoint5",),
    ("EU", "APAC-South"): ("chokepoint1", "chokepoint4", "chokepoint5"),
    ("EU", "APAC-East"): ("chokepoint1", "chokepoint4", "chokepoint5"),
    ("AMERICAS", "APAC-South"): ("chokepoint2", "chokepoint5"),
    ("AMERICAS", "APAC-East"): ("chokepoint2",),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle Haversine distance in kilometers between two WGS84 points."""
    earth_r_km = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return earth_r_km * c


def distance_decay(distance_km: float, blast_radius_km: float) -> float:
    """Linear spatial decay weight w = max(0, 1 - d / R) in [0, 1]."""
    if blast_radius_km <= 0.0:
        return 0.0
    return max(0.0, 1.0 - (distance_km / blast_radius_km))


def corridor_chokepoints(
    supplier_country: str | None,
    warehouse_id: str | None,
) -> tuple[str, ...]:
    """Return strategic chokepoint IDs traversed by sea lanes on (origin -> hub)."""
    if not supplier_country or not warehouse_id:
        return ()
    macro = COUNTRY_MACRO_REGION.get(supplier_country)
    hub = HUB_GEO.get(warehouse_id)
    if not macro or not hub:
        return ()
    return CORRIDOR_CHOKEPOINTS.get((macro, hub.region), ())
