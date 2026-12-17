from decimal import Decimal
from typing import Any, Dict, List, Optional, Set
import json

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.controllers.network_controller import _get_val
from app.schemas.circuit import (
    CircuitDetailResponse,
    CircuitListResponse,
    StructureCircuitsResponse,
)
from app.services.circuit_model import (
    build_circuit_model,
    circuit_detail,
    structure_response,
    summaries_from_model,
)

# Optional per-section attributes shown in a circuit's specification block.
# Each entry lists the full column name and the 10-character truncated variant.
_SPEC_COLUMNS = {
    "cores": ("no_of_cores", "x_no_of_co"),
    "cross_section": ("cross_section", "x_cross_se"),
    "conductor_material": ("conductor_material", "x_conducto"),
    "resistance": ("resistance", "x_resistan"),
    "impedance": ("impedance", "x_impedanc"),
    "installation_year": ("installation_year", "x_installa"),
    "route_category": ("route_category", "x_route_ca"),
    "peak_load": ("peak_load", "x_peak_loa"),
    "customers_served": ("customers_served", "x_customer"),
    "normal_breaker_id": ("normal_breaker_id", "x_normal_b"),
    "condition": ("condition_grade", "x_conditio"),
    "remarks": ("remarks", "x_remarks"),
}

_OPEN_STATES = {"OPEN", "TRIPPED", "OFF"}


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (int, float)):
        return value
    s = str(value).strip()
    return s if s and s.lower() not in ("none", "null", "nan") else None


def _to_int(value: Any) -> Optional[int]:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _voltage_kv(value: Any) -> Optional[float]:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v / 1000.0 if v > 50 else v  # some layers store volts


def _require_final_schema() -> str:
    schema = settings.DB_SCHEMA
    if schema != "electrical_final":
        raise HTTPException(
            status_code=501,
            detail="Multi-circuit visualization needs DB_SCHEMA=electrical_final.",
        )
    return schema


def _fetch_lines(db: Session, schema: str) -> List[Dict[str, Any]]:
    rows = db.execute(text(
        f'SELECT *, ST_AsGeoJSON(geom) AS geojson_str, '
        f'ROUND(ST_Length(geom::geography)::numeric, 2) AS calculated_length_m '
        f'FROM "{schema}"."distribution line"'
    )).mappings().all()

    lines = []
    for r in rows:
        line_id = _clean(_get_val(r, "asset_id", "line_id"))
        if not line_id:
            continue
        raw_len = _clean(_get_val(r, "length_m", "length"))
        length_m = float(raw_len) if isinstance(raw_len, (int, float)) and raw_len > 0 else (
            float(r["calculated_length_m"]) if r.get("calculated_length_m") is not None else None)
        attrs = {}
        for key, aliases in _SPEC_COLUMNS.items():
            val = _clean(_get_val(r, *aliases))
            if val is not None:
                attrs[key] = val
        geometry = None
        if r.get("geojson_str"):
            try:
                geometry = json.loads(r["geojson_str"])
            except ValueError:
                geometry = None
        lines.append({
            "line_id": str(line_id),
            "name": _clean(_get_val(r, "name", "asset_name")),
            "from_asset": str(_clean(_get_val(r, "from_asset", "from_junction_id")) or "UNKNOWN"),
            "to_asset": str(_clean(_get_val(r, "to_asset", "to_junction_id")) or "UNKNOWN"),
            "voltage_kv": _voltage_kv(_get_val(r, "voltage_kv", "operating_voltage_kv", "nominal_voltage")),
            "phase": _clean(_get_val(r, "phase", "x_phase")),
            "construction_type": _clean(_get_val(r, "construction_type", "x_construc", "line_type")),
            "conductor": _clean(_get_val(r, "conductor", "conductor_type")),
            "feeder_id": _clean(_get_val(r, "feeder_id", "x_feeder_i")),
            "no_of_circuits": _to_int(_get_val(r, "no_of_circuits", "x_no_of_ci")),
            "length_m": length_m,
            "status": _clean(_get_val(r, "status", "x_operatio")),
            "substation": _clean(_get_val(r, "substation", "x_site_sub")),
            "attributes": attrs,
            "geometry": geometry,
        })
    return lines


