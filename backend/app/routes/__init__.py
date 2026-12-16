from app.routes.health import router as health_router
from app.routes.network import router as network_router
from app.routes.gis import router as gis_router
from app.routes.qgis import router as qgis_router
from app.routes.circuits import router as circuits_router

__all__ = ["health_router", "network_router", "gis_router", "qgis_router", "circuits_router"]
