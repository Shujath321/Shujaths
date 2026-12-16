"""Offline test of Multi-Circuit Visualization (no PostgreSQL / PostGIS needed).

Runs the real controller, circuit model and HTTP routes against the rows of SS1_final.gpkg.
A fake Session answers the controller's SQL from the GeoPackage, so the column handling in
the fetchers, the model logic and the routes are all exercised.

    cd backend
    python scripts/circuit_offline_test.py        # needs requirements.txt installed

Expected numbers are for the SS1 GeoPackage. Exits non-zero if any check fails.
"""
import json, math, os, sqlite3, struct, sys
from pathlib import Path

os.environ.update(
    APP_ENV="test", DEBUG="false", HOST="127.0.0.1", PORT="8000", DB_SCHEMA="electrical_final",
    DATABASE_URL="postgresql://u:p@localhost:5432/x", CORS_ORIGINS='["*"]',
    GEOSERVER_URL="http://x", GEOSERVER_WORKSPACE="duet", GEOSERVER_WMS_URL="http://x/wms",
    GEOSERVER_ADMIN_USER="a", GEOSERVER_ADMIN_PASSWORD="b",
)
BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

GPKG = str(BACKEND / "SS1_final.gpkg")


def wkb_to_geojson(buf, off=0):
    order = "<" if buf[off] == 1 else ">"
    (gtype,) = struct.unpack_from(order + "I", buf, off + 1)
    off += 5
    if gtype == 1:
        x, y = struct.unpack_from(order + "dd", buf, off)
        return {"type": "Point", "coordinates": [x, y]}, off + 16
    if gtype == 2:
        (n,) = struct.unpack_from(order + "I", buf, off); off += 4
        pts = [list(struct.unpack_from(order + "dd", buf, off + 16 * i)) for i in range(n)]
        return {"type": "LineString", "coordinates": pts}, off + 16 * n
    if gtype == 5:
        (n,) = struct.unpack_from(order + "I", buf, off); off += 4
        parts = []
        for _ in range(n):
            g, off = wkb_to_geojson(buf, off)
            parts.append(g["coordinates"])
        return {"type": "MultiLineString", "coordinates": parts}, off
    raise ValueError(gtype)


def gpkg_geom(blob):
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    return wkb_to_geojson(blob, 8 + env)[0]


def length_m(g):
    parts = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
    tot = 0.0
    for pts in parts:
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            dx = math.radians(x2 - x1) * math.cos(math.radians((y1 + y2) / 2))
            dy = math.radians(y2 - y1)
            tot += 6371008.8 * math.hypot(dx, dy)
    return round(tot, 2)


def centroid(g):
    pts = g["coordinates"] if g["type"] == "LineString" else \
        [p for part in g["coordinates"] for p in part] if g["type"] == "MultiLineString" else [g["coordinates"]]
    if g["type"] == "Point":
        return g
    return {"type": "Point", "coordinates": [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]}


class FakeResult:
    def __init__(self, rows): self.rows = rows
    def mappings(self): return self
    def all(self): return self.rows


class FakeDb:
    def __init__(self, overrides=None):
        self.c = sqlite3.connect(GPKG)
        self.c.row_factory = sqlite3.Row
        self.overrides = overrides or {}
        self.sql_seen = []

    def _rows(self, layer):
        out = []
        for r in self.c.execute(f'select * from "SS1 — {layer}"'):
            d = dict(r)
            d.update(self.overrides.get((layer, d["asset_id"]), {}))
            out.append(d)
        return out

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.sql_seen.append(sql)
        if '"distribution line"' in sql:
            rows = []
            for d in self._rows("Distribution_line"):
                g = gpkg_geom(d.pop("geom"))
                d["geojson_str"] = json.dumps(g)
                d["calculated_length_m"] = length_m(g)
                rows.append(d)
            return FakeResult(rows)
        if '"pole"' in sql:
            rows = []
            for d in self._rows("Poles"):
                g = gpkg_geom(d.pop("geom"))
                d["centroid_geojson"] = json.dumps(centroid(g))
                rows.append(d)
            return FakeResult(rows)
        for tbl, layer in (('"air cb"', "Air cb"), ('"Switch"', "Switch"), ('"load breaker Switch"', "Load_break_switch")):
            if tbl in sql:
                return FakeResult([{k: v for k, v in d.items() if k != "geom"} for d in self._rows(layer)])
        raise AssertionError("unexpected SQL: " + sql)

    def rollback(self): pass


