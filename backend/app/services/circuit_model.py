"""Pure circuit-model logic for Multi-Circuit Visualization (no database access).

The database has no circuit or jumper tables, so circuits are derived from the
'distribution line' and 'pole' layers:

* A circuit is the set of line sections that share a ``feeder_id`` and a voltage level
  (``<feeder_id>@<kV>kV``). Sections with no feeder inherit it from their neighbours when
  every neighbour at the same voltage agrees; otherwise they stay ``UNASSIGNED``.
* ``no_of_circuits`` on a section means that many parallel runs share the same route.
* Connectivity comes from a breadth-first trace from the source node(s) over
  ``from_asset`` -> ``to_asset``, stopping at open switches (same rule as /network/trace).
* Jumpers at a pole are derived from the sections that meet at the pole.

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

_POLE_TAIL = re.compile(r"-P[O0]?(\d+)$")


def norm_id(value: Any) -> str:
    """Normalise an asset id so typos in the source data still join up.

    Upper-cases, drops spaces, fixes the letter-O typo in the site prefix (SSO1 -> SS01)
    and zero-pads pole numbers (SS01-PO5 / SS01-P5 / SS01-P05 -> SS01-P05).
    """
    s = re.sub(r"\s+", "", str(value or "")).upper()
    s = re.sub(r"^SSO(\d)", r"SS0\1", s)
    s = _POLE_TAIL.sub(lambda m: f"-P{int(m.group(1)):02d}", s)
    return s


def _line_key(value: Any) -> str:
    return str(value or "").strip().upper()


def fmt_kv(v: Optional[float]) -> str:
    if v is None:
        return "?"
    return f"{v:g}"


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


def _infer_missing_feeders(lines: List[Dict[str, Any]]) -> int:
    """Give feeder-less sections the feeder of their neighbours when all neighbours agree."""
    by_node: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        by_node[norm_id(ln["from_asset"])].append(ln)
        by_node[norm_id(ln["to_asset"])].append(ln)

    inferred = 0
    changed = True
    while changed:
        changed = False
        for ln in lines:
            if ln.get("feeder_id"):
                continue
            feeders = set()
            for node in (norm_id(ln["from_asset"]), norm_id(ln["to_asset"])):
                for other in by_node[node]:
                    if other is ln or not other.get("feeder_id"):
                        continue
                    if other.get("voltage_kv") == ln.get("voltage_kv"):
                        feeders.add(other["feeder_id"])
            if len(feeders) == 1:
                ln["feeder_id"] = feeders.pop()
                ln["feeder_inferred"] = True
                inferred += 1
                changed = True
    return inferred


def _summarise_status(segs: List[CircuitSegment]) -> str:
    oos = sum(1 for s in segs if is_out_of_service(s.status))
    if oos == len(segs):
        return "OUT OF SERVICE"
    if oos:
        return "PARTIALLY IN SERVICE"
    if any(s.status for s in segs):
        return "IN SERVICE"
    return "UNKNOWN"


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


def _build_summary(circuit_id: str, segs: List[CircuitSegment], open_switch_nodes: Dict[str, str],
                   order: int) -> CircuitSummary:
    feeder, _, _ = circuit_id.partition("@")
    voltages = {s.voltage_kv for s in segs if s.voltage_kv is not None}
    phases = sorted({s.phase for s in segs if s.phase})
    connectivity, reason = _summarise_connectivity(segs)

    stopped: Set[str] = set()
    for s in segs:
        if s.connectivity_status == "DE-ENERGIZED":
            node = norm_id(s.from_asset)
            if node in open_switch_nodes:
                stopped.add(open_switch_nodes[node])

    structures = sorted({p for s in segs for p in s.supporting_structures})
    return CircuitSummary(
        circuit_id=circuit_id,
        feeder_id=None if feeder == "UNASSIGNED" else feeder,
        name=circuit_id,
        voltage_kv=next(iter(voltages)) if len(voltages) == 1 else None,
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
        source_asset=None,
        stopped_at_open_switches=sorted(stopped),
        supporting_structures=structures,
        display_order=order,
        segments=segs,
    )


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
    lines = [dict(ln) for ln in lines]  # inference below mutates the dicts
    inferred = _infer_missing_feeders(lines)
    if inferred:
        warnings.append(
            f"{inferred} line section(s) have no feeder_id; the feeder was inferred from "
            "neighbouring sections at the same voltage."
        )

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

    roots = {n for n in from_nodes if n not in to_nodes}
    if len(roots) > 1:
        warnings.append(
            "Several source nodes were found (" + ", ".join(sorted(roots)) + "); every one is "
            "treated as energized. Unmatched endpoint ids in the data can create extra roots."
        )
    energized = _reach(adj_active, roots, set(open_nodes))
    potential = _reach(adj_all, roots, set())

    # ---- structures: which sections attach where ----------------------------------------
    attach: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: {"in": [], "out": []})
    for ln in lines:
        key = _line_key(ln["line_id"])
        attach[norm_id(ln["from_asset"])]["out"].append(key)
        attach[norm_id(ln["to_asset"])]["in"].append(key)

    pole_lines: Dict[str, Dict[str, List[str]]] = {}
    known_line_keys = {_line_key(ln["line_id"]) for ln in lines}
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
    pole_display: Dict[str, str] = {}
    for p in poles:
        pid = norm_id(p["structure_id"])
        pole_display[pid] = p["structure_id"]
        for key in pole_lines[pid]["in"] + pole_lines[pid]["out"]:
            pole_ids_by_line[key].append(p["structure_id"])

    # ---- segments ------------------------------------------------------------------------
    segments: List[CircuitSegment] = []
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

        v = ln.get("voltage_kv")
        circuit_id = f"{ln.get('feeder_id') or 'UNASSIGNED'}@{fmt_kv(v)}kV"
        attrs = dict(ln.get("attributes") or {})
        if ln.get("feeder_inferred"):
            attrs["feeder_inferred"] = True
        segments.append(CircuitSegment(
            line_id=str(ln["line_id"]),
            name=ln.get("name"),
            circuit_id=circuit_id,
            from_asset=str(ln["from_asset"]),
            to_asset=str(ln["to_asset"]),
            voltage_kv=v,
            phase=ln.get("phase"),
            construction_type=ln.get("construction_type"),
            infrastructure_type=classify_infrastructure(ln.get("construction_type")),
            conductor=ln.get("conductor"),
            circuit_count=max(1, int(ln.get("no_of_circuits") or 1)),
            length_m=ln.get("length_m"),
            status=ln.get("status"),
            connectivity_status=conn,
            supporting_structures=sorted(set(pole_ids_by_line.get(key, []))),
            attributes=attrs,
            geometry=ln.get("geometry"),
        ))

    seg_by_key = {_line_key(s.line_id): s for s in segments}
    seg_substation = {_line_key(ln["line_id"]): ln.get("substation") for ln in lines}

    # ---- structures + jumpers ------------------------------------------------------------
    structures: List[StructureSummary] = []
    jumpers: Dict[str, List[JumperConnection]] = {}
    for p in poles:
        pid = norm_id(p["structure_id"])
        att = pole_lines[pid]
        runs: Dict[Tuple[str, int], Dict[str, List[CircuitSegment]]] = defaultdict(
            lambda: {"in": [], "out": []})
        for side in ("in", "out"):
            for key in att[side]:
                seg = seg_by_key[key]
                for k in range(1, seg.circuit_count + 1):
                    runs[(seg.circuit_id, k)][side].append(seg)

        run_ids = []
        pole_jumpers: List[JumperConnection] = []
        for (cid, k), sides in sorted(runs.items()):
            multi = any(s.circuit_count > 1 for s in sides["in"] + sides["out"])
            run_ids.append(f"{cid}#{k}" if multi else cid)
            if sides["in"] and sides["out"]:
                pairs = [(a, b, "THROUGH", None) for a in sides["in"] for b in sides["out"]]
            else:
                pairs = ([(s, None, "TERMINATION", "INCOMING") for s in sides["in"]]
                         + [(s, None, "TERMINATION", "OUTGOING") for s in sides["out"]])
            for a, b, kind, side in pairs:
                segs_in_jumper = [a] + ([b] if b else [])
                if all(s.connectivity_status == "ENERGIZED" for s in segs_in_jumper):
                    status = "CONNECTED"
                elif any(s.connectivity_status in ("DE-ENERGIZED", "OUT OF SERVICE")
                         for s in segs_in_jumper):
                    status = "DISCONNECTED"
                else:
                    status = "UNVERIFIED"
                pole_jumpers.append(JumperConnection(
                    jumper_id=f"JMP-{p['structure_id']}-{len(pole_jumpers) + 1:02d}",
                    circuit_id=cid,
                    circuit_run=k,
                    kind=kind,
                    termination_side=side,
                    from_line_id=a.line_id,
                    to_line_id=b.line_id if b else None,
                    from_asset=a.from_asset,
                    to_asset=(b.to_asset if b else a.to_asset),
                    status=status,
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
            circuit_count=len(runs),
            circuit_ids=run_ids,
            coordinates=p.get("coordinates"),
        ))
        if declared is not None and declared != len(runs):
            warnings.append(
                f"{p['structure_id']}: no_of_circuits={declared} but {len(runs)} circuit run(s) "
                "are attached in the line data."
            )

    # ---- circuits ------------------------------------------------------------------------
    grouped: Dict[str, List[CircuitSegment]] = defaultdict(list)
    for s in segments:
        grouped[s.circuit_id].append(s)
    ordered_ids = sorted(grouped, key=lambda c: (c.startswith("UNASSIGNED"), c))

    return {
        "segments": segments,
        "seg_substation": seg_substation,
        "grouped": {cid: grouped[cid] for cid in ordered_ids},
        "order": {cid: i for i, cid in enumerate(ordered_ids)},
        "structures": structures,
        "jumpers": jumpers,
        "open_nodes": open_nodes,
        "roots": sorted(roots),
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
            summary = _build_summary(cid, kept, model["open_nodes"], model["order"][cid])
            summary.source_asset = model["roots"][0] if len(model["roots"]) == 1 else None
            summaries.append(summary)
    return summaries


def circuit_detail(summary: CircuitSummary) -> CircuitDetailResponse:
    """Aggregate specification block shown when a circuit is selected."""
    segs = summary.segments
    spec: Dict[str, Any] = {
        "voltage_kv": summary.voltage_kv,
        "phase": summary.phase,
        "construction_types": summary.construction_types,
        "conductors": summary.conductors,
        "parallel_circuits": summary.max_parallel_circuits,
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
    wanted = {cid.split("#")[0] for cid in match.circuit_ids}
    return StructureCircuitsResponse(
        structure=match,
        circuits=[c for c in circuits if c.circuit_id in wanted],
        jumpers=model["jumpers"].get(pid, []),
        warnings=[w for w in model["warnings"] if w.startswith(match.structure_id)],
    )
