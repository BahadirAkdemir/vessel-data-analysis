"""Checks for ais_eda.depth on the real EMODnet tiles. Run from the repo folder:  python tests/test_depth.py"""
import numpy as np

from ais_eda.depth import DepthSampler
from ais_eda.paths import RAW_ROOT, load_config

cfg = load_config("prep_03")
sampler = DepthSampler(RAW_ROOT / cfg["bathymetry_dir"], cfg["land_margin_cells"])


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    return ok


def run():
    results = []
    d, land = sampler.sample(np.array([57.0]), np.array([7.0]))
    results.append(check("open North Sea point: negative depth, not on land", d[0] < 0 and not land[0]))

    d, land = sampler.sample(np.array([56.2]), np.array([9.2]))
    results.append(check("inland Jutland point: positive value, on land", d[0] > 0 and land[0]))

    d, land = sampler.sample(np.array([57.591622]), np.array([9.954355]))
    results.append(check("vessel moored in Hirtshals harbour: positive value but NOT on land", d[0] > 0 and not land[0]))

    d, land = sampler.sample(np.array([40.0]), np.array([30.0]))
    results.append(check("point outside tile coverage: depth NaN, not on land", np.isnan(d[0]) and not land[0]))

    # tile borders: padding with neighbour tiles can only ADD sea, and must change cells next to the border only
    a = sampler._tile(55, 10)[0]
    far_pad = sampler._far_from_sea(55, 10)
    alone = DepthSampler(sampler.tile_dir, sampler.margin)
    alone._tile = lambda lat0, lon0, _own=sampler._tile: _own(lat0, lon0) if (lat0, lon0) == (55, 10) else None
    alone._raw = {}
    far_alone = alone._far_from_sea(55, 10)       # neighbours missing -> border padded as sea (upper bound)
    m = sampler.margin
    inner = np.zeros_like(far_pad)
    inner[m:-m, m:-m] = True
    results.append(check("tile border: interior cells identical with and without neighbours",
                         np.array_equal(far_pad[inner], far_alone[inner])))
    results.append(check("tile border: real neighbours make border cells land where the sea was only assumed",
                         bool((far_pad & ~far_alone).any()) and not bool((~far_pad & far_alone).any())))
    results.append(check("tile shape is 960 x 960", a.shape == (960, 960)))

    print(f"\n{sum(results)}/{len(results)} checks passed")
    return all(results)


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