from fastapi.testclient import TestClient
from app.main import app
from app.config import get_db

state = {"overrides": {}}
app.dependency_overrides[get_db] = lambda: FakeDb(state["overrides"])
client = TestClient(app)

fails = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond: fails.append(name)

# ---------------- /circuits -----------------
r = client.get("/api/v1/circuits")
check("GET /circuits 200", r.status_code == 200, r.text[:200] if r.status_code != 200 else "")
body = r.json()
print("\ncircuits:")
for c in body["circuits"]:
    print(f"  {c['circuit_id']:<34} segs={c['segment_count']:<2} kV={c['voltage_kv']} par={c['max_parallel_circuits']} "
          f"{c['infrastructure_types']} {c['connectivity_status']} | {c['connectivity_reason']}")
print("warnings:")
for w in body["warnings"]: print("  -", w)

check("58 segments in total", body["total_segments"] == 58, str(body["total_segments"]))
check("11 structures", body["total_structures"] == 11)
check("every segment has geometry", all(s["geometry"] for c in body["circuits"] for s in c["segments"]))
ids = {c["circuit_id"] for c in body["circuits"]}
check("11 kV incomer circuit exists", "SS01-FDR-11KV-IN@11kV" in ids, str(sorted(ids)))
check("pole tap circuit exists", "SS01-FDR-NEP-TAP@0.433kV" in ids)
tap = next(c for c in body["circuits"] if c["circuit_id"] == "SS01-FDR-NEP-TAP@0.433kV")
check("tap circuit includes the 4 feeder-less pole sections (inferred)",
      {"SS01-C09-3", "SS01-C09-9", "SS01-C09-10", "SS01-C09-11"} <= {s["line_id"] for s in tap["segments"]})
check("exactly one source root", len([w for w in body["warnings"] if "Several source nodes" in w]) == 0)
check("parallel run count read (2R cables)",
      any(c["max_parallel_circuits"] == 2 for c in body["circuits"]))
check("both infrastructure types present",
      {"OVERHEAD", "UNDERGROUND"} <= {t for c in body["circuits"] for t in c["infrastructure_types"]})
allseg = [s for c in body["circuits"] for s in c["segments"]]
st_counts = {}
for s in allseg: st_counts[s["connectivity_status"]] = st_counts.get(s["connectivity_status"], 0) + 1
print("segment connectivity:", st_counts)
check("all closed network -> nothing DE-ENERGIZED", st_counts.get("DE-ENERGIZED", 0) == 0)

# typo-ed pole refs must still attach: SSO1-PO7 / PO5 / PO4 ...
struct_map = {s["structure_id"]: s for s in body["structures"]}
check("every pole carries >=1 circuit", all(s["circuit_count"] >= 1 for s in struct_map.values()),
      str({k: v["circuit_count"] for k, v in struct_map.items()}))

# ---------------- infrastructure filter -----------------
r = client.get("/api/v1/circuits?infrastructure=overhead")
ov = r.json()
check("overhead filter only returns overhead sections",
      r.status_code == 200 and all(s["infrastructure_type"] == "OVERHEAD" for c in ov["circuits"] for s in c["segments"])
      and 0 < ov["total_segments"] < 58, str(ov["total_segments"]))
check("bad infrastructure -> 400", client.get("/api/v1/circuits?infrastructure=zzz").status_code == 400)
check("substation filter SS01", client.get("/api/v1/circuits?substation_id=SS01").json()["total_segments"] == 58)
check("unknown substation -> empty", client.get("/api/v1/circuits?substation_id=SS99").json()["total_segments"] == 0)

# ---------------- /circuits/{id} -----------------
r = client.get("/api/v1/circuits/SS01-FDR-11KV-IN@11kV")
d = r.json()
check("GET circuit detail 200", r.status_code == 200)
check("detail has specifications block", "specifications" in d and d["specifications"]["voltage_kv"] == 11.0,
      json.dumps(d.get("specifications"))[:200])
check("case-insensitive circuit lookup", client.get("/api/v1/circuits/ss01-fdr-11kv-in@11KV").status_code == 200)
check("unknown circuit -> 404", client.get("/api/v1/circuits/NOPE").status_code == 404)

