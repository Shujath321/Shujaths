"""Validate and import one substation GeoPackage into PostGIS."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from uuid import uuid4


LAYERS = {
    "Air cb": "air cb",
    "Breaker": "breaker",
    "Bus Coupler": "bus coupler",
    "Busbar": "bus bar",
    "Distribution_line": "distribution line",
    "Distribution_transformer": "distribution Transformer",
    "Fuse": "fuse",
    "Load_break_switch": "load breaker Switch",
    "Poles": "pole",
    "Structure boundary": "Structure boundary",
    "Switch": "Switch",
}


def identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def layer_key(name: str) -> str:
    name = re.sub(r"^\s*ss\d+[\W_]*", "", name, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]", "", name.lower())


def substation_code(value: str) -> str:
    match = re.fullmatch(r"SS0*([1-9][0-9]*)", value.strip().upper())
    if not match:
        raise argparse.ArgumentTypeError("Use a substation code such as SS01 or SS02.")
    return f"SS{match[1].zfill(2)}"


def inspect_source(path: Path) -> list[tuple[str, str, int]]:
    if not path.is_file():
        raise ValueError(f"GeoPackage not found: {path}")

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        layers = source.execute(
            "SELECT table_name, identifier FROM gpkg_contents WHERE data_type = 'features'"
        ).fetchall()
        imports = []
        for label, target in LAYERS.items():
            names = [
                name for name, alias in layers
                if label_key_matches(label, target, name, alias)
            ]
            if len(names) != 1:
                raise ValueError(f"Expected one layer for {label!r}, found {names}")
            name = names[0]
            count = source.execute(f"SELECT COUNT(*) FROM {identifier(name)}").fetchone()[0]
            imports.append((name, target, count))
    return imports


def label_key_matches(label: str, target: str, name: str, alias: str | None) -> bool:
    keys = {layer_key(label), layer_key(target)}
    return layer_key(name) in keys or (alias is not None and layer_key(alias) in keys)


def query(sql: str) -> str:
    result = subprocess.run(
        ["psql", "-X", "-w", "-v", "ON_ERROR_STOP=1", "-At"],
        input=sql.rstrip(";\n") + ";\n",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def import_layers(path: Path, schema: str, layers: list[tuple[str, str, int]], station: str) -> None:
    for name, target, expected_count in layers:
        subprocess.run(
            [
                "ogr2ogr", "-f", "PostgreSQL", "-t_srs", "EPSG:4326",
                "-nln", target, "-lco", f"SCHEMA={schema}",
                "-lco", "LAUNDER=NO", "-lco", "GEOMETRY_NAME=geom",
                "-lco", "FID=id", "-lco", "SPATIAL_INDEX=GIST",
                f"PG:active_schema={schema} schemas={schema}", str(path.resolve()), name,
            ],
            check=True,
        )
        table = f"{identifier(schema)}.{identifier(target)}"
        count, invalid = map(int, query(
            f"SELECT COUNT(*), COUNT(*) FILTER (WHERE geom IS NULL OR ST_IsEmpty(geom) "
            f"OR ST_SRID(geom) <> 4326 OR NOT ST_IsValid(geom)) FROM {table}"
        ).split("|"))
        if count != expected_count or invalid:
            raise ValueError(f"{target}: expected {expected_count} rows, got {count}, "
                             f"with {invalid} missing or invalid geometries")
        query(f"SELECT id, asset_id, substation FROM {table} LIMIT 0")
        bad_id = query(f"SELECT id FROM {table} WHERE NULLIF(btrim(asset_id), '') IS NULL LIMIT 1")
        if bad_id:
            raise ValueError(f"{target}: source row {bad_id} has a missing asset ID")
        allowed_codes = f"'SS{int(station[2:])}', '{station}'"
        if station == "SS01":
            allowed_codes += ", 'SSO1'"
        wrong_station = query(
            f"SELECT asset_id || ' (' || substation || ')' FROM {table} "
            f"WHERE NULLIF(btrim(substation), '') IS NOT NULL "
            f"AND upper(btrim(substation)) NOT IN ({allowed_codes}) LIMIT 1"
        )
        if wrong_station:
            raise ValueError(f"{target}: {wrong_station} does not belong to {station}")
        geometry_type = ("POINT" if target == "pole" else
                         "POLYGON" if target == "Structure boundary" else "LINESTRING")
        wrong_geometry = query(
            f"SELECT asset_id FROM {table} WHERE GeometryType(geom) NOT IN "
            f"('{geometry_type}', 'MULTI{geometry_type}') LIMIT 1"
        )
        if wrong_geometry:
            raise ValueError(f"{target}: {wrong_geometry} must have {geometry_type} geometry")
        if target == "distribution line":
            missing_endpoint = query(
                f"SELECT asset_id FROM {table} WHERE NULLIF(btrim(from_asset), '') IS NULL "
                "OR NULLIF(btrim(to_asset), '') IS NULL LIMIT 1"
            )
            if missing_endpoint:
                raise ValueError(f"{target}: {missing_endpoint} is missing a line endpoint ID")
        query(f"UPDATE {table} SET asset_id = btrim(asset_id), substation = '{station}'")
        query(f"ANALYZE {table}")
        print(f"{target}: validated {count} rows", flush=True)


def asset_keys(schema: str) -> str:
    return " UNION ALL ".join(
        f"SELECT lower(btrim(asset_id)) AS asset_key, {literal(table)} AS layer "
        f"FROM {identifier(schema)}.{identifier(table)}" for table in LAYERS.values()
    )


def literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def reject_existing_assets(path: Path, layers: list[tuple[str, str, int]]) -> None:
    assets = []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        for name, target, _ in layers:
            rows = source.execute(f"SELECT s.asset_id FROM {identifier(name)} AS s")
            assets.extend((str(asset_id), target) for (asset_id,) in rows if asset_id is not None)

    # Hex encoding keeps values from the GeoPackage out of the SQL syntax.
    payload = json.dumps(assets).encode("utf-8").hex()
    conflict = query(f"""
        WITH incoming AS (
            SELECT item->>0 AS asset_id, item->>1 AS layer
            FROM jsonb_array_elements(convert_from(decode('{payload}', 'hex'), 'UTF8')::jsonb) AS item
        )
        SELECT format('%s: asset ID %s already exists in the database (%s)',
                      s.layer, btrim(s.asset_id), d.layer)
        FROM incoming s
        JOIN ({asset_keys('electrical_final')}) d ON lower(btrim(s.asset_id)) = d.asset_key
        WHERE btrim(s.asset_id) <> ''
        ORDER BY s.layer, s.asset_id, d.layer
        LIMIT 1
    """)
    if conflict:
        raise ValueError(conflict)


def insert_layer(schema: str, table: str) -> str:
    staged = f"{identifier(schema)}.{identifier(table)}"
    live = f"electrical_final.{identifier(table)}"
    return f"""
    DO $import$
    DECLARE columns text;
            selections text;
            missing text;
    BEGIN
        SELECT string_agg(a.attname, ', ') INTO missing
        FROM pg_attribute a
        WHERE a.attrelid = {literal(staged)}::regclass AND a.attnum > 0 AND NOT a.attisdropped
          AND NOT EXISTS (
              SELECT FROM pg_attribute b WHERE b.attrelid = {literal(live)}::regclass
              AND b.attname = a.attname AND b.attnum > 0 AND NOT b.attisdropped
          );
        IF missing IS NOT NULL THEN
            RAISE EXCEPTION '%: destination is missing source columns %', {literal(table)}, missing;
        END IF;
        SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY a.attnum),
               string_agg(CASE WHEN a.attname = 'geom' AND postgis_typmod_type(b.atttypmod) LIKE 'Multi%'
                               THEN 'ST_Multi(geom)' ELSE quote_ident(a.attname) END, ', ' ORDER BY a.attnum)
          INTO columns, selections
        FROM pg_attribute a JOIN pg_attribute b ON a.attname = b.attname
        WHERE a.attrelid = {literal(staged)}::regclass AND b.attrelid = {literal(live)}::regclass
          AND a.attnum > 0 AND NOT a.attisdropped AND b.attnum > 0 AND NOT b.attisdropped
          AND b.attgenerated = '' AND a.attname <> 'id';
        IF NOT EXISTS (
            SELECT FROM pg_attribute WHERE attrelid = {literal(live)}::regclass
              AND attname = 'id' AND NOT attisdropped AND (atthasdef OR attidentity <> '')
        ) THEN
            columns := columns || ', id';
            selections := selections || ', row_number() OVER (ORDER BY id) + '
                || '(SELECT COALESCE(MAX(id), 0) FROM {live})';
        END IF;
        EXECUTE format('INSERT INTO {live} (%s) SELECT %s FROM {staged}', columns, selections);
    END
    $import$;
    """


def promote(schema: str, initialize: bool, dry_run: bool) -> None:
    stage_keys = asset_keys(schema)
    indexes = "\n".join(
        f"CREATE UNIQUE INDEX IF NOT EXISTS duet_asset_id_unique_{number} "
        f"ON electrical_final.{identifier(table)} (lower(btrim(asset_id)));"
        for number, table in enumerate(LAYERS.values(), 1)
    )
    if initialize:
        operation = f"ALTER SCHEMA {identifier(schema)} RENAME TO electrical_final;\n{indexes}"
    else:
        live_tables = ", ".join(f"electrical_final.{identifier(table)}" for table in LAYERS.values())
        operation = f"""
        LOCK TABLE {live_tables} IN SHARE ROW EXCLUSIVE MODE;
        DO $check$
        DECLARE conflict record;
        BEGIN
            SELECT s.asset_key, s.layer, d.layer AS destination INTO conflict
            FROM ({stage_keys}) s JOIN ({asset_keys('electrical_final')}) d USING (asset_key)
            LIMIT 1;
            IF FOUND THEN
                RAISE EXCEPTION '%: asset ID % already exists in the database (%)',
                    conflict.layer, conflict.asset_key, conflict.destination;
            END IF;
        END
        $check$;
        {indexes}
        {"".join(insert_layer(schema, table) for table in LAYERS.values())}
        """
    query(f"""
        BEGIN;
        SET LOCAL lock_timeout = '15s';
        SELECT pg_advisory_xact_lock(728301, 1);
        DO $check$
        DECLARE duplicate record;
        BEGIN
            SELECT asset_key, count(*) AS occurrences,
                   string_agg(DISTINCT layer, ', ' ORDER BY layer) AS layers INTO duplicate
            FROM ({stage_keys}) s GROUP BY asset_key HAVING count(*) > 1 LIMIT 1;
            IF FOUND THEN
                RAISE EXCEPTION 'Duplicate asset ID % occurs % times in source layers %',
                    duplicate.asset_key, duplicate.occurrences, duplicate.layers;
            END IF;
        END
        $check$;
        {operation}
        {"ROLLBACK" if dry_run else "COMMIT"};
    """)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geopackage", type=Path)
    parser.add_argument("--substation", type=substation_code, default="SS01")
    parser.add_argument("--dry-run", action="store_true", help="Validate the import and roll back live changes.")
    parser.add_argument(
        "--initialize",
        action="store_true",
        help="Rename the validated staging schema to electrical_final if that schema is absent.",
    )
    args = parser.parse_args()

    schema = None
    report = {"substation": args.substation, "file": args.geopackage.name,
              "timestamp": datetime.now(timezone.utc).isoformat(), "status": "rejected"}
    try:
        layers = inspect_source(args.geopackage)
        with args.geopackage.open("rb") as source:
            report["sha256"] = file_digest(source, "sha256").hexdigest()
        report["layers"] = {target: count for _, target, count in layers}
        for executable in ("ogr2ogr", "psql"):
            if not shutil.which(executable):
                raise ValueError(f"{executable} must be on PATH")
        query("SELECT PostGIS_Full_Version()")
        if args.initialize and query("SELECT to_regnamespace('electrical_final') IS NOT NULL") == "t":
            raise ValueError("electrical_final already exists. Omit --initialize to import another substation.")
        if not args.initialize and query("SELECT to_regnamespace('electrical_final') IS NULL") == "t":
            raise ValueError("electrical_final is missing. Use --initialize for the first substation.")
        if not args.initialize:
            reject_existing_assets(args.geopackage, layers)

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        candidate = f"electrical_stage_{timestamp}_{uuid4().hex[:8]}"
        query(f"CREATE SCHEMA {identifier(candidate)}")
        schema = candidate
        print(f"Importing {args.geopackage.name} into {schema}", flush=True)
        import_layers(args.geopackage, schema, layers, args.substation)
        promote(schema, args.initialize, args.dry_run)
        report["status"] = "validated" if args.dry_run else "imported"
        print(f"SUCCESS — {args.substation}: {sum(report['layers'].values())} records across {len(layers)} layers"
              + (" validated. Live changes rolled back." if args.dry_run else " imported."))
        return 0
    except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        reason = (exc.stderr or f"{exc.cmd[0]} exited with status {exc.returncode}").strip() \
            if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        report["reason"] = reason
        print(f"REJECTED — {args.substation}: {reason}", file=sys.stderr)
        if schema and "already exists in the database (" in reason:
            # A concurrent import can commit after the precheck succeeds.
            try:
                query(f"DROP SCHEMA {identifier(schema)} CASCADE")
                schema = None
            except subprocess.CalledProcessError:
                pass
        if schema:
            print(f"Review staging schema {schema} before using or removing it.", file=sys.stderr)
        return 1
    finally:
        if schema and report["status"] != "rejected" and (args.dry_run or not args.initialize):
            try:
                query(f"DROP SCHEMA {identifier(schema)} CASCADE")
            except subprocess.CalledProcessError:
                print(f"Could not clean up staging schema {schema}.", file=sys.stderr)
        print(json.dumps(report), flush=True)


if __name__ == "__main__":
    sys.exit(main())
