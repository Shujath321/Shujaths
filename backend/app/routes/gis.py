# Minimal stand-in for the missing app/routes/gis.py (it was excluded by .gitignore).
# Exposes the existing GeoServerService helpers; replace with the team's original if available.
from fastapi import APIRouter
from app.services import geoserver_service

router = APIRouter(prefix="/api/v1/gis", tags=["GIS / GeoServer"])


@router.get("/config")
def gis_config():
    return geoserver_service.get_gis_config()


@router.get("/geoserver/status")
def geoserver_status():
    return geoserver_service.check_connection()


@router.get("/layers")
def geoserver_layers():
    return geoserver_service.get_published_layers()