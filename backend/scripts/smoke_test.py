"""Smoke test for the DUET Electrical GIS backend (and optionally frontend / GeoServer).

Usage (backend must be running):
    python smoke_test.py
    python smoke_test.py --api http://127.0.0.1:8000 --frontend http://localhost:4200

Uses only the Python standard library. Expected numbers are for the SS1 GeoPackage data.
The switch-toggle test flips a switch twice, so its original state is restored.
"""
import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--api", default="http://127.0.0.1:8000")
ap.add_argument("--frontend", default="http://localhost:4200")
ap.add_argument("--switch", default="SS01-NEP-IC1", help="switch asset_id used for the toggle test")
ap.add_argument("--start", default="SS01-TR01", help="asset_id used for the trace test")
a = ap.parse_args()

results = []


def call(method, path, body=None):
    url = a.api + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, None
    except Exception as e:
        return None, str(e)


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def info(name, detail):
    print(f"[INFO] {name}  ({detail})")


# 1. Health / database
st, h = call("GET", "/health")
if st is None:
    print(f"[FAIL] Cannot reach backend at {a.api}: {h}\nStart it with: uvicorn app.main:app --reload --port 8000")
    sys.exit(1)
db = (h or {}).get("database")
db = db.get("status") if isinstance(db, dict) else db
check("Health: database connected", st == 200 and db == "connected", f"database={db}")
gs = (h or {}).get("geoserver")
gs = gs.get("status") if isinstance(gs, dict) else gs

# 2. Data endpoints
for path, expected in [("/api/v1/devices", 43), ("/api/v1/junctions", 16),
                       ("/api/v1/lines", 58), ("/api/v1/substations", 1)]:
    st, d = call("GET", path)
    n = len(d) if isinstance(d, list) else None
    check(f"GET {path} -> {expected} items", st == 200 and n == expected, f"status={st}, got={n}")

st, d = call("GET", f"/api/v1/devices/{a.start}")
check(f"GET /devices/{a.start}", st == 200, f"status={st}")
st, _ = call("GET", "/api/v1/devices/NO-SUCH-ID")
check("GET /devices/<unknown> -> 404", st == 404, f"status={st}")

st, d = call("GET", "/api/v1/substations/SS01")
check("GET /substations/SS01", st == 200, f"status={st}")
st, d = call("GET", "/api/v1/substations/SS01/components")
check("GET /substations/SS01/components -> 120", st == 200 and isinstance(d, dict) and d.get("total_count") == 120,
      f"status={st}, total={d.get('total_count') if isinstance(d, dict) else None}")
st, d = call("GET", "/api/v1/substations/SS01/components/fuse")
check("GET /substations/SS01/components/fuse -> 3", st == 200 and isinstance(d, dict) and d.get("total_count") == 3,
      f"status={st}, total={d.get('total_count') if isinstance(d, dict) else None}")

# 3. Network trace
st, d = call("POST", "/api/v1/network/trace", {"start_asset_id": a.start, "direction": "downstream"})
ok = st == 200 and isinstance(d, dict) and d.get("total_lines_traced") == 15 and d.get("total_devices_energized") == 16
check(f"Trace downstream from {a.start} -> 15 lines / 16 devices", ok,
      f"status={st}, lines={d.get('total_lines_traced') if isinstance(d, dict) else None}, "
      f"devices={d.get('total_devices_energized') if isinstance(d, dict) else None}")
st, d = call("POST", "/api/v1/network/trace", {"start_asset_id": a.start, "direction": "upstream"})
check(f"Trace upstream from {a.start} works", st == 200 and isinstance(d, dict) and d.get("total_devices_energized", 0) >= 1,
      f"status={st}")

# 4. Switch toggle (two flips restore the original state) + trace stops at an open switch
st1, t1 = call("PATCH", f"/api/v1/switches/{a.switch}/toggle")
s1 = t1.get("current_status") if isinstance(t1, dict) else None
check(f"Toggle {a.switch} (1st)", st1 == 200 and s1 is not None, f"status={st1}, now={s1}")
if s1 and str(s1).upper() == "OPEN":
    st, d = call("POST", "/api/v1/network/trace", {"start_asset_id": a.start, "direction": "downstream"})
    stopped = d.get("stopped_at_open_switches", []) if isinstance(d, dict) else []
    check("Trace stops at the open switch", a.switch in stopped, f"stopped_at={stopped}")
st2, t2 = call("PATCH", f"/api/v1/switches/{a.switch}/toggle")
s2 = t2.get("current_status") if isinstance(t2, dict) else None
check(f"Toggle {a.switch} (2nd) restores state", st2 == 200 and s2 is not None and s2 != s1, f"now={s2}")
st, _ = call("PATCH", "/api/v1/switches/NO-SUCH-SWITCH/toggle")
check("Toggle unknown switch -> 404", st == 404, f"status={st}")

# 4b. Multi-circuit visualization
st, d = call("GET", "/api/v1/circuits")
ok = (st == 200 and isinstance(d, dict) and d.get("total_circuits") == 11
      and d.get("total_segments") == 58 and d.get("total_structures") == 11)
check("GET /circuits -> 11 circuits over 58 sections / 11 structures", ok,
      f"status={st}, circuits={d.get('total_circuits') if isinstance(d, dict) else None}, "
      f"sections={d.get('total_segments') if isinstance(d, dict) else None}, "
      f"structures={d.get('total_structures') if isinstance(d, dict) else None}")
circuits = d.get("circuits", []) if isinstance(d, dict) else []
check("Every circuit section carries geometry and a connectivity status",
      bool(circuits) and all(s.get("geometry") and s.get("connectivity_status")
                             for c in circuits for s in c.get("segments", [])))
if circuits:
    cid = circuits[0]["circuit_id"]
    st, c = call("GET", "/api/v1/circuits/" + urllib.parse.quote(cid, safe=""))  # ids contain '>' and '|'
    check(f"GET /circuits/{cid}", st == 200 and isinstance(c, dict) and "specifications" in c, f"status={st}")
st, _ = call("GET", "/api/v1/circuits/NO-SUCH-CIRCUIT")
check("GET /circuits/<unknown> -> 404", st == 404, f"status={st}")
st, _ = call("GET", "/api/v1/circuits?infrastructure=bogus")
check("GET /circuits?infrastructure=bogus -> 400", st == 400, f"status={st}")
st, s = call("GET", "/api/v1/structures/SS01-P04/circuits")
check("GET /structures/SS01-P04/circuits has a jumper", st == 200 and isinstance(s, dict) and len(s.get("jumpers", [])) >= 1,
      f"status={st}")
st, _ = call("GET", "/api/v1/structures/NO-SUCH-POLE/circuits")
check("GET /structures/<unknown>/circuits -> 404", st == 404, f"status={st}")

# 5. GeoServer (optional)
if gs == "connected":
    check("GeoServer reachable (via /health)", True)
    st, lay = call("GET", "/api/v1/gis/layers")
    n = len(lay) if isinstance(lay, list) else 0
    check("GeoServer published layers in workspace", st == 200 and n > 0, f"layers={n}")
else:
    info("GeoServer", f"not reachable (status={gs}). Optional: the app works without it.")

# 6. Frontend (optional)
try:
    with urllib.request.urlopen(a.frontend, timeout=5) as r:
        check("Frontend responds", r.status == 200, a.frontend)
except Exception as e:
    info("Frontend", f"not reachable at {a.frontend} ({type(e).__name__}). Start it with: npm start")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