def _fetch_poles(db: Session, schema: str) -> List[Dict[str, Any]]:
    rows = db.execute(text(
        f'SELECT *, ST_AsGeoJSON(ST_Centroid(geom)) AS centroid_geojson FROM "{schema}"."pole"'
    )).mappings().all()

    poles = []
    for r in rows:
        pid = _clean(_get_val(r, "asset_id"))
        if not pid:
            continue
        coords = None
        if r.get("centroid_geojson"):
            try:
                coords = json.loads(r["centroid_geojson"]).get("coordinates")
            except ValueError:
                coords = None
        kind = str(_clean(_get_val(r, "pole_type", "structure")) or "Pole")
        poles.append({
            "structure_id": str(pid),
            "name": _clean(_get_val(r, "name", "asset_name")),
            "structure_type": "Tower" if "tower" in kind.lower() else "Pole",
            "voltage_kv": _voltage_kv(_get_val(r, "voltage_kv")),
            "status": _clean(_get_val(r, "status", "x_operatio")),
            "declared_circuits": _to_int(_get_val(r, "no_of_circuits", "x_no_of_ci")),
            "source_line_id": _clean(_get_val(r, "source_device_id", "x_source_d")),
            "target_line_id": _clean(_get_val(r, "target_device_id", "x_target_d")),
            "coordinates": coords,
        })
    return poles


def _fetch_open_switches(db: Session, schema: str, warnings: List[str]) -> Set[str]:
    """Same switch tables and open states that /network/trace uses."""
    open_ids: Set[str] = set()
    for tbl in ("air cb", "Switch", "load breaker Switch"):
        try:
            for r in db.execute(text(f'SELECT * FROM "{schema}"."{tbl}"')).mappings().all():
                state = str(_clean(_get_val(r, "status", "Status")) or "").upper()
                aid = _clean(_get_val(r, "asset_id"))
                if aid and state in _OPEN_STATES:
                    open_ids.add(str(aid))
        except Exception:
            db.rollback()  # a failed statement poisons the Postgres transaction
            warnings.append(f'Could not read switch table "{tbl}"; open switches there are ignored.')
    return open_ids


def _build(db: Session) -> Dict[str, Any]:
    schema = _require_final_schema()
    warnings: List[str] = []
    open_switches = _fetch_open_switches(db, schema, warnings)
    model = build_circuit_model(_fetch_lines(db, schema), _fetch_poles(db, schema), open_switches)
    model["warnings"] = warnings + model["warnings"]
    return model


def get_circuits(
    db: Session, substation_id: str = "all", infrastructure: str = "all"
) -> CircuitListResponse:
    infra = (infrastructure or "all").strip().lower()
    if infra not in ("all", "overhead", "underground", "unspecified"):
        raise HTTPException(
            status_code=400,
            detail="infrastructure must be one of: all, overhead, underground, unspecified.",
        )
    model = _build(db)
    circuits = summaries_from_model(model, substation_id, infra)
    return CircuitListResponse(
        substation_id=substation_id,
        total_circuits=len(circuits),
        total_segments=len({s.line_id for c in circuits for s in c.segments}),  # a shared section counts once
        total_structures=len(model["structures"]),
        circuits=circuits,
        structures=model["structures"],
        warnings=model["warnings"],
    )


def get_circuit_by_id(db: Session, circuit_id: str) -> Optional[CircuitDetailResponse]:
    model = _build(db)
    target = circuit_id.strip().lower()
    for summary in summaries_from_model(model):
        if summary.circuit_id.lower() == target:
            return circuit_detail(summary)
    return None


def get_structure_circuits(db: Session, structure_id: str) -> Optional[StructureCircuitsResponse]:
    model = _build(db)
    return structure_response(model, structure_id, summaries_from_model(model))
