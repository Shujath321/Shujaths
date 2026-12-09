from app.config import settings, check_db_connection
from app.services import geoserver_service


def get_root_info() -> dict:
    return {
        "message": f"Welcome to {settings.APP_NAME}",
        "environment": settings.APP_ENV,
        "docs_url": "/docs",
        "health_url": "/health",
    }


def get_health_status() -> dict:
    db_status = check_db_connection()
    gs_status = geoserver_service.check_connection()
    overall_status = (
        "healthy"
        if db_status.get("status") == "connected" and gs_status.get("status") == "connected"
        else "degraded"
    )
    return {
        "status": overall_status,
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": db_status,
        "geoserver": gs_status,
    }
