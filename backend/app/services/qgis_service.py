"""Builds a QGIS project (.qgs) for the DUET network and opens it in QGIS Desktop.

Each layer is read from GeoServer (WFS) when GeoServer publishes it, otherwise straight
from PostGIS. No password is written to the project file; QGIS prompts for credentials
when it first connects. An OpenStreetMap basemap is added underneath.
"""
import glob
import logging
import math
import os
import re
import subprocess
import sys
import tempfile
import uuid
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import settings, engine
from app.services.geoserver_service import geoserver_service
from app.services.qgis_crs import CRS_XML

logger = logging.getLogger("qgis_service")

# (PostGIS table, GeoServer layer, display name, geometry kind, status column or None,
#  extra GeoServer names to accept).  Listed top-of-map first (drawing order).
LAYERS: List[Tuple[str, str, str, str, Optional[str], Tuple[str, ...]]] = [
    ("pole", "pole", "Poles", "Point", None, ("poles",)),
    ("fuse", "fuse", "Fuses", "Line", "status", ()),
    ("Switch", "switch", "Switches", "Line", "Status", ()),
    ("load breaker Switch", "load_break_switch", "Load break switches", "Line", "Status",
     ("load_breaker_switch", "load_breaker_switches", "load_break_switches")),
    ("breaker", "breaker", "Breakers", "Line", "Status", ()),
    ("air cb", "air_cb", "Air CB", "Line", "Status", ("air_circuit_breaker",)),
    ("distribution Transformer", "distribution_transformer", "Distribution transformers", "Line", None,
     ("distribution_transformers",)),
    ("bus coupler", "bus_coupler", "Bus couplers", "Line", None, ("bus_couplers",)),
    ("bus bar", "bus_bar", "Bus bars", "Line", None, ("busbar", "busbars", "bus_bars")),
    ("distribution line", "distribution_line", "Distribution lines", "Line", None,
     ("distribution_lines",)),
    ("Structure boundary", "structure_boundary", "Structure boundaries", "Polygon", None,
     ("structure_boundaries",)),
]

# Used only if the extent cannot be read from the database (same box as geoserver_service).
FALLBACK_EXTENT = (79.52, 17.97, 79.55, 18.00)

PROJECT_DIR = os.path.join(tempfile.gettempdir(), "duet_qgis")
OSM_URL = "type=xyz&url=https://tile.openstreetmap.org/%7Bz%7D/%7Bx%7D/%7By%7D.png&zmax=19&zmin=0"
OPEN_STATES = "'OPEN','TRIPPED','OFF'"
COLOR_CLOSED = "22,163,74,255"
COLOR_OPEN = "220,38,38,255"


