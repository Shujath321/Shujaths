"""Pure circuit-model logic for Multi-Circuit Visualization (no database access).

A circuit is a complete path that carries power from one endpoint to another. The database
has no circuit or jumper tables, so circuits are derived from the 'distribution line' and
'pole' layers by walking the network:

* A path starts at a *source* (a node nothing feeds) and ends at an *end point*:
    - an outgoing group: a busbar / board that feeds two or more terminating outgoing
      feeders (for example LV01A -> the fused outgoing units). The group's outgoing
      feeders are listed as members of the circuit, and
    - a single dead-end node (for example the last pole of a pole line).
  A group that also feeds a longer run (a pole line) ends one circuit *and* the run continues
  as further circuits.
* Circuits that pass through the same line section or pole *share* that infrastructure.
* ``no_of_circuits`` on a section means parallel cables. Every path through such a section
  becomes that many circuits (runs). A run uses run ``min(r, n)`` of each section, so a
  single-cable section is shared by all runs.
* Connectivity comes from a breadth-first trace from the source node(s) over
  ``from_asset`` -> ``to_asset``, stopping at open switches (same rule as /network/trace).
* Jumpers at a pole are derived from each circuit passing through it: a circuit that
  continues through the pole has a THROUGH jumper, one that starts or ends at the pole has a
  TERMINATION.

Everything here works on plain dicts so it can be unit-tested without PostGIS.
"""
import re
from collections import deque, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from app.schemas.circuit import (
    CircuitSegment,
    CircuitSummary,
    CircuitDetailResponse,
    StructureSummary,
    JumperConnection,
    StructureCircuitsResponse,
)

OUT_OF_SERVICE_STATUSES = {
    "OUT OF SERVICE", "OUT-OF-SERVICE", "DECOMMISSIONED", "DISCONNECTED",
    "OFF", "FAULTY", "FAILED", "UNDER MAINTENANCE",
}

MAX_PATHS = 2000  # guard against a heavily meshed network exploding the enumeration
UNASSIGNED = "UNASSIGNED"

_POLE_TAIL = re.compile(r"-P[O0]?(\d+)$")


def norm_id(value: Any) -> str:
    """Normalise an asset id so typos in the source data still join up.

    Upper-cases, drops spaces, fixes the letter-O typo in the site prefix (SSO1 -> SS01)
    and zero-pads pole numbers (SS01-PO5 / SS01-P5 / SS01-P05 -> SS01-P05).
    """
    s = re.sub(r"\s+", "", str(value or "")).upper()
    if s in {"", "UNKNOWN", "NOTAVAILABLE"}:
        return ""
    s = re.sub(r"^SSO(\d)", r"SS0\1", s)
    s = _POLE_TAIL.sub(lambda m: f"-P{int(m.group(1)):02d}", s)
    return s


def _line_key(value: Any) -> str:
    return str(value or "").strip().upper()


def classify_infrastructure(construction_type: Optional[str]) -> str:
    t = (construction_type or "").lower()
    if "underground" in t or "cable" in t:
        return "UNDERGROUND"
    if "overhead" in t:
        return "OVERHEAD"
    return "UNSPECIFIED"


def is_out_of_service(status: Optional[str]) -> bool:
    return str(status or "").strip().upper() in OUT_OF_SERVICE_STATUSES


def _reach(adj: Dict[str, List[Tuple[str, str]]], roots: Set[str], blocked: Set[str]) -> Set[str]:
    """Line ids reachable downstream from roots; open switches are reached but not expanded."""
    seen: Set[str] = set(roots)
    lines: Set[str] = set()
    queue = deque(roots)
    while queue:
        node = queue.popleft()
        if node in blocked and node not in roots:
            continue
        for line_id, nxt in adj.get(node, []):
            lines.add(line_id)
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return lines


# ---------------------------------------------------------------------------------------
# Path enumeration
# ---------------------------------------------------------------------------------------

