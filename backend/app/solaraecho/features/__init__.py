"""Geospatial terrain, land-cover, building context, and versioned feature extraction."""

from app.solaraecho.features.context import (
    DEFAULT_ASCII_CLUTTER_CODE_MAP,
    CacheCatalogEntry,
    ClutterClass,
    ContextLayerUnavailableError,
    GeospatialCacheCatalog,
    GeospatialLayerMetadata,
    LandCoverGridTile,
    LayerKind,
    LicensedElevationTile,
    LocalLandCoverAdapter,
    import_dem_tile,
    import_land_cover_tile,
    load_cache_catalog,
    load_cached_dem_adapter,
    upsert_cache_catalog,
)
from app.solaraecho.features.path_features import (
    ClutterPathFeatures,
    TerrainPathFeatures,
    extract_clutter_path_features,
    extract_terrain_path_features,
)

__all__ = [
    "CacheCatalogEntry",
    "ClutterClass",
    "ClutterPathFeatures",
    "ContextLayerUnavailableError",
    "DEFAULT_ASCII_CLUTTER_CODE_MAP",
    "GeospatialCacheCatalog",
    "GeospatialLayerMetadata",
    "LandCoverGridTile",
    "LayerKind",
    "LicensedElevationTile",
    "LocalLandCoverAdapter",
    "TerrainPathFeatures",
    "extract_clutter_path_features",
    "extract_terrain_path_features",
    "import_dem_tile",
    "import_land_cover_tile",
    "load_cache_catalog",
    "load_cached_dem_adapter",
    "upsert_cache_catalog",
]