# --------------------------------------------------------------------------- datasources
def _q(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _postgis_datasource(table: str) -> str:
    url = make_url(settings.DATABASE_URL)
    parts = [f"dbname={_q(url.database or '')}", f"host={url.host or 'localhost'}",
             f"port={url.port or 5432}"]
    if url.username:
        parts.append(f"user={_q(url.username)}")
    parts += ["sslmode=disable", "key='id'", "srid=4326", "checkPrimaryKeyUnicity='1'",
              f'table="{settings.DB_SCHEMA}"."{table}" (geom)']
    return " ".join(parts)


def _wfs_datasource(gs_name: str) -> str:
    return (f"pagingEnabled='default' preferCoordinatesForWfsT11='false' "
            f"restrictToRequestBBOX='1' srsname='EPSG:4326' "
            f"typename='{geoserver_service.workspace}:{gs_name}' "
            f"url='{geoserver_service.base_url}/{geoserver_service.workspace}/wfs' version='auto'")


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


# --------------------------------------------------------------------------- source plan
def resolve_plan(requested: str) -> Tuple[List[Dict[str, Any]], str]:
    """Decide, per layer, whether it is read from GeoServer or PostGIS."""
    requested = (requested or "auto").lower()
    if requested not in ("auto", "postgres", "geoserver"):
        raise ValueError("source must be one of: auto, postgres, geoserver")

    published: Dict[str, str] = {}
    note = ""
    if requested in ("auto", "geoserver"):
        if geoserver_service.check_connection().get("status") == "connected":
            published = {_norm(l["name"]): l["name"] for l in geoserver_service.get_published_layers()}
        elif requested == "geoserver":
            raise ValueError("GeoServer is not reachable.")
        else:
            note = "GeoServer not available, using PostGIS."

    plan, fallbacks = [], []
    for table, gs, title, kind, status_col, aliases in LAYERS:
        gs_name = next((published[n] for n in map(_norm, (gs, table, *aliases)) if n in published), None)
        origin = "geoserver" if gs_name else "postgres"
        if published and not gs_name:
            fallbacks.append(title)
        plan.append(dict(table=table, gs=gs, title=title, kind=kind, status_col=status_col,
                         origin=origin, gs_name=gs_name))
    if requested == "geoserver" and not any(p["origin"] == "geoserver" for p in plan):
        raise ValueError("GeoServer is reachable but none of the DUET layers are published.")
    if fallbacks:
        note = f"Not published in GeoServer, read from PostGIS instead: {', '.join(fallbacks)}."
    return plan, note


# --------------------------------------------------------------------------- symbology
def _opt(name: str, value: Any) -> str:
    return f'<Option name="{name}" type="QString" value={quoteattr(str(value))}/>'


def _sym_layer(cls: str, options: List[str], extra: str = "") -> str:
    return (f'<layer class="{cls}" enabled="1" locked="0" pass="0"><Option type="Map">'
            f'{"".join(options)}</Option>{extra}</layer>')


def _symbol(kind: str, name: str, layers: str) -> str:
    return (f'<symbol type="{kind}" name="{name}" alpha="1" clip_to_extent="1" force_rhr="0">'
            '<data_defined_properties><Option type="Map"><Option name="name" type="QString" value=""/>'
            '<Option name="properties"/><Option name="type" type="QString" value="collection"/></Option>'
            f"</data_defined_properties>{layers}</symbol>")


def _marker(color: str, size: float, outline: str = "255,255,255,255", outline_w: float = 0.5) -> str:
    return _sym_layer("SimpleMarker", [
        _opt("name", "circle"), _opt("color", color), _opt("size", size), _opt("size_unit", "MM"),
        _opt("outline_color", outline), _opt("outline_width", outline_w), _opt("outline_width_unit", "MM"),
        _opt("outline_style", "solid"), _opt("angle", 0), _opt("offset", "0,0"), _opt("scale_method", "diameter"),
        _opt("joinstyle", "round")])


def _line(color: str, width: float) -> str:
    return _sym_layer("SimpleLine", [
        _opt("line_color", color), _opt("line_width", width), _opt("line_width_unit", "MM"),
        _opt("line_style", "solid"), _opt("capstyle", "round"), _opt("joinstyle", "round"),
        _opt("use_custom_dash", 0)])


def _fill(color: str, outline: str, width: float) -> str:
    return _sym_layer("SimpleFill", [
        _opt("color", color), _opt("style", "solid"), _opt("outline_color", outline),
        _opt("outline_width", width), _opt("outline_width_unit", "MM"), _opt("outline_style", "solid"),
        _opt("joinstyle", "bevel")])


def _device_symbol(name: str, color: str, width: float = 2.0) -> str:
    """Thick line plus a round marker at the line's centre, so short device segments stay visible."""
    marker = _symbol("marker", "@gen", _marker(color, 3.6))
    generator = _sym_layer("GeometryGenerator", [
        _opt("SymbolType", "Marker"), _opt("geometryModifier", "centroid($geometry)"),
        _opt("units", "MapUnit")], marker)
    return _symbol("line", name, _line(color, width) + generator)


def _single(symbol_xml: str) -> str:
    return ('<renderer-v2 type="singleSymbol" symbollevels="0" forceraster="0" enableorderby="0" '
            f'referencescale="-1"><symbols>{symbol_xml}</symbols><rotation/><sizescale/></renderer-v2>')


def _status_rules(layer_id: str, field: str) -> str:
    key = lambda n: "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{layer_id}/{n}")) + "}"
    open_filter = f'upper(&quot;{field}&quot;) IN ({OPEN_STATES})'
    return ('<renderer-v2 type="RuleRenderer" symbollevels="0" forceraster="0" enableorderby="0" '
            f'referencescale="-1"><rules key="{key("root")}">'
            f'<rule key="{key("open")}" filter="{open_filter}" label="Open / tripped" symbol="0"/>'
            f'<rule key="{key("else")}" filter="ELSE" label="Closed / in service" symbol="1"/></rules>'
            f'<symbols>{_device_symbol("0", COLOR_OPEN)}{_device_symbol("1", COLOR_CLOSED)}</symbols>'
            "</renderer-v2>")