def _find_paths(lines: List[Dict[str, Any]], warnings: List[str]) -> Dict[str, Any]:
    """Enumerate every source -> end point path of the network (on normalised node ids)."""
    out: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    inn: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    for ln in lines:
        key = _line_key(ln["line_id"])
        u, v = norm_id(ln["from_asset"]), norm_id(ln["to_asset"])
        out[u].append((key, v))
        inn[v].append((key, u))

    nodes = set(out) | set(inn)
    roots = sorted(n for n in nodes if n not in inn)
    leaves = {n for n in nodes if n not in out}

    leaf_children: Dict[str, Set[str]] = defaultdict(set)
    for n in leaves:
        for _, parent in inn[n]:
            leaf_children[parent].add(n)
    groups = {p for p, kids in leaf_children.items() if len(kids) >= 2}
    terminals = set(groups) | {n for n in leaves if not any(p in groups for _, p in inn[n])}

    paths: List[Dict[str, Any]] = []

    def walk(node: str, path_lines: List[str], path_nodes: List[str]) -> None:
        if len(paths) >= MAX_PATHS:
            return
        if node in terminals and path_lines:
            members: List[str] = []
            member_lines: List[str] = []
            if node in groups:
                for key, nxt in out.get(node, []):
                    if nxt in leaves:
                        members.append(nxt)
                        member_lines.append(key)
            paths.append({
                "lines": list(path_lines),
                "nodes": list(path_nodes),
                "members": sorted(members),
                "member_lines": member_lines,
            })
        for key, nxt in out.get(node, []):
            if node in groups and nxt in leaves:
                continue  # group member: belongs to the group's circuit, not a path of its own
            if nxt in path_nodes:
                continue  # loop guard
            walk(nxt, path_lines + [key], path_nodes + [nxt])

    for root in roots:
        walk(root, [], [root])

    if len(paths) >= MAX_PATHS:
        warnings.append(
            f"The network has more than {MAX_PATHS} source-to-end paths; only the first "
            f"{MAX_PATHS} are shown."
        )
    if not roots:
        warnings.append("No source node was found (the network has no unfed start point).")
    elif len(roots) > 1:
        warnings.append(
            "Several source nodes were found (" + ", ".join(roots) + "); every one is "
            "treated as energized. Unmatched endpoint ids in the data can create extra roots."
        )
    return {"paths": paths, "roots": roots, "groups": groups}


def _via_label(path: Dict[str, Any], siblings: List[Dict[str, Any]]) -> Optional[str]:
    """First node where this path differs from the other paths with the same endpoints."""
    shortest = min(len(p["nodes"]) for p in siblings)
    for i in range(1, shortest):
        if len({p["nodes"][i] for p in siblings}) > 1:
            return path["nodes"][i]
    return None


# ---------------------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------------------

def _summarise_status(segs: List[CircuitSegment]) -> str:
    oos = sum(1 for s in segs if is_out_of_service(s.status))
    if oos == len(segs):
        return "OUT OF SERVICE"
    if oos:
        return "PARTIALLY IN SERVICE"
    if any(s.status for s in segs):
        return "IN SERVICE"
    return "UNVERIFIED"


def _summarise_connectivity(segs: List[CircuitSegment]) -> Tuple[str, str]:
    states = [s.connectivity_status for s in segs]
    total = len(states)
    energized = states.count("ENERGIZED")
    if energized == total:
        return "ENERGIZED", f"All {total} section(s) are reached from the source."
    detail = []
    for label in ("DE-ENERGIZED", "OUT OF SERVICE", "UNVERIFIED"):
        n = states.count(label)
        if n:
            detail.append(f"{n} {label.lower()}")
    reason = f"{energized} of {total} section(s) energized; " + ", ".join(detail) + "."
    if energized:
        return "PARTIALLY ENERGIZED", reason
    for label in ("DE-ENERGIZED", "OUT OF SERVICE", "UNVERIFIED"):
        if label in states:
            return label, reason
    return "UNVERIFIED", reason


def _build_summary(meta: Dict[str, Any], segs: List[CircuitSegment],
                   open_switch_nodes: Dict[str, str], order: int) -> CircuitSummary:
    voltages = sorted({s.voltage_kv for s in segs if s.voltage_kv is not None})
    phases = sorted({s.phase for s in segs if s.phase})
    feeders = sorted({s.feeder_id for s in segs if s.feeder_id})
    connectivity, reason = _summarise_connectivity(segs)

    stopped: Set[str] = set()
    for s in segs:
        if s.connectivity_status == "DE-ENERGIZED":
            node = norm_id(s.from_asset)
            if node in open_switch_nodes:
                stopped.add(open_switch_nodes[node])

    structures = sorted({p for s in segs for p in s.supporting_structures})
    return CircuitSummary(
        circuit_id=meta["id"],
        feeder_id=feeders[0] if len(feeders) == 1 else None,
        name=meta["name"],
        voltage_kv=voltages[0] if len(voltages) == 1 else None,
        voltage_levels_kv=voltages,
        phase=phases[0] if len(phases) == 1 else (" / ".join(phases) or None),
        infrastructure_types=sorted({s.infrastructure_type for s in segs}),
        construction_types=sorted({s.construction_type for s in segs if s.construction_type}),
        conductors=sorted({s.conductor for s in segs if s.conductor}),
        max_parallel_circuits=max((s.circuit_count for s in segs), default=1),
        segment_count=len(segs),
        total_length_m=round(sum(s.length_m or 0.0 for s in segs), 2),
        status=_summarise_status(segs),
        connectivity_status=connectivity,
        connectivity_reason=reason,
        source_asset=meta["source"],
        end_asset=meta["end"],
        circuit_run=meta["run"],
        via=meta["via"],
        path_assets=meta["nodes"],
        member_assets=meta["members"],
        stopped_at_open_switches=sorted(stopped),
        supporting_structures=structures,
        display_order=order,
        segments=segs,
    )


# ---------------------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------------------

def build_circuit_model(
    lines: List[Dict[str, Any]],
    poles: List[Dict[str, Any]],
    open_switches: Set[str],
) -> Dict[str, Any]:
    """Build circuits, structures and jumpers from raw line / pole dicts.

    ``lines`` need: line_id, from_asset, to_asset, voltage_kv, geometry and optionally name,
    feeder_id, phase, construction_type, conductor, no_of_circuits, length_m, status,
    substation, attributes. ``poles`` need: structure_id and optionally name, structure_type,
    voltage_kv, status, declared_circuits, source_line_id, target_line_id, coordinates.
    ``open_switches`` are asset ids whose status is OPEN / TRIPPED / OFF.
    """
    warnings: List[str] = []
    open_nodes = {norm_id(s): s for s in open_switches}

    # ---- connectivity -------------------------------------------------------------------
    adj_all: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    adj_active: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    to_nodes: Set[str] = set()
    from_nodes: Set[str] = set()
    for ln in lines:
        u, v = norm_id(ln["from_asset"]), norm_id(ln["to_asset"])
        key = _line_key(ln["line_id"])
        adj_all[u].append((key, v))
        if not is_out_of_service(ln.get("status")):
            adj_active[u].append((key, v))
        from_nodes.add(u)
        to_nodes.add(v)

    conn_roots = {n for n in from_nodes if n not in to_nodes}
    energized = _reach(adj_active, conn_roots, set(open_nodes))
    potential = _reach(adj_all, conn_roots, set())

    # ---- circuits: source -> end point paths -----------------------------------------------
    found = _find_paths(lines, warnings)
    count_of = {_line_key(ln["line_id"]): max(1, int(ln.get("no_of_circuits") or 1)) for ln in lines}

    by_ends: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for path in found["paths"]:
        by_ends[(path["nodes"][0], path["nodes"][-1])].append(path)

    circuits: List[Dict[str, Any]] = []
    for (src, end), plist in sorted(by_ends.items()):
        plist.sort(key=lambda p: p["lines"])
        for pi, path in enumerate(plist, 1):
            via = _via_label(path, plist) if len(plist) > 1 else None
            runs = max(count_of[k] for k in path["lines"])
            for r in range(1, runs + 1):
                cid = f"{src}>{end}"
                if len(plist) > 1:
                    cid += f"|p{pi}"
                if runs > 1:
                    cid += f"|r{r}"
                name = f"{src} → {end}"
                if via:
                    name += f" via {via}"
                if runs > 1:
                    name += f" (run {r})"
                circuits.append({
                    "id": cid, "name": name, "source": src, "end": end, "run": r, "via": via,
                    "nodes": path["nodes"], "path_lines": path["lines"],
                    "lines": path["lines"] + path["member_lines"],
                    "members": path["members"],
                })

    covered = {k for c in circuits for k in c["lines"]}
    leftover = [_line_key(ln["line_id"]) for ln in lines if _line_key(ln["line_id"]) not in covered]
    if leftover:
        warnings.append(
            f"{len(leftover)} line section(s) are not on any source-to-end path "
            f"({', '.join(leftover[:5])}{'…' if len(leftover) > 5 else ''}); they are listed "
            f"under {UNASSIGNED}."
        )
        circuits.append({
            "id": UNASSIGNED, "name": "Sections not on any source-to-end path", "source": None,
            "end": None, "run": 1, "via": None, "nodes": [], "path_lines": [],
            "lines": leftover, "members": [],
        })

    circuits_by_line: Dict[str, List[str]] = defaultdict(list)
    for c in circuits:
        for k in c["lines"]:
            circuits_by_line[k].append(c["id"])

    # ---- structures: which sections attach where -----------------------------------------
    attach: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: {"in": [], "out": []})
    for ln in lines:
        key = _line_key(ln["line_id"])
        attach[norm_id(ln["from_asset"])]["out"].append(key)
        attach[norm_id(ln["to_asset"])]["in"].append(key)

    known_line_keys = {_line_key(ln["line_id"]) for ln in lines}
    pole_lines: Dict[str, Dict[str, List[str]]] = {}
    for p in poles:
        pid = norm_id(p["structure_id"])
        att = {"in": list(attach[pid]["in"]), "out": list(attach[pid]["out"])}
        src, tgt = _line_key(p.get("source_line_id")), _line_key(p.get("target_line_id"))
        if src in known_line_keys and src not in att["in"] and src not in att["out"]:
            att["in"].append(src)
        if tgt in known_line_keys and tgt not in att["in"] and tgt not in att["out"]:
            att["out"].append(tgt)
        pole_lines[pid] = att

    pole_ids_by_line: Dict[str, List[str]] = defaultdict(list)
    for p in poles:
        pid = norm_id(p["structure_id"])
        for key in pole_lines[pid]["in"] + pole_lines[pid]["out"]:
            pole_ids_by_line[key].append(p["structure_id"])

    # ---- segments (one per physical section) ---------------------------------------------
    base_segments: Dict[str, CircuitSegment] = {}
    for ln in lines:
        key = _line_key(ln["line_id"])
        if is_out_of_service(ln.get("status")):
            conn = "OUT OF SERVICE"
        elif key in energized:
            conn = "ENERGIZED"
        elif key in potential:
            conn = "DE-ENERGIZED"
        else:
            conn = "UNVERIFIED"
        base_segments[key] = CircuitSegment(
            line_id=str(ln["line_id"]),
            name=ln.get("name"),
            circuit_id="",
            feeder_id=ln.get("feeder_id"),
            from_asset=str(ln["from_asset"]),
            to_asset=str(ln["to_asset"]),
            voltage_kv=ln.get("voltage_kv"),
            phase=ln.get("phase"),
            construction_type=ln.get("construction_type"),
            infrastructure_type=classify_infrastructure(ln.get("construction_type")),
            conductor=ln.get("conductor"),
            circuit_count=count_of[key],
            length_m=ln.get("length_m"),
            status=ln.get("status"),
            connectivity_status=conn,
            supporting_structures=sorted(set(pole_ids_by_line.get(key, []))),
            attributes=dict(ln.get("attributes") or {}),
            geometry=ln.get("geometry"),
        )

    seg_substation = {_line_key(ln["line_id"]): ln.get("substation") for ln in lines}

    grouped: Dict[str, List[CircuitSegment]] = {}
    meta: Dict[str, Dict[str, Any]] = {}
    for c in circuits:
        meta[c["id"]] = c
        grouped[c["id"]] = [
            base_segments[k].model_copy(update={
                "circuit_id": c["id"],
                "circuit_run": c["run"],
                "circuits": circuits_by_line[k],
            })
            for k in c["lines"]
        ]
    ordered_ids = sorted(grouped, key=lambda cid: (cid == UNASSIGNED, cid))

    # ---- jumpers and structure summaries, derived from the circuits through each pole ----------
    node_index = {c["id"]: {n: i for i, n in enumerate(c["nodes"])} for c in circuits}
    structures: List[StructureSummary] = []
    jumpers: Dict[str, List[JumperConnection]] = {}

    def jumper_status(segs: List[CircuitSegment]) -> str:
        if all(s.connectivity_status == "ENERGIZED" for s in segs):
            return "CONNECTED"
        if any(s.connectivity_status in ("DE-ENERGIZED", "OUT OF SERVICE") for s in segs):
            return "DISCONNECTED"
        return "UNVERIFIED"

    for p in poles:
        pid = norm_id(p["structure_id"])
        src_key, tgt_key = _line_key(p.get("source_line_id")), _line_key(p.get("target_line_id"))
        pole_jumpers: List[JumperConnection] = []
        through: List[str] = []
        for cid in ordered_ids:
            c = meta[cid]
            if cid == UNASSIGNED:
                continue
            idx = node_index[cid].get(pid)
            if idx is not None:
                prev_key = c["path_lines"][idx - 1] if idx > 0 else None
                next_key = c["path_lines"][idx] if idx < len(c["path_lines"]) else None
            else:  # pole not a node of this path: fall back to the lines the pole record links to
                prev_key = src_key if src_key in c["path_lines"] else None
                next_key = tgt_key if tgt_key in c["path_lines"] else None
                if prev_key is None and next_key is None:
                    continue
            through.append(cid)
            a_key, b_key = (prev_key, next_key) if prev_key else (next_key, None)
            a = base_segments[a_key]
            b = base_segments[b_key] if (prev_key and next_key) else None
            side = None if b else ("INCOMING" if prev_key else "OUTGOING")
            pole_jumpers.append(JumperConnection(
                jumper_id=f"JMP-{p['structure_id']}-{len(pole_jumpers) + 1:02d}",
                circuit_id=cid,
                circuit_run=c["run"],
                kind="THROUGH" if b else "TERMINATION",
                termination_side=side,
                from_line_id=a.line_id,
                to_line_id=b.line_id if b else None,
                from_asset=a.from_asset,
                to_asset=(b.to_asset if b else a.to_asset),
                status=jumper_status([a] + ([b] if b else [])),
            ))
        jumpers[pid] = pole_jumpers

        declared = p.get("declared_circuits")
        structures.append(StructureSummary(
            structure_id=p["structure_id"],
            name=p.get("name"),
            structure_type=p.get("structure_type") or "Pole",
            voltage_kv=p.get("voltage_kv"),
            status=p.get("status"),
            declared_circuits=declared,
            circuit_count=len(through),
            circuit_ids=through,
            coordinates=p.get("coordinates"),
        ))
        if declared is not None and len(through) < declared:
            warnings.append(
                f"{p['structure_id']}: no_of_circuits={declared} but only {len(through)} "
                "circuit(s) pass through it in the line data."
            )

    return {
        "segments": list(base_segments.values()),
        "seg_substation": seg_substation,
        "grouped": {cid: grouped[cid] for cid in ordered_ids},
        "meta": meta,
        "order": {cid: i for i, cid in enumerate(ordered_ids)},
        "structures": structures,
        "jumpers": jumpers,
        "open_nodes": open_nodes,
        "roots": found["roots"],
        "warnings": warnings,
    }


