from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from app.services import qgis_service

router = APIRouter(prefix="/api/v1/qgis", tags=["QGIS"])

_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


@router.get("/project")
def download_project(source: str = Query("auto", description="auto | postgres | geoserver")):
    """Download the generated QGIS project (.qgs); open it with QGIS yourself."""
    try:
        info = qgis_service.write_project(source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return FileResponse(info["path"], media_type="application/xml",
                        filename="duet_network.qgs")


@router.post("/open")
def open_in_qgis(request: Request,
                 source: str = Query("auto", description="auto | postgres | geoserver")):
    """Generate the project and launch QGIS Desktop on the machine running this backend.

    Only accepted from the same machine, because it starts a program on the server.
    """
    client = request.client.host if request.client else ""
    if client not in _LOCAL_HOSTS:
        raise HTTPException(status_code=403, detail="QGIS can only be launched from the machine running the backend.")
    try:
        info = qgis_service.write_project(source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        how = qgis_service.launch(info["path"])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Project written to {info['path']} but QGIS could not be started: {exc}")
    return {"status": "success", "layers": info["layers"], "sources": info["sources"],
            "project_file": info["path"], "launch": how, "note": info["note"]}