# ---------------- /structures/{id}/circuits -----------------
r = client.get("/api/v1/structures/SS01-P04/circuits")
check("GET structure circuits 200", r.status_code == 200, r.text[:200])
s = r.json()
print("\nSS01-P04 jumpers:", json.dumps(s["jumpers"], indent=1)[:900])
check("P04 has a THROUGH jumper between C09-6 and C09-7",
      any(j["kind"] == "THROUGH" and {j["from_line_id"], j["to_line_id"]} == {"SS01-C09-6", "SS01-C09-7"} for j in s["jumpers"]))
check("THROUGH jumper has no termination side", all(j["termination_side"] is None for j in s["jumpers"]))
check("P04 jumper is CONNECTED", all(j["status"] == "CONNECTED" for j in s["jumpers"]))
r = client.get("/api/v1/structures/SS01-PO10/circuits")
check("PO10 (letter-O id) resolves", r.status_code == 200)
check("lookup tolerant of PO5 vs P05", client.get("/api/v1/structures/SS01-PO5/circuits").status_code == 200)
from app.services.circuit_model import build_circuit_model
_ln = lambda i, a, b: dict(line_id=i, from_asset=a, to_asset=b, voltage_kv=0.433, feeder_id="F1", geometry=None)
_m = build_circuit_model([_ln("L1", "SRC", "P1"), _ln("L2", "P1", "P2")],
                         [dict(structure_id="P1"), dict(structure_id="P2")], set())
_j2 = _m["jumpers"]["P2"]
check("dead-end pole gets a TERMINATION jumper on the INCOMING side",
      len(_j2) == 1 and _j2[0].kind == "TERMINATION" and _j2[0].termination_side == "INCOMING", str(_j2))
check("unknown structure -> 404", client.get("/api/v1/structures/NOPE/circuits").status_code == 404)

# ---------------- open switch isolates a feeder -----------------
state["overrides"] = {("Load_break_switch", "SS01-NEP-SFU09"): {"Status": "OPEN", "status": "OPEN"}}
# SFU09 feeds nothing downstream in this dataset, so open a real mid-chain device instead:
state["overrides"] = {("Switch", "SS01-ABS-4P-TR1"): {"Status": "OPEN"}}
body2 = client.get("/api/v1/circuits").json()
seg2 = {s["line_id"]: s["connectivity_status"] for c in body2["circuits"] for s in c["segments"]}
print("\nafter opening SS01-ABS-4P-TR1:", {k: v for k, v in seg2.items() if v != "ENERGIZED"})
check("lines downstream of an open switch are DE-ENERGIZED",
      seg2.get("SS01-IC01-6") == "DE-ENERGIZED" and seg2.get("SS01-HT01") == "DE-ENERGIZED")
check("line INTO the open switch stays ENERGIZED", seg2.get("SS01-IC01-3") == "ENERGIZED")
check("other transformer branches unaffected", seg2.get("SS01-IC01-7") == "ENERGIZED")
c11 = next(c for c in body2["circuits"] if c["circuit_id"] == "SS01-FDR-11KV-IN@11kV")
check("11kV circuit now PARTIALLY ENERGIZED and names the open switch",
      c11["connectivity_status"] == "PARTIALLY ENERGIZED" and "SS01-ABS-4P-TR1" in c11["stopped_at_open_switches"],
      f"{c11['connectivity_status']} {c11['stopped_at_open_switches']}")

# ---------------- out-of-service line -----------------
state["overrides"] = {("Distribution_line", "SS01-C09-5"): {"status": "OUT OF SERVICE"}}
body3 = client.get("/api/v1/circuits").json()
seg3 = {s["line_id"]: s["connectivity_status"] for c in body3["circuits"] for s in c["segments"]}
check("out-of-service line flagged", seg3["SS01-C09-5"] == "OUT OF SERVICE")
check("sections beyond it are de-energized", seg3["SS01-C09-6"] == "DE-ENERGIZED")
j = client.get("/api/v1/structures/SS01-P05/circuits").json()["jumpers"]
check("jumper at P05 reports DISCONNECTED", any(x["status"] == "DISCONNECTED" for x in j), str([x["status"] for x in j]))

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