def _renderer(layer: Dict[str, Any], layer_id: str) -> str:
    gs, kind = layer["gs"], layer["kind"]
    if layer["status_col"]:
        return _status_rules(layer_id, layer["status_col"])
    if kind == "Point":
        return _single(_symbol("marker", "0", _marker("55,65,81,255", 3.4)))
    if kind == "Polygon":
        return _single(_symbol("fill", "0", _fill("148,163,184,70", "71,85,105,255", 0.6)))
    line_styles = {
        "distribution_line": ("37,99,235,255", 0.8),
        "bus_bar": ("217,119,6,255", 2.6),
        "bus_coupler": ("147,51,234,255", 2.6),
    }
    if gs in line_styles:
        color, width = line_styles[gs]
        return _single(_symbol("line", "0", _line(color, width)))
    return _single(_device_symbol("0", "219,39,119,255", 2.4))  # distribution transformers


# --------------------------------------------------------------------------- project xml
def _mercator(lon: float, lat: float) -> Tuple[float, float]:
    r = 6378137.0
    return (math.radians(lon) * r, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * r)


def _extent() -> Tuple[float, float, float, float]:
    """Combined extent of all DUET tables (lon/lat), read from PostGIS."""
    try:
        selects = " UNION ALL ".join(
            f'SELECT ST_Extent(geom) AS e FROM "{settings.DB_SCHEMA}"."{l[0]}"' for l in LAYERS)
        sql = (f"SELECT MIN(ST_XMin(e)), MIN(ST_YMin(e)), MAX(ST_XMax(e)), MAX(ST_YMax(e)) "
               f"FROM ({selects}) s")
        with engine.connect() as conn:
            row = conn.execute(text(sql)).one()
        if all(v is not None for v in row):
            return tuple(float(v) for v in row)  # type: ignore[return-value]
    except Exception as exc:
        logger.warning("Could not read extent from PostGIS: %s", exc)
    return FALLBACK_EXTENT


