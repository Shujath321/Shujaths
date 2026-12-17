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


from urllib.parse import quote

from fastapi.testclient import TestClient
from app.main import app
from app.config import get_db
from app.services.circuit_model import build_circuit_model

state = {"overrides": {}}
app.dependency_overrides[get_db] = lambda: FakeDb(state["overrides"])
client = TestClient(app)

fails = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond: fails.append(name)

def cget(cid):  # circuit ids contain '>' and '|'
    return client.get("/api/v1/circuits/" + quote(cid, safe=""))

# ---------------- synthetic networks: the circuit definition itself -----------------
_ln = lambda i, a, b, n=1: dict(line_id=i, from_asset=a, to_asset=b, voltage_kv=11, no_of_circuits=n, geometry=None)
_pole = lambda i: dict(structure_id=i)

# source -> pole -> pole: one circuit; through jumper at P1, termination at P2 and at the source side
m = build_circuit_model([_ln("L1", "SRC", "P1"), _ln("L2", "P1", "P2")], [_pole("P1"), _pole("P2")], set())
check("a plain chain is one circuit from source to dead end", list(m["grouped"]) == ["SRC>P2"], str(list(m["grouped"])))
check("pole in the middle has a THROUGH jumper",
      [j.kind for j in m["jumpers"]["P1"]] == ["THROUGH"])
check("dead-end pole has a TERMINATION jumper on the INCOMING side",
      [(j.kind, j.termination_side) for j in m["jumpers"]["P2"]] == [("TERMINATION", "INCOMING")])

# outgoing group: SRC -> B, B feeds three terminating outgoing feeders -> ONE circuit that lists them
m = build_circuit_model([_ln("L1", "SRC", "B"), _ln("O1", "B", "X1"), _ln("O2", "B", "X2"), _ln("O3", "B", "X3")], [], set())
c = m["meta"]["SRC>B"]
check("outgoing group ends one circuit and lists its members",
      list(m["grouped"]) == ["SRC>B"] and c["members"] == ["X1", "X2", "X3"], str(c["members"]))
check("the group's outgoing feeders belong to the circuit",
      {s.line_id for s in m["grouped"]["SRC>B"]} == {"L1", "O1", "O2", "O3"})

# group that also feeds a longer run: the run continues as another circuit
m = build_circuit_model([_ln("L1", "SRC", "B"), _ln("O1", "B", "X1"), _ln("O2", "B", "X2"),
                         _ln("L2", "B", "P1"), _ln("L3", "P1", "P2")], [], set())
check("a group that also feeds a pole line yields two circuits", sorted(m["grouped"]) == ["SRC>B", "SRC>P2"],
      str(sorted(m["grouped"])))
shared = [s for s in m["grouped"]["SRC>P2"] if s.line_id == "L1"][0]
check("shared section lists every circuit through it", shared.circuits == ["SRC>B", "SRC>P2"], str(shared.circuits))

# parallel cables: 2 runs -> 2 circuits that share single-cable sections
m = build_circuit_model([_ln("L1", "SRC", "P1"), _ln("L2", "P1", "P2", 2)], [], set())
check("a 2-parallel section gives 2 circuits", sorted(m["grouped"]) == ["SRC>P2|r1", "SRC>P2|r2"], str(sorted(m["grouped"])))
check("single-cable section is shared by both runs",
      [s.circuits for s in m["grouped"]["SRC>P2|r1"] if s.line_id == "L1"][0] == ["SRC>P2|r1", "SRC>P2|r2"])

# two routes with the same endpoints are told apart by the node where they split
m = build_circuit_model([_ln("A1", "SRC", "T1"), _ln("A2", "T1", "END"), _ln("B1", "SRC", "T2"), _ln("B2", "T2", "END")],
                        [], set())
check("alternative routes get |p suffixes and a via label",
      sorted(m["grouped"]) == ["SRC>END|p1", "SRC>END|p2"] and
      {m["meta"][k]["via"] for k in m["grouped"]} == {"T1", "T2"}, str({k: m["meta"][k]["via"] for k in m["grouped"]}))