def summaries_from_model(
    model: Dict[str, Any],
    substation_id: str = "all",
    infrastructure: str = "all",
) -> List[CircuitSummary]:
    """Circuit summaries, optionally limited to a substation and/or an infrastructure type.

    Connectivity was already computed on the whole network, so filtering never changes it.
    """
    want = (infrastructure or "all").strip().upper()
    sub = (substation_id or "all").strip().lower()
    summaries: List[CircuitSummary] = []
    for cid, segs in model["grouped"].items():
        kept = []
        for s in segs:
            if want not in ("ALL", "") and s.infrastructure_type != want:
                continue
            if sub != "all":
                row_sub = str(model["seg_substation"].get(_line_key(s.line_id)) or "").lower()
                if row_sub != sub and not s.line_id.lower().startswith(sub):
                    continue
            kept.append(s)
        if kept:
            summaries.append(_build_summary(model["meta"][cid], kept, model["open_nodes"], model["order"][cid]))
    return summaries


def circuit_detail(summary: CircuitSummary) -> CircuitDetailResponse:
    """Aggregate specification block shown when a circuit is selected."""
    segs = summary.segments
    spec: Dict[str, Any] = {
        "source": summary.source_asset,
        "end": summary.end_asset,
        "route": " → ".join(summary.path_assets) if summary.path_assets else None,
        "outgoing_feeders": summary.member_assets,
        "voltage_levels_kv": summary.voltage_levels_kv,
        "phase": summary.phase,
        "construction_types": summary.construction_types,
        "conductors": summary.conductors,
        "parallel_runs": summary.max_parallel_circuits,
        "circuit_run": summary.circuit_run,
        "section_count": summary.segment_count,
        "total_length_m": summary.total_length_m,
    }
    # Distinct values of the optional per-section attributes (cores, cross section, ...)
    extras: Dict[str, Set[Any]] = defaultdict(set)
    for s in segs:
        for k, v in s.attributes.items():
            if k != "feeder_inferred":
                extras[k].add(v)
    for k, vals in sorted(extras.items()):
        spec[k] = sorted(vals, key=str)
    return CircuitDetailResponse(**summary.model_dump(), specifications=spec)


def structure_response(
    model: Dict[str, Any], structure_id: str, circuits: List[CircuitSummary]
) -> Optional[StructureCircuitsResponse]:
    pid = norm_id(structure_id)
    match = next((s for s in model["structures"] if norm_id(s.structure_id) == pid), None)
    if match is None:
        return None
    wanted = set(match.circuit_ids)
    return StructureCircuitsResponse(
        structure=match,
        circuits=[c for c in circuits if c.circuit_id in wanted],
        jumpers=model["jumpers"].get(pid, []),
        warnings=[w for w in model["warnings"] if w.startswith(match.structure_id)],
    )
