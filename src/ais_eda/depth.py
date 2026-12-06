"""Seabed depth from the EMODnet bathymetry tiles, and a strict "on land" check.

Tiles: 1 x 1 degree GeoTIFFs named emodnet_mean_<lat>_<lon>.tif (south-west corner), EPSG:4326, values are
elevation in metres (sea negative, land positive).

At ~115 m cell size, harbour basins, quays and narrow channels often fall in "land" cells, so a positive value
alone is not an error. A point is flagged on_land only if no sea cell lies within `margin_cells` cells of it.
The search crosses tile borders: each tile is padded with the border strips of its eight neighbours. Where a
neighbour tile is missing, the padding counts as sea, so an unknown area never produces an on_land flag.
"""
from pathlib import Path

import numpy as np
import rasterio


class DepthSampler:
    def __init__(self, tile_dir: Path, margin_cells: int):
        self.tile_dir = Path(tile_dir)
        self.margin = int(margin_cells)
        self._raw = {}    # (lat0, lon0) -> (array, transform info) or None
        self._far = {}    # (lat0, lon0) -> bool array: no sea within margin

    def _path(self, lat0: int, lon0: int) -> Path:
        return self.tile_dir / f"emodnet_mean_{lat0:+06.1f}_{lon0:+07.1f}.tif"

    def _tile(self, lat0: int, lon0: int):
        key = (lat0, lon0)
        if key not in self._raw:
            p = self._path(lat0, lon0)
            if p.exists():
                with rasterio.open(p) as r:
                    self._raw[key] = (r.read(1), r.bounds.top, r.bounds.left, r.res[1], r.res[0])
            else:
                self._raw[key] = None
        return self._raw[key]

    def _far_from_sea(self, lat0: int, lon0: int) -> np.ndarray:
        """True where no sea cell lies within `margin` cells, looking into neighbouring tiles as well."""
        key = (lat0, lon0)
        if key in self._far:
            return self._far[key]
        a = self._tile(lat0, lon0)[0]
        h, w, m = a.shape[0], a.shape[1], self.margin + 1
        sea = np.ones((h + 2 * m, w + 2 * m), dtype=bool)          # missing neighbours count as sea
        sea[m:m + h, m:m + w] = a < 0
        for dlat in (-1, 0, 1):
            for dlon in (-1, 0, 1):
                if dlat == dlon == 0:
                    continue
                nb = self._tile(lat0 + dlat, lon0 + dlon)
                if nb is None or nb[0].shape != a.shape:
                    continue
                s = nb[0] < 0
                # rows run north -> south: the northern neighbour (dlat = +1) sits above row 0
                rows = slice(0, m) if dlat == 1 else slice(m + h, 2 * m + h) if dlat == -1 else slice(m, m + h)
                src_r = slice(h - m, h) if dlat == 1 else slice(0, m) if dlat == -1 else slice(0, h)
                cols = slice(0, m) if dlon == -1 else slice(m + w, 2 * m + w) if dlon == 1 else slice(m, m + w)
                src_c = slice(w - m, w) if dlon == -1 else slice(0, m) if dlon == 1 else slice(0, w)
                sea[rows, cols] = s[src_r, src_c]
        near = sea.copy()
        for _ in range(self.margin):                                 # grow the sea by one cell (8-neighbourhood)
            g = near.copy()
            g[1:, :] |= near[:-1, :]
            g[:-1, :] |= near[1:, :]
            near = g.copy()
            near[:, 1:] |= g[:, :-1]
            near[:, :-1] |= g[:, 1:]
        far = ~near[m:m + h, m:m + w]
        self._far[key] = far
        return far

    def sample(self, lat: np.ndarray, lon: np.ndarray):
        """Return (depth_m, on_land). depth_m is NaN and on_land False where no tile covers the point."""
        lat, lon = np.asarray(lat, dtype=float), np.asarray(lon, dtype=float)
        depth = np.full(lat.shape, np.nan)
        on_land = np.zeros(lat.shape, dtype=bool)
        ok = np.isfinite(lat) & np.isfinite(lon)
        lat0 = np.where(ok, np.floor(lat), 0).astype(int)
        lon0 = np.where(ok, np.floor(lon), 0).astype(int)
        for k_lat, k_lon in set(zip(lat0[ok], lon0[ok])):
            t = self._tile(k_lat, k_lon)
            if t is None:
                continue
            a, top, left, dy, dx = t
            sel = ok & (lat0 == k_lat) & (lon0 == k_lon)
            r = np.clip(((top - lat[sel]) / dy).astype(int), 0, a.shape[0] - 1)
            c = np.clip(((lon[sel] - left) / dx).astype(int), 0, a.shape[1] - 1)
            depth[sel] = a[r, c]
            on_land[sel] = self._far_from_sea(k_lat, k_lon)[r, c]
        return depth, on_land