# a section that is on no path is not dropped
m = build_circuit_model([_ln("L1", "SRC", "P1"), _ln("ISO", "X", "Y"), _ln("ISO2", "Y", "X")], [], set())
check("sections on no source-to-end path land in UNASSIGNED",
      "UNASSIGNED" in m["grouped"] and any("not on any" in w for w in m["warnings"]), str(list(m["grouped"])))

# ---------------- /circuits on the SS1 data -----------------
r = client.get("/api/v1/circuits")
check("GET /circuits 200", r.status_code == 200, r.text[:200] if r.status_code != 200 else "")
body = r.json()
print("\ncircuits:")
for c in body["circuits"]:
    print(f"  {c['circuit_id']:<34} secs={c['segment_count']:<3} kV={c['voltage_levels_kv']} "
          f"{c['connectivity_status']} members={len(c['member_assets'])} | {c['name']}")
print("warnings:")
for w in body["warnings"]: print("  -", w)

ids = {c["circuit_id"] for c in body["circuits"]}
check("11 circuits", body["total_circuits"] == 11, str(body["total_circuits"]))
check("every section appears once in the unique count (58)", body["total_segments"] == 58, str(body["total_segments"]))
check("11 structures", body["total_structures"] == 11)
check("every segment has geometry", all(s["geometry"] for c in body["circuits"] for s in c["segments"]))
check("single source SS01-OHL", {c["source_asset"] for c in body["circuits"]} == {"SS01-OHL"})
check("circuits end at the three outgoing groups and the last pole",
      {c["end_asset"] for c in body["circuits"]} == {"SS01-DB09", "SS01-LV01A", "SS01-LV01B", "SS01-P11"},
      str({c["end_asset"] for c in body["circuits"]}))
check("2-parallel cables give separate runs", {"SS01-OHL>SS01-LV01B|r1", "SS01-OHL>SS01-LV01B|r2"} <= ids, str(sorted(ids)))
by_id = {c["circuit_id"]: c for c in body["circuits"]}
check("group members are listed (LV01A 10, LV01B 5, DB09 13)",
      len(by_id["SS01-OHL>SS01-LV01A|p1"]["member_assets"]) == 10
      and len(by_id["SS01-OHL>SS01-LV01B|r1"]["member_assets"]) == 5
      and len(by_id["SS01-OHL>SS01-DB09|p1"]["member_assets"]) == 13)
check("circuits cross voltage levels (11 kV and 0.433 kV)",
      by_id["SS01-OHL>SS01-LV01A|p1"]["voltage_levels_kv"] == [0.433, 11.0])
check("the incomer section is shared by every circuit",
      all(len([s for s in c["segments"] if s["line_id"] == "SS01-IC01-1"][0]["circuits"]) == 11
          for c in body["circuits"]))
allseg = [s for c in body["circuits"] for s in c["segments"]]
check("both infrastructure types present",
      {"OVERHEAD", "UNDERGROUND"} <= {t for c in body["circuits"] for t in c["infrastructure_types"]})
st_counts = {}
for s in allseg: st_counts[s["connectivity_status"]] = st_counts.get(s["connectivity_status"], 0) + 1
check("closed network -> nothing DE-ENERGIZED", st_counts.get("DE-ENERGIZED", 0) == 0, str(st_counts))
check("every circuit ENERGIZED", all(c["connectivity_status"] == "ENERGIZED" for c in body["circuits"]))

struct_map = {s["structure_id"]: s for s in body["structures"]}
check("every pole carries >=1 circuit", all(s["circuit_count"] >= 1 for s in struct_map.values()),
      str({k: v["circuit_count"] for k, v in struct_map.items()}))
check("poles shared by several circuits report them", max(s["circuit_count"] for s in struct_map.values()) >= 3)

# ---------------- filters -----------------
r = client.get("/api/v1/circuits?infrastructure=overhead")
ov = r.json()
check("overhead filter only returns overhead sections",
      r.status_code == 200 and all(s["infrastructure_type"] == "OVERHEAD" for c in ov["circuits"] for s in c["segments"])
      and 0 < ov["total_segments"] < 58, str(ov["total_segments"]))
