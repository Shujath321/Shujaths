from typing import List, Optional, Dict, Any, Set
from collections import deque
import json
from sqlalchemy.orm import Session
from sqlalchemy import text
from fastapi import HTTPException
from app.config import settings
from app.services import geoserver_service
from app.schemas.electrical import (
    DeviceResponse,
    DeviceDetailResponse,
    LineResponse,
    JunctionResponse,
    TraceRequest,
    TraceResponse,
    SwitchToggleRequest,
    SwitchToggleResponse,
    SubstationAssetSummary,
    SubstationResponse,
    SubstationComponentItem,
    SubstationComponentsResponse,
)


def _get_val(row: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in row and row[k] is not None:
            return row[k]
    lower_map = {str(k).lower(): v for k, v in row.items()}
    for k in keys:
        if k.lower() in lower_map and lower_map[k.lower()] is not None:
            return lower_map[k.lower()]
    return default


def _parse_geojson_coords(geojson_str: Optional[str]) -> Optional[Any]:
    if not geojson_str:
        return None
    try:
        gj = json.loads(geojson_str)
        if not gj:
            return None
        g_type = gj.get("type")
        coords = gj.get("coordinates")
        if g_type == "MultiLineString" and coords and len(coords) == 1:
            return coords[0]
        return coords
    except Exception:
        return None


def get_all_devices(db: Session) -> List[DeviceResponse]:
    schema = settings.DB_SCHEMA

    if schema == "electrical_final":
        devices: List[DeviceResponse] = []
        specs = [
            ("distribution Transformer", "Distribution Transformer", 11.0),
            ("air cb", "Circuit Breaker", 0.415),
            ("breaker", "Circuit Breaker", 0.415),
            ("Switch", "Air-Break Switch", 11.0),
            ("load breaker Switch", "Load Break Switch", 0.415),
            ("fuse", "Protection Fuse", 11.0),
        ]

        for tbl, dev_type, default_v in specs:
            try:
                query = text(f'SELECT *, ST_AsGeoJSON(ST_Centroid(geom)) as gj_centroid FROM "electrical_final"."{tbl}"')
                rows = db.execute(query).mappings().all()
                for r in rows:
                    asset_id = str(_get_val(r, "asset_id", "device_id", default=""))
                    if not asset_id:
                        continue

                    # Point coordinates from PostGIS Centroid
                    coords = None
                    gj_raw = r.get("gj_centroid")
                    if gj_raw:
                        try:
                            gj = json.loads(gj_raw)
                            coords = gj.get("coordinates") if gj else None
                        except Exception:
                            coords = None

                    # Voltages (HV and LV)
                    hv_val = _get_val(r, "hv_kv", "voltage_kv", "nominal_voltage_kv")
                    hv_kv = float(hv_val) if hv_val is not None else default_v

                    lv_val = _get_val(r, "lv_v", "lv_kv")
                    lv_kv = (float(lv_val) / 1000.0 if float(lv_val) > 50 else float(lv_val)) if lv_val is not None else None
                    nominal_v = hv_kv

                    # Capacity & Ratings (kVA for transformers, Amperes for breakers/switches)
                    kva_val = _get_val(r, "rated_kva", "kva")
                    rated_kva = float(kva_val) if kva_val is not None and float(kva_val) > 0 else None

                    rating_a_val = _get_val(r, "rating_a", "current_rating_a")
                    rating_a = float(rating_a_val) if rating_a_val is not None and float(rating_a_val) > 0 else None

                    z_val = _get_val(r, "impedance_", "impedance_pct", "z_pct")
                    impedance_percent = float(z_val) if z_val is not None else None

                    subtype = _get_val(r, "DeviceType", "device_cla", "subtype", "poles")
                    subtype_str = str(subtype).strip() if subtype is not None and str(subtype).strip() else None

                    status_val = _get_val(r, "status", "Status", "x_operatio", default="IN SERVICE")
                    status_str = str(status_val).strip() if status_val is not None else "IN SERVICE"

                    cond_val = _get_val(r, "x_conditio", "condition")
                    condition = str(cond_val).strip() if cond_val is not None and str(cond_val).strip() else None

                    rem_val = _get_val(r, "remarks", "x_remarks")
                    remarks = str(rem_val).strip() if rem_val is not None and str(rem_val).strip() else None

                    sub_val = _get_val(r, "substation", "x_site_sub", default="SS01")
                    substation = str(sub_val).strip() if sub_val is not None and str(sub_val).strip() else "SS01"

                    devices.append(
                        DeviceResponse(
                            device_id=asset_id,
                            name=str(_get_val(r, "name", "asset_id", default=asset_id)),
                            device_type=dev_type,
                            subtype=subtype_str,
                            substation=substation,
                            nominal_voltage_kv=nominal_v,
                            hv_kv=hv_kv,
                            lv_kv=lv_kv,
                            rated_kva=rated_kva,
                            rating_a=rating_a,
                            impedance_percent=impedance_percent,
                            status=status_str,
                            condition=condition,
                            remarks=remarks,
                            coordinates=coords,
                        )
                    )
            except Exception:
                continue

        return devices

    else:
        query = text('SELECT *, ST_AsGeoJSON(ST_Centroid(geometry)) as gj_centroid FROM "electrical"."electric_devices"')
        devices = []
        for r in db.execute(query).mappings().all():
            asset_id = str(_get_val(r, "device_id", default=""))
            if not asset_id:
                continue
            coords = None
            if r.get("gj_centroid"):
                try:
                    coords = json.loads(r["gj_centroid"]).get("coordinates")
                except Exception:
                    coords = None
            v = float(_get_val(r, "nominal_voltage_kv", default=11.0) or 11.0)
            devices.append(
                DeviceResponse(
                    device_id=asset_id,
                    name=str(_get_val(r, "device_name", default=asset_id)),
                    device_type=str(_get_val(r, "device_type", default="Device")),
                    subtype=None,
                    substation="SS01",
                    nominal_voltage_kv=v,
                    hv_kv=v,
                    lv_kv=None,
                    rated_kva=None,
                    rating_a=None,
                    impedance_percent=None,
                    status=str(_get_val(r, "status", default="IN SERVICE")),
                    condition=None,
                    remarks=None,
                    coordinates=coords,
                )
            )
        return devices


def get_device_by_id(db: Session, device_id: str) -> Optional[DeviceDetailResponse]:
    clean_id = device_id.strip()
    schema = settings.DB_SCHEMA

    if schema == "electrical_final":
        tables = [
            ("distribution Transformer", "Distribution Transformer"),
            ("air cb", "Air Circuit Breaker"),
            ("breaker", "Circuit Breaker"),
            ("Switch", "Air-Break Switch"),
            ("load breaker Switch", "Load Break Switch"),
            ("fuse", "Protection Fuse"),
        ]

        for tbl, dev_type in tables:
            try:
                query = text(f"""
                    SELECT *,
                           ST_AsGeoJSON(geom)::json as geojson,
                           ST_AsGeoJSON(ST_Centroid(geom))::json as geojson_centroid,
                           ROUND(ST_X(ST_Centroid(geom))::numeric, 7) as longitude,
                           ROUND(ST_Y(ST_Centroid(geom))::numeric, 7) as latitude
                    FROM "{schema}"."{tbl}"
                    WHERE LOWER(asset_id) = LOWER(:device_id)
                    LIMIT 1
                """)
                row = db.execute(query, {"device_id": clean_id}).mappings().first()
                if row:
                    data = dict(row)
                    data["device_type"] = dev_type
                    data["table_name"] = tbl

                    # Remove raw geometry object if non-serializable
                    if "geom" in data and not isinstance(data["geom"], (dict, str, list)):
                        del data["geom"]

                    coords = None
                    if data.get("geojson_centroid"):
                        coords = data["geojson_centroid"].get("coordinates")
                    data["coordinates"] = coords
                    data["device_id"] = data.get("asset_id")

                    # Normalize numeric float fields if needed
                    for num_col in ["rated_kva", "hv_kv", "lv_v", "impedance_", "rating_a", "voltage_kv", "fault_leve", "hv_amps", "lv_amps", "longitude", "latitude"]:
                        if data.get(num_col) is not None:
                            try:
                                data[num_col] = float(data[num_col])
                            except Exception:
                                pass

                    # Ensure standard status / nominal_voltage aliases
                    if "status" not in data or data["status"] is None:
                        data["status"] = data.get("Status") or "IN SERVICE"

                    if "voltage_kv" in data and data["voltage_kv"] is not None:
                        data["nominal_voltage_kv"] = data["voltage_kv"]
                    elif "hv_kv" in data and data["hv_kv"] is not None:
                        data["nominal_voltage_kv"] = data["hv_kv"]

                    if "impedance_" in data and data["impedance_"] is not None:
                        data["impedance_percent"] = data["impedance_"]

                    return DeviceDetailResponse(**data)
            except Exception:
                continue

    # Fallback for old schema or if table lookup missed
    all_devices = get_all_devices(db)
    for dev in all_devices:
        if dev.device_id.lower() == clean_id.lower():
            dev_dict = dev.model_dump()
            dev_dict["asset_id"] = dev.device_id
            if dev.coordinates and len(dev.coordinates) == 2:
                dev_dict["longitude"] = float(dev.coordinates[0])
                dev_dict["latitude"] = float(dev.coordinates[1])
            return DeviceDetailResponse(**dev_dict)

    return None


def get_all_lines(db: Session) -> List[LineResponse]:
    schema = settings.DB_SCHEMA

    if schema == "electrical_final":
        query = text(
            'SELECT *, ST_AsGeoJSON(geom) AS geojson_str, '
            'ROUND(ST_Length(geom::geography)::numeric, 2) AS calculated_length_m '
            'FROM "electrical_final"."distribution line"'
        )
        lines = []
        for r in db.execute(query).mappings().all():
            line_id = str(_get_val(r, "asset_id", "line_id", default=""))
            if not line_id:
                continue
            v = float(_get_val(r, "voltage_kv", "operating_voltage_kv", default=11.0) or 11.0)
            coords = _parse_geojson_coords(r.get("geojson_str"))

            raw_len = _get_val(r, "length_m", "length")
            calc_len = r.get("calculated_length_m")
            length_m = float(raw_len) if raw_len is not None and float(raw_len) > 0 else (float(calc_len) if calc_len is not None else None)

            feeder_val = _get_val(r, "x_feeder_i", "feeder_id", "feeder")
            feeder_id = str(feeder_val).strip() if feeder_val is not None and str(feeder_val).strip() else None

            construc_val = _get_val(r, "x_construc", "construction_type", "line_type")
            construction_type = str(construc_val).strip() if construc_val is not None and str(construc_val).strip() else None

            phase_val = _get_val(r, "x_phase", "phase")
            phase = str(phase_val).strip() if phase_val is not None and str(phase_val).strip() else None

            status_val = _get_val(r, "status", "x_operatio")
            status = str(status_val).strip() if status_val is not None and str(status_val).strip() else None

            cond_val = _get_val(r, "x_conditio", "condition")
            condition = str(cond_val).strip() if cond_val is not None and str(cond_val).strip() else None

            rem_val = _get_val(r, "remarks", "x_remarks")
            remarks = str(rem_val).strip() if rem_val is not None and str(rem_val).strip() else None

            sub_val = _get_val(r, "substation", "x_site_sub")
            substation = str(sub_val).strip() if sub_val is not None and str(sub_val).strip() else "SS01"

            cond_type_val = _get_val(r, "conductor", "conductor_type")
            conductor_type = str(cond_type_val).strip() if cond_type_val is not None and str(cond_type_val).strip() else None

            lines.append(
                LineResponse(
                    line_id=line_id,
                    line_name=str(_get_val(r, "name", default=line_id)),
                    feeder_id=feeder_id,
                    from_asset=str(_get_val(r, "from_asset", "from_junction_id", default="UNKNOWN")),
                    to_asset=str(_get_val(r, "to_asset", "to_junction_id", default="UNKNOWN")),
                    operating_voltage_kv=v,
                    phase=phase,
                    construction_type=construction_type,
                    conductor_type=conductor_type,
                    length_m=length_m,
                    status=status,
                    condition=condition,
                    remarks=remarks,
                    substation=substation,
                    coordinates=coords,
                )
            )
        return lines
    else:
        query = text(
            'SELECT *, ST_AsGeoJSON(geometry) AS geojson_str, '
            'ROUND(ST_Length(geometry::geography)::numeric, 2) AS calculated_length_m '
            'FROM "electrical"."electric_lines"'
        )
        lines = []
        for r in db.execute(query).mappings().all():
            line_id = str(_get_val(r, "line_id", default=""))
            if not line_id:
                continue
            v = float(_get_val(r, "operating_voltage_kv", default=11.0) or 11.0)
            coords = _parse_geojson_coords(r.get("geojson_str"))
            raw_len = _get_val(r, "length_m")
            calc_len = r.get("calculated_length_m")
            length_m = float(raw_len) if raw_len is not None and float(raw_len) > 0 else (float(calc_len) if calc_len is not None else None)

            lines.append(
                LineResponse(
                    line_id=line_id,
                    line_name=str(_get_val(r, "line_name", default=line_id)),
                    feeder_id=None,
                    from_asset=str(_get_val(r, "from_junction_id", default="UNKNOWN")),
                    to_asset=str(_get_val(r, "to_junction_id", default="UNKNOWN")),
                    operating_voltage_kv=v,
                    phase=None,
                    construction_type=None,
                    conductor_type=str(_get_val(r, "conductor_type", default="")) or None,
                    length_m=length_m,
                    status=str(_get_val(r, "status", default="IN SERVICE")),
                    condition=None,
                    remarks=None,
                    substation="SS01",
                    coordinates=coords,
                )
            )
        return lines


def get_all_junctions(db: Session) -> List[JunctionResponse]:
    schema = settings.DB_SCHEMA

    if schema == "electrical_final":
        junctions: List[JunctionResponse] = []

        # 1. Busbars
        try:
            for r in db.execute(text('SELECT * FROM "electrical_final"."bus bar"')).mappings().all():
                jid = str(_get_val(r, "asset_id", default=""))
                raw_v = _get_val(r, "voltage_v", "voltage_kv", default=433)
                v = float(raw_v) / 1000.0 if float(raw_v) > 50 else float(raw_v)
                junctions.append(
                    JunctionResponse(
                        junction_id=jid,
                        name=str(_get_val(r, "name", default=jid)),
                        junction_type="Busbar",
                        voltage_level_kv=v,
                        substation=str(_get_val(r, "substation", default="SS01")),
                    )
                )
        except Exception:
            pass

        # 2. Poles
        try:
            for r in db.execute(text('SELECT * FROM "electrical_final"."pole"')).mappings().all():
                jid = str(_get_val(r, "asset_id", default=""))
                junctions.append(
                    JunctionResponse(
                        junction_id=jid,
                        name=str(_get_val(r, "name", default=jid)),
                        junction_type="Pole Structure",
                        voltage_level_kv=11.0,
                        substation=str(_get_val(r, "substation", default="SS01")),
                    )
                )
        except Exception:
            pass

        # 3. Bus Coupler
        try:
            for r in db.execute(text('SELECT * FROM "electrical_final"."bus coupler"')).mappings().all():
                jid = str(_get_val(r, "asset_id", default=""))
                junctions.append(
                    JunctionResponse(
                        junction_id=jid,
                        name=str(_get_val(r, "name", default=jid)),
                        junction_type="Bus Coupler",
                        voltage_level_kv=0.433,
                        substation=str(_get_val(r, "substation", default="SS01")),
                    )
                )
        except Exception:
            pass

        return junctions
    else:
        from app.models.electrical import ElectricJunction

        db_junctions = db.query(ElectricJunction).all()
        return [
            JunctionResponse(
                junction_id=j.junction_id,
                name=j.junction_id,
                junction_type=j.junction_type,
                voltage_level_kv=float(j.voltage_level_kv),
                substation="SS01",
            )
            for j in db_junctions
        ]


def trace_network(db: Session, request: TraceRequest) -> TraceResponse:
 
    schema = settings.DB_SCHEMA
    start_id = request.start_asset_id.strip()
    direction = (request.direction or "downstream").lower()

    # 1. Collect open switches
    open_switches: Set[str] = set()
    if schema == "electrical_final":
        for tbl in ["air cb", "Switch", "load breaker Switch"]:
            try:
                rows = db.execute(text(f'SELECT * FROM "electrical_final"."{tbl}"')).mappings().all()
                for r in rows:
                    status = str(_get_val(r, "status", "Status", default="")).upper()
                    if status in ["OPEN", "TRIPPED", "OFF"]:
                        aid = str(_get_val(r, "asset_id", default="")).strip()
                        if aid:
                            open_switches.add(aid.upper())
            except Exception:
                pass
    else:
        from app.models.electrical import ElectricDevice
        open_devs = db.query(ElectricDevice).filter(ElectricDevice.status.in_(["Open", "OPEN", "Tripped"])).all()
        for d in open_devs:
            open_switches.add(d.device_id.upper())

    # 2. Build graph adjacency lists
    # downstream: from_node -> [(line_id, to_node)]
    # upstream:   to_node   -> [(line_id, from_node)]
    down_adj: Dict[str, List[tuple]] = {}
    up_adj: Dict[str, List[tuple]] = {}

    lines = get_all_lines(db)
    for l in lines:
        lid = l.line_id
        u = l.from_asset.strip()
        v = l.to_asset.strip()
        down_adj.setdefault(u.upper(), []).append((lid, v))
        up_adj.setdefault(v.upper(), []).append((lid, u))

    # 3. BFS Traversal
    queue = deque([start_id])
    visited_nodes: Set[str] = {start_id.upper()}
    traced_line_ids: List[str] = []
    energized_devices: List[str] = [start_id]
    stopped_at_switches: List[str] = []

    while queue:
        curr = queue.popleft()
        curr_upper = curr.upper()

        if curr_upper != start_id.upper() and curr_upper in open_switches:
            if curr not in stopped_at_switches:
                stopped_at_switches.append(curr)
            continue

        candidate_edges = []
        if direction in ["downstream", "both"]:
            candidate_edges.extend(down_adj.get(curr_upper, []))
        if direction in ["upstream", "both"]:
            candidate_edges.extend(up_adj.get(curr_upper, []))

        for lid, nxt in candidate_edges:
            if lid not in traced_line_ids:
                traced_line_ids.append(lid)
            
            nxt_upper = nxt.upper()
            if nxt_upper not in visited_nodes:
                visited_nodes.add(nxt_upper)
                energized_devices.append(nxt)
                queue.append(nxt)

    return TraceResponse(
        status="success",
        start_asset_id=start_id,
        direction=direction,
        total_lines_traced=len(traced_line_ids),
        total_devices_energized=len(energized_devices),
        traced_line_ids=traced_line_ids,
        energized_devices=energized_devices,
        stopped_at_open_switches=stopped_at_switches,
    )


def toggle_switch(
    db: Session,
    switch_id: str,
    req: Optional[SwitchToggleRequest] = None,
) -> SwitchToggleResponse:
    schema = settings.DB_SCHEMA
    target_id = switch_id.strip()

    if schema == "electrical_final":
        switch_specs = [
            ("air cb", "Status", "Circuit Breaker (ACB)"),
            ("breaker", "Status", "Circuit Breaker (MCCB)"),
            ("Switch", "Status", "Air-Break Switch"),
            ("load breaker Switch", "Status", "Load Break Switch (SFU)"),
            ("fuse", "status", "Protection Fuse"),
        ]

        for tbl, status_col, dev_type in switch_specs:
            find_query = text(
                f'SELECT "asset_id", "{status_col}" AS current_status '
                f'FROM "electrical_final"."{tbl}" '
                f'WHERE LOWER("asset_id") = LOWER(:target_id)'
            )
            row = db.execute(find_query, {"target_id": target_id}).mappings().fetchone()
            if row:
                real_asset_id = str(row["asset_id"])
                prev_status = str(row["current_status"] or "CLOSED").strip().upper()

                if req and req.new_status and req.new_status.strip():
                    new_status = req.new_status.strip().upper()
                else:
                    new_status = "OPEN" if prev_status == "CLOSED" else "CLOSED"

                update_query = text(
                    f'UPDATE "electrical_final"."{tbl}" '
                    f'SET "{status_col}" = :new_status '
                    f'WHERE LOWER("asset_id") = LOWER(:target_id)'
                )
                db.execute(update_query, {"new_status": new_status, "target_id": target_id})
                db.commit()

                # Invalidate GeoServer GeoWebCache tile cache so switch changes reflect on map
                try:
                    geoserver_service.invalidate_layer_cache(tbl)
                except Exception:
                    pass

                return SwitchToggleResponse(
                    status="success",
                    asset_id=real_asset_id,
                    device_type=dev_type,
                    table=tbl,
                    previous_status=prev_status,
                    current_status=new_status,
                    message=f"Device {real_asset_id} successfully toggled from {prev_status} to {new_status} in PostgreSQL.",
                )

        raise HTTPException(
            status_code=404,
            detail=f"Switch or breaker '{switch_id}' not found in database.",
        )

    else:
        find_query = text(
            'SELECT device_id, status FROM "electrical"."electric_devices" '
            'WHERE LOWER(device_id) = LOWER(:target_id)'
        )
        row = db.execute(find_query, {"target_id": target_id}).mappings().fetchone()
        if row:
            real_asset_id = str(row["device_id"])
            prev_status = str(row["status"] or "CLOSED").strip().upper()
            if req and req.new_status and req.new_status.strip():
                new_status = req.new_status.strip().upper()
            else:
                new_status = "OPEN" if prev_status == "CLOSED" else "CLOSED"

            update_query = text(
                'UPDATE "electrical"."electric_devices" '
                'SET status = :new_status WHERE LOWER(device_id) = LOWER(:target_id)'
            )
            db.execute(update_query, {"new_status": new_status, "target_id": target_id})
            db.commit()

            return SwitchToggleResponse(
                status="success",
                asset_id=real_asset_id,
                device_type="Switch / Device",
                table="electric_devices",
                previous_status=prev_status,
                current_status=new_status,
                message=f"Device {real_asset_id} successfully toggled from {prev_status} to {new_status}.",
            )

        raise HTTPException(status_code=404, detail=f"Device '{switch_id}' not found.")


def _get_substation_asset_summary(db: Session, schema: str) -> SubstationAssetSummary:
    if schema == "electrical_final":
        try:
            acb_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."air cb"')).scalar() or 0
            breaker_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."breaker"')).scalar() or 0
            coupler_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."bus coupler"')).scalar() or 0
            bus_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."bus bar"')).scalar() or 0
            lines_res = db.execute(text('SELECT COUNT(*), ROUND(COALESCE(SUM(ST_Length(geom::geography)), 0)::numeric, 2) FROM "electrical_final"."distribution line"')).fetchone()
            line_count = lines_res[0] if lines_res else 0
            line_length = float(lines_res[1]) if lines_res and lines_res[1] else 0.0
            tr_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."distribution Transformer"')).scalar() or 0
            fuse_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."fuse"')).scalar() or 0
            sfu_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."load breaker Switch"')).scalar() or 0
            pole_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."pole"')).scalar() or 0
            bnd_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."Structure boundary"')).scalar() or 0
            abs_count = db.execute(text('SELECT COUNT(*) FROM "electrical_final"."Switch"')).scalar() or 0

            total = (
                int(acb_count) + int(breaker_count) + int(coupler_count) + int(bus_count) +
                int(line_count) + int(tr_count) + int(fuse_count) + int(sfu_count) +
                int(pole_count) + int(bnd_count) + int(abs_count)
            )

            return SubstationAssetSummary(
                total_components=total,
                air_circuit_breakers=int(acb_count),
                breakers=int(breaker_count),
                bus_couplers=int(coupler_count),
                busbars=int(bus_count),
                distribution_lines=int(line_count),
                total_line_length_m=line_length,
                distribution_transformers=int(tr_count),
                fuses=int(fuse_count),
                load_break_switches=int(sfu_count),
                poles=int(pole_count),
                structure_boundaries=int(bnd_count),
                switches=int(abs_count),
            )
        except Exception:
            return SubstationAssetSummary()
    else:
        try:
            tr_count = db.execute(text("SELECT COUNT(*) FROM \"electrical\".\"electric_devices\" WHERE device_type ILIKE '%transformer%'")).scalar() or 0
            lines_res = db.execute(text('SELECT COUNT(*), ROUND(COALESCE(SUM(ST_Length(geometry::geography)), 0)::numeric, 2) FROM "electrical"."electric_lines"')).fetchone()
            line_count = lines_res[0] if lines_res else 0
            line_length = float(lines_res[1]) if lines_res and lines_res[1] else 0.0
            dev_count = db.execute(text('SELECT COUNT(*) FROM "electrical"."electric_devices"')).scalar() or 0
            junc_count = db.execute(text('SELECT COUNT(*) FROM "electrical"."electric_junctions"')).scalar() or 0
            bnd_count = db.execute(text('SELECT COUNT(*) FROM "electrical"."structure_boundary"')).scalar() or 0

            total = int(dev_count) + int(line_count) + int(junc_count) + int(bnd_count)

            return SubstationAssetSummary(
                total_components=total,
                air_circuit_breakers=int(dev_count - tr_count),
                breakers=0,
                bus_couplers=0,
                busbars=0,
                distribution_lines=int(line_count),
                total_line_length_m=line_length,
                distribution_transformers=int(tr_count),
                fuses=0,
                load_break_switches=0,
                poles=int(junc_count),
                structure_boundaries=int(bnd_count),
                switches=0,
            )
        except Exception:
            return SubstationAssetSummary()


def get_all_substations(db: Session) -> List[SubstationResponse]:
    schema = settings.DB_SCHEMA

    if schema == "electrical_final":
        from decimal import Decimal

        query = text(
            'SELECT *, '
            'ST_AsGeoJSON(geom) AS boundary_geojson, '
            'ST_AsGeoJSON(ST_Centroid(geom)) AS centroid_geojson, '
            'ROUND(ST_X(ST_Centroid(geom))::numeric, 7) AS longitude, '
            'ROUND(ST_Y(ST_Centroid(geom))::numeric, 7) AS latitude '
            'FROM "electrical_final"."Structure boundary" t '
            'WHERE LOWER(COALESCE(to_jsonb(t)->>\'x_source_s\', \'\')) = \'substation\' '
            '   OR LOWER(COALESCE("asset_id", \'\')) = \'ss01\' '
            'ORDER BY id'
        )
        rows = db.execute(query).mappings().all()
        summary = _get_substation_asset_summary(db, schema)
        results = []

        for r in rows:
            raw_id = _get_val(r, "id", default=1)
            raw_fid = _get_val(r, "fid")
            fid_val = float(raw_fid) if raw_fid is not None else None

            asset_id = str(_get_val(r, "asset_id", "x_asset_id", default=f"SS-{raw_id}"))
            name = str(_get_val(r, "name", "x_asset_na", default=asset_id))
            substation_code = str(_get_val(r, "substation", "x_substati", default="SS01"))

            vhv = _get_val(r, "voltage_hv", "x_voltage_")
            voltage_hv = float(vhv) if vhv is not None else 11.0
            vlv = _get_val(r, "voltage_lv", "x_rated_vo")
            voltage_lv = float(vlv) if vlv is not None else 433.0

            cap = _get_val(r, "x_transfor", "capacity_mva")
            capacity_mva = float(cap) if cap is not None else 1.25

            center_coords = None
            if r.get("centroid_geojson"):
                try:
                    c_gj = json.loads(r["centroid_geojson"])
                    center_coords = c_gj.get("coordinates")
                except Exception:
                    center_coords = None

            boundary_geom = None
            if r.get("boundary_geojson"):
                try:
                    boundary_geom = json.loads(r["boundary_geojson"])
                except Exception:
                    boundary_geom = None

            tr_count = _get_val(r, "x_no_of_po")
            tr_count_val = int(tr_count) if tr_count is not None and str(tr_count).isdigit() else 3

            in_count = _get_val(r, "x_incoming")
            incoming_count = int(in_count) if in_count is not None and str(in_count).isdigit() else 1

            out_count = _get_val(r, "x_outgoing")
            outgoing_count = int(out_count) if out_count is not None and str(out_count).isdigit() else 15

            peak_dem = _get_val(r, "x_peak_dem")
            peak_demand = float(peak_dem) if peak_dem is not None else 120.0

            no_bu = _get_val(r, "x_no_of_bu")
            no_busbars_val = int(no_bu) if no_bu is not None and str(no_bu).isdigit() else 4

            lat_val = float(r["latitude"]) if r.get("latitude") is not None else (center_coords[1] if center_coords else 17.981076)
            lon_val = float(r["longitude"]) if r.get("longitude") is not None else (center_coords[0] if center_coords else 79.531387)

            # Build full dictionary of all raw database fields
            raw_dict = {}
            for k, v in r.items():
                if k in ("geom", "boundary_geojson", "centroid_geojson"):
                    continue
                if isinstance(v, Decimal):
                    raw_dict[k] = float(v) if (v % 1) else int(v)
                else:
                    raw_dict[k] = v

            results.append(
                SubstationResponse(
                    id=int(raw_id),
                    fid=fid_val,
                    substation_id=asset_id,
                    name=name,
                    substation_code=substation_code,
                    facility_type=str(_get_val(r, "facility_type", "x_source_s", default="Substation")),
                    owner=str(_get_val(r, "owner", "x_ownershi", default="NIT Warangal")),
                    voltage_hv_kv=voltage_hv,
                    voltage_lv_kv=voltage_lv,
                    total_capacity_mva=capacity_mva,
                    status=str(_get_val(r, "status", "x_operatio", default="IN SERVICE")),
                    site_substation=str(_get_val(r, "x_site_sub", default="NIT Warangal")),
                    region=str(_get_val(r, "x_region", default="near new cafeteria")),
                    circle=str(_get_val(r, "x_circle", default="")) or None,
                    area=str(_get_val(r, "x_area", default="")) or None,
                    division=str(_get_val(r, "x_division", default="")) or None,
                    subdivision=str(_get_val(r, "x_subdivis", default="")) or None,
                    drawing_number=str(_get_val(r, "x_substati", "drawing_no", default="SS-01 (DRG NITW/SS/01/R-3)")),
                    description=str(_get_val(r, "x_substa_1", "description", default="11/0.433 kV distribution substation")),
                    transformer_count=tr_count_val,
                    incoming_feeders_count=incoming_count,
                    outgoing_ways_count=outgoing_count,
                    peak_demand_kva=peak_demand,
                    firm_capacity=str(_get_val(r, "x_firm_cap", default="")) or None,
                    scada_enabled=str(_get_val(r, "x_scada_en", default="No")),
                    control_type=str(_get_val(r, "x_control_", default="MFM")),
                    earthing_type=str(_get_val(r, "x_earthi_1", "x_earthing", default="Transformer LV neutral and LT panel earthing")),
                    condition=str(_get_val(r, "x_conditio", default="good")),
                    remarks=str(_get_val(r, "remarks", "x_remarks", default="")),
                    hv_bus_configuration=str(_get_val(r, "x_hv_bus_c", default="")),
                    lv_bus_configuration=str(_get_val(r, "x_lv_bus_c", default="")),
                    feeder_id=str(_get_val(r, "x_feeder_i", default="SS01-FDR-11KV-IN")),
                    source_device=str(_get_val(r, "x_source_d", default="SS01-IC01")),
                    number_of_busbars=no_busbars_val,
                    latitude_dms=str(_get_val(r, "x_latitude", default="")),
                    longitude_dms=str(_get_val(r, "x_longitud", default="")),
                    latitude=lat_val,
                    longitude=lon_val,
                    center_coordinates=center_coords,
                    boundary_geometry=boundary_geom,
                    assets_summary=summary,
                    raw_attributes=raw_dict,
                )
            )

        return results

    else:
        query = text(
            'SELECT *, '
            'ST_AsGeoJSON(geometry) AS boundary_geojson, '
            'ST_AsGeoJSON(ST_Centroid(geometry)) AS centroid_geojson '
            'FROM "electrical"."structure_boundary"'
        )
        rows = db.execute(query).mappings().all()
        summary = _get_substation_asset_summary(db, schema)
        results = []

        for idx, r in enumerate(rows, start=1):
            sid = str(_get_val(r, "structure_boundary_id", default=f"SS0{idx}"))
            name = str(_get_val(r, "name", default=sid))
            c_coords = None
            if r.get("centroid_geojson"):
                try:
                    c_coords = json.loads(r["centroid_geojson"]).get("coordinates")
                except Exception:
                    c_coords = None
            b_geom = None
            if r.get("boundary_geojson"):
                try:
                    b_geom = json.loads(r["boundary_geojson"])
                except Exception:
                    b_geom = None

            results.append(
                SubstationResponse(
                    id=idx,
                    substation_id=sid,
                    name=name,
                    substation_code="SS01",
                    facility_type=str(_get_val(r, "facility_type", default="Substation")),
                    owner="NIT Warangal",
                    voltage_hv_kv=11.0,
                    voltage_lv_kv=0.433,
                    total_capacity_mva=1.25,
                    status="IN SERVICE",
                    site_substation="NIT Warangal Substation 01",
                    region="Campus",
                    drawing_number="NITW/SS/01/R-3",
                    transformer_count=3,
                    incoming_feeders_count=1,
                    outgoing_ways_count=15,
                    peak_demand_kva=120.0,
                    scada_enabled="No",
                    control_type="MFM",
                    earthing_type="Standard",
                    condition="good",
                    remarks="",
                    hv_bus_configuration="",
                    lv_bus_configuration="",
                    center_coordinates=c_coords,
                    boundary_geometry=b_geom,
                    assets_summary=summary,
                )
            )
        return results


def get_substation_by_id(db: Session, substation_id: str) -> Optional[SubstationResponse]:
    all_subs = get_all_substations(db)
    target = substation_id.strip().lower()
    for s in all_subs:
        if s.substation_id.lower() == target or s.name.lower() == target or (s.substation_code and s.substation_code.lower() == target):
            return s
    return None


COMPONENT_SPECS = [
    {
        "keys": ["fuse", "fuses", "hg_fuse", "horn_gap_fuse"],
        "label": "Fuse",
        "table": "fuse",
        "type": "Protection Fuse",
    },
    {
        "keys": ["air_cb", "acb", "air_circuit_breaker", "air_breaker"],
        "label": "Air Circuit Breaker",
        "table": "air cb",
        "type": "Air Circuit Breaker",
    },
    {
        "keys": ["breaker", "breakers", "mccb", "circuit_breaker", "circuit_breakers"],
        "label": "Circuit Breaker",
        "table": "breaker",
        "type": "Circuit Breaker",
    },
    {
        "keys": ["bus_coupler", "bus_couplers", "coupler", "couplers"],
        "label": "Bus Coupler",
        "table": "bus coupler",
        "type": "Bus Coupler",
    },
    {
        "keys": ["bus_bar", "busbar", "bus_bars", "busbars"],
        "label": "Bus Bar",
        "table": "bus bar",
        "type": "Busbar",
    },
    {
        "keys": ["distribution_line", "distribution_lines", "line", "lines", "electrical_line", "cable", "cables"],
        "label": "Distribution Line",
        "table": "distribution line",
        "type": "Distribution Line",
    },
    {
        "keys": ["distribution_transformer", "transformer", "transformers", "dt"],
        "label": "Distribution Transformer",
        "table": "distribution Transformer",
        "type": "Distribution Transformer",
    },
    {
        "keys": ["load_break_switch", "load_break_switches", "lbs", "sfu", "sfus"],
        "label": "Load Break Switch",
        "table": "load breaker Switch",
        "type": "Load Break Switch",
    },
    {
        "keys": ["pole", "poles"],
        "label": "Pole",
        "table": "pole",
        "type": "Pole",
    },
    {
        "keys": ["structure_boundary", "structure_boundaries", "boundary", "boundaries", "compound"],
        "label": "Structure Boundary",
        "table": "Structure boundary",
        "type": "Structure Boundary",
    },
    {
        "keys": ["switch", "switches", "abs", "air_break_switch"],
        "label": "Air-Break Switch",
        "table": "Switch",
        "type": "Air-Break Switch",
    },
]


def get_substation_components(
    db: Session,
    substation_id: str,
    component_type: Optional[str] = "all"
) -> SubstationComponentsResponse:
    clean_sub_id = substation_id.strip()
    norm_type = (component_type or "all").strip().lower()
    schema = settings.DB_SCHEMA

    # Determine which component tables to query
    if norm_type in ["all", "", "any"]:
        targets = COMPONENT_SPECS
        requested_label = "all"
    else:
        matched = [
            spec for spec in COMPONENT_SPECS
            if norm_type in spec["keys"] or norm_type == spec["label"].lower() or norm_type == spec["table"].lower()
        ]
        if not matched:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown component type '{component_type}'. Available classes: fuse, transformer, air_cb, breaker, bus_coupler, bus_bar, distribution_line, load_break_switch, pole, structure_boundary, switch, or all.",
            )
        targets = matched
        requested_label = targets[0]["label"]

    items: List[SubstationComponentItem] = []

    if schema == "electrical_final":
        for spec in targets:
            tbl = spec["table"]
            lbl = spec["label"]
            dev_type = spec["type"]
            try:
                query = text(f"""
                    SELECT *,
                           ST_AsGeoJSON(geom)::json as geojson,
                           ST_AsGeoJSON(ST_Centroid(geom))::json as geojson_centroid,
                           ROUND(ST_X(ST_Centroid(geom))::numeric, 7) as longitude,
                           ROUND(ST_Y(ST_Centroid(geom))::numeric, 7) as latitude
                    FROM "{schema}"."{tbl}"
                    WHERE (LOWER(COALESCE(substation, '')) = LOWER(:sub_id)
                           OR LOWER(COALESCE(substation, '')) = 'sso1'
                           OR asset_id ILIKE :sub_prefix
                           OR :sub_id = 'all')
                    ORDER BY id
                """)
                rows = db.execute(query, {
                    "sub_id": clean_sub_id,
                    "sub_prefix": f"{clean_sub_id}%"
                }).mappings().all()

                for r in rows:
                    try:
                        data = dict(r)
                        data["component_type"] = lbl
                        data["device_type"] = dev_type
                        data["table_name"] = tbl

                        # Ensure valid asset_id & device_id
                        aid = data.get("asset_id") or data.get("name") or f"{tbl.replace(' ', '_')}-{data.get('id', 1)}"
                        data["asset_id"] = str(aid)
                        data["device_id"] = str(aid)

                        # Clean raw binary geometry
                        if "geom" in data and not isinstance(data["geom"], (dict, str, list)):
                            del data["geom"]

                        coords = None
                        if data.get("geojson_centroid"):
                            coords = data["geojson_centroid"].get("coordinates")
                        data["coordinates"] = coords

                        # Normalize floats
                        for num_col in ["rated_kva", "hv_kv", "lv_v", "impedance_", "rating_a", "voltage_kv", "fault_leve", "hv_amps", "lv_amps", "longitude", "latitude"]:
                            if data.get(num_col) is not None:
                                try:
                                    data[num_col] = float(data[num_col])
                                except Exception:
                                    pass

                        if "status" not in data or data["status"] is None:
                            data["status"] = data.get("Status") or "IN SERVICE"

                        items.append(SubstationComponentItem(**data))
                    except Exception:
                        continue
            except Exception:
                continue

    return SubstationComponentsResponse(
        substation_id=clean_sub_id,
        requested_type=requested_label,
        total_count=len(items),
        components=items,
    )