def build_project_xml(plan: List[Dict[str, Any]], title_suffix: str = "") -> str:
    crs4326, crs3857 = CRS_XML["EPSG:4326"], CRS_XML["EPSG:3857"]
    west, south, east, north = _extent()
    x0, y0 = _mercator(west, south)
    x1, y1 = _mercator(east, north)
    pad_x, pad_y = max((x1 - x0) * 0.15, 20.0), max((y1 - y0) * 0.15, 20.0)

    tree, maplayers = [], []
    for layer in plan:
        lid = f"duet_network_layer_{layer['gs']}"  # QGIS replaces short ids, which breaks the layer tree link
        if layer["origin"] == "geoserver":
            ds, provider = _wfs_datasource(layer["gs_name"]), "WFS"
        else:
            ds, provider = _postgis_datasource(layer["table"]), "postgres"
        tree.append(f'<layer-tree-layer id={quoteattr(lid)} name={quoteattr(layer["title"])} '
                    f'providerKey={quoteattr(provider)} source={quoteattr(ds)} '
                    'checked="Qt::Checked" expanded="0"/>')
        maplayers.append(
            f'<maplayer type="vector" geometry={quoteattr(layer["kind"])} autoRefreshEnabled="0">'
            f"<id>{escape(lid)}</id><datasource>{escape(ds)}</datasource>"
            f"<layername>{escape(layer['title'])}</layername><srs>{crs4326}</srs>"
            f'<provider encoding="UTF-8">{provider}</provider>{_renderer(layer, lid)}</maplayer>')

    # OpenStreetMap basemap, drawn underneath everything else.
    tree.append(f'<layer-tree-layer id="duet_network_layer_osm_basemap" name="OpenStreetMap" providerKey="wms" '
                f'source={quoteattr(OSM_URL)} checked="Qt::Checked" expanded="0"/>')
    maplayers.append(
        '<maplayer type="raster" autoRefreshEnabled="0"><id>duet_network_layer_osm_basemap</id>'
        f"<datasource>{escape(OSM_URL)}</datasource><layername>OpenStreetMap</layername>"
        f"<srs>{crs3857}</srs><provider>wms</provider></maplayer>")

    return (
        "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n"
        '<qgis projectname="DUET Electrical Network" version="3.34.0">'
        f"<title>DUET Electrical Network{escape(title_suffix)}</title>"
        f"<projectCrs>{crs3857}</projectCrs>"
        f'<layer-tree-group name="">{"".join(tree)}</layer-tree-group>'
        f'<mapcanvas name="theMapCanvas"><units>meters</units>'
        f"<extent><xmin>{x0 - pad_x}</xmin><ymin>{y0 - pad_y}</ymin>"
        f"<xmax>{x1 + pad_x}</xmax><ymax>{y1 + pad_y}</ymax></extent>"
        f"<destinationsrs>{crs3857}</destinationsrs></mapcanvas>"
        # Without ProjectionsEnabled QGIS discards the project CRS and the extent above is misread.
        '<properties><SpatialRefSys><ProjectionsEnabled type="int">1</ProjectionsEnabled></SpatialRefSys></properties>'
        f'<projectlayers>{"".join(maplayers)}</projectlayers></qgis>\n'
    )


def write_project(requested: str = "auto") -> Dict[str, Any]:
    plan, note = resolve_plan(requested)
    counts = {"geoserver": sum(p["origin"] == "geoserver" for p in plan),
              "postgres": sum(p["origin"] == "postgres" for p in plan)}
    os.makedirs(PROJECT_DIR, exist_ok=True)
    path = os.path.join(PROJECT_DIR, "duet_network.qgs")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(build_project_xml(plan, f" ({counts['geoserver']} GeoServer, {counts['postgres']} PostGIS)"))
    return {"path": path, "layers": len(plan), "sources": counts, "note": note}


# --------------------------------------------------------------------------- launching
def find_qgis_exe() -> Optional[str]:
    configured = os.environ.get("QGIS_EXE")
    if configured and os.path.isfile(configured):
        return configured
    if sys.platform == "win32":
        patterns = [r"C:\Program Files\QGIS*\bin\qgis-bin.exe",
                    r"C:\Program Files\QGIS*\bin\qgis-ltr-bin.exe",
                    r"C:\OSGeo4W*\bin\qgis-bin.exe"]
        for pattern in patterns:
            hits = sorted(glob.glob(pattern), reverse=True)
            if hits:
                return hits[0]
    return None


def launch(project_path: str) -> str:
    """Open the project in QGIS Desktop. Returns a short description of how."""
    exe = find_qgis_exe()
    if exe:
        subprocess.Popen([exe, "--project", project_path], close_fds=True)
        return f"launched {os.path.basename(exe)}"
    if sys.platform == "win32":
        os.startfile(project_path)  # type: ignore[attr-defined]  # uses the .qgs file association
        return "opened with the Windows .qgs file association"
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, project_path])
    return f"opened with {opener}"