check("bad infrastructure -> 400", client.get("/api/v1/circuits?infrastructure=zzz").status_code == 400)
check("substation filter SS01", client.get("/api/v1/circuits?substation_id=SS01").json()["total_segments"] == 58)
check("unknown substation -> empty", client.get("/api/v1/circuits?substation_id=SS99").json()["total_segments"] == 0)

# ---------------- /circuits/{id} -----------------
cid = "SS01-OHL>SS01-LV01A|p1"
r = cget(cid)
d = r.json()
check("GET circuit detail 200", r.status_code == 200, r.text[:150])
check("detail has specifications with source, end and route",
      d.get("specifications", {}).get("source") == "SS01-OHL" and d["specifications"]["end"] == "SS01-LV01A"
      and "SS01-LV01A" in (d["specifications"]["route"] or ""), json.dumps(d.get("specifications"))[:200])
check("case-insensitive circuit lookup", cget(cid.lower()).status_code == 200)
check("unknown circuit -> 404", cget("NOPE").status_code == 404)

# ---------------- /structures/{id}/circuits -----------------
r = client.get("/api/v1/structures/SS01-P04/circuits")
check("GET structure circuits 200", r.status_code == 200, r.text[:200])
s = r.json()
print("\nSS01-P04:", len(s["circuits"]), "circuits,", len(s["jumpers"]), "jumpers")
check("P04 shows every circuit through it with one jumper each",
      len(s["circuits"]) == s["structure"]["circuit_count"] == len(s["jumpers"]) >= 3)
check("P04 jumpers are THROUGH and CONNECTED",
      all(j["kind"] == "THROUGH" and j["termination_side"] is None and j["status"] == "CONNECTED" for j in s["jumpers"]))
end_pole = client.get("/api/v1/structures/SS01-PO11/circuits").json()
check("last pole PO11 terminates the circuits that end there",
      any(j["kind"] == "TERMINATION" and j["termination_side"] == "INCOMING" for j in end_pole["jumpers"]),
      str([(j["kind"], j["termination_side"]) for j in end_pole["jumpers"]]))
check("lookup tolerant of PO5 vs P05", client.get("/api/v1/structures/SS01-PO5/circuits").status_code == 200)
check("unknown structure -> 404", client.get("/api/v1/structures/NOPE/circuits").status_code == 404)

# ---------------- open switch isolates part of a path -----------------
state["overrides"] = {("Switch", "SS01-ABS-4P-TR1"): {"Status": "OPEN"}}
body2 = client.get("/api/v1/circuits").json()
seg2 = {s["line_id"]: s["connectivity_status"] for c in body2["circuits"] for s in c["segments"]}
c2 = {c["circuit_id"]: c for c in body2["circuits"]}
print("\nafter opening SS01-ABS-4P-TR1:", {k: v for k, v in seg2.items() if v != "ENERGIZED"})
check("lines downstream of an open switch are DE-ENERGIZED",
      seg2.get("SS01-IC01-6") == "DE-ENERGIZED" and seg2.get("SS01-HT01") == "DE-ENERGIZED")
check("line INTO the open switch stays ENERGIZED", seg2.get("SS01-IC01-3") == "ENERGIZED")
check("other transformer branches unaffected", seg2.get("SS01-IC01-7") == "ENERGIZED")
lv = c2["SS01-OHL>SS01-LV01A|p1"]
check("the circuit through the open switch is PARTIALLY ENERGIZED and names it",
      lv["connectivity_status"] == "PARTIALLY ENERGIZED" and "SS01-ABS-4P-TR1" in lv["stopped_at_open_switches"],
      f"{lv['connectivity_status']} {lv['stopped_at_open_switches']}")
check("the circuit through the other transformer stays ENERGIZED",
      c2["SS01-OHL>SS01-LV01A|p2|r1"]["connectivity_status"] == "ENERGIZED")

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
