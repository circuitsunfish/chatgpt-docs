"""
Template: split a bare name/category field into spatially distinct clusters
instead of treating every same-named feature statewide as one group (e.g.
every feature named "Elm Street" in every town, or every park named
"Riverside Park" statewide).

Method: within each name group, buffer each feature by CLUSTER_GAP_FT feet and
union the buffers. Features within that gap of each other merge into one
polygon (same physical cluster, tolerating small digitizing gaps); features
farther apart (e.g. the same name recurring in a different town) fall into
separate polygons. Each feature is then assigned to whichever cluster polygon
its centroid falls in.

Adapt NAME_COL, VALUE_COL (length_mi / area_ac / etc.), CLUSTER_GAP_FT, and the
input/output paths per dataset. Pick CLUSTER_GAP_FT deliberately: large enough
to absorb digitizing-artifact gaps seen in a prior fragmentation check, small
enough to still split same-named features that are genuinely miles apart.
State the choice and rationale in profile.md — it's a judgment call, not a
derived constant.
"""
import json

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.ops import unary_union

pd.set_option("display.width", 200)

INPUT_PATH = "path/to/dataset.geojson"
NAME_COL = "NAME_COLUMN"  # e.g. the field holding a bare feature/road/place name
VALUE_COL = "length_mi"  # or an area column for polygon data
CLUSTER_GAP_FT = 1000
CLUSTER_GAP_M = CLUSTER_GAP_FT * 0.3048
EQUAL_AREA_CRS = 6350  # NAD83 CONUS Albers; swap for a region-appropriate equal-area CRS

gdf = gpd.read_file(INPUT_PATH)
gdf_m = gdf.to_crs(EQUAL_AREA_CRS)
gdf["geom_m"] = gdf_m.geometry

# Example for line data — replace with an area calc for polygons:
# gdf[VALUE_COL] = gdf_m.geometry.length / 1609.344


def assign_clusters(sub: gpd.GeoDataFrame) -> pd.Series:
    if len(sub) == 1:
        return pd.Series([0], index=sub.index)
    buffered = sub["geom_m"].buffer(CLUSTER_GAP_M)
    merged = unary_union(buffered.values)
    polys = list(merged.geoms) if merged.geom_type == "MultiPolygon" else [merged]
    cluster_ids = np.full(len(sub), -1, dtype=int)
    for i, geom in enumerate(sub["geom_m"].values):
        centroid = geom.centroid
        for ci, poly in enumerate(polys):
            if poly.intersects(centroid) or poly.contains(centroid):
                cluster_ids[i] = ci
                break
        if cluster_ids[i] == -1:
            # centroid can fall just outside due to float precision; fall back
            # to nearest polygon by distance.
            dists = [geom.distance(poly) for poly in polys]
            cluster_ids[i] = int(np.argmin(dists))
    return pd.Series(cluster_ids, index=sub.index)


cluster_series = []
for name, sub in gdf.groupby(NAME_COL, sort=False):
    cluster_series.append(assign_clusters(sub))
gdf["cluster_id"] = pd.concat(cluster_series).sort_index()
gdf["cluster_key"] = gdf[NAME_COL] + " #" + gdf["cluster_id"].astype(str)

# Representative centroid (lon/lat) per cluster for identification.
centroids = gdf_m.geometry.centroid.to_crs(4326)
gdf["cen_lon"] = centroids.x
gdf["cen_lat"] = centroids.y

report = {}
report["cluster_gap_ft"] = CLUSTER_GAP_FT
report["total_names"] = int(gdf[NAME_COL].nunique())
report["total_distinct_clusters"] = int(gdf["cluster_key"].nunique())
report["avg_clusters_per_name"] = round(
    report["total_distinct_clusters"] / report["total_names"], 3
)

by_cluster = (
    gdf.groupby([NAME_COL, "cluster_key"])
    .agg(
        total_value=(VALUE_COL, "sum"),
        feature_count=(VALUE_COL, "count"),
        cen_lon=("cen_lon", "mean"),
        cen_lat=("cen_lat", "mean"),
    )
    .reset_index()
    .sort_values("total_value", ascending=False)
)

report["top20_clusters_by_value"] = (
    by_cluster.head(20)
    .round({"total_value": 2, "cen_lon": 4, "cen_lat": 4})
    .to_dict(orient="records")
)

splits = gdf.groupby(NAME_COL)["cluster_id"].nunique().sort_values(ascending=False)
report["most_split_names"] = (
    splits.head(20)
    .reset_index()
    .rename(columns={"cluster_id": "num_clusters"})
    .to_dict(orient="records")
)
report["names_with_multiple_clusters"] = int((splits > 1).sum())
report["names_single_cluster"] = int((splits == 1).sum())

with open("profile_stats_clustered.json", "w") as f:
    json.dump(report, f, indent=2, default=str)

print(json.dumps(report, indent=2, default=str))

by_cluster.to_csv("clusters.csv", index=False)
