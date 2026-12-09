from fastapi import APIRouter, Depends, HTTPException, status
from typing import List, Optional
from sqlalchemy.orm import Session
from app.config import get_db
from app.schemas import (
    DeviceResponse,
    DeviceDetailResponse,
    JunctionResponse,
    LineResponse,
    TraceRequest,
    TraceResponse,
    SwitchToggleRequest,
    SwitchToggleResponse,
    SubstationResponse,
    SubstationComponentsResponse,
)

from app.controllers import network_controller

router = APIRouter(prefix="/api/v1", tags=["Electrical Network"])


@router.get("/devices", response_model=List[DeviceResponse])
def list_devices(db: Session = Depends(get_db)):
    return network_controller.get_all_devices(db)


@router.get("/devices/{device_id}", response_model=DeviceDetailResponse)
def get_device(device_id: str, db: Session = Depends(get_db)):
    device = network_controller.get_device_by_id(db, device_id)
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID '{device_id}' was not found in database.",
        )
    return device


@router.get("/junctions", response_model=List[JunctionResponse])
def list_junctions(db: Session = Depends(get_db)):
    return network_controller.get_all_junctions(db)


@router.get("/lines", response_model=List[LineResponse])
def list_lines(db: Session = Depends(get_db)):
    return network_controller.get_all_lines(db)


@router.post("/network/trace", response_model=TraceResponse)
def run_trace(request: TraceRequest, db: Session = Depends(get_db)):

    return network_controller.trace_network(db, request)


@router.patch("/switches/{switch_id}/toggle", response_model=SwitchToggleResponse)
def toggle_switch_status(
    switch_id: str,
    req: Optional[SwitchToggleRequest] = None,
    db: Session = Depends(get_db),
):
    return network_controller.toggle_switch(db, switch_id, req)


@router.get("/substations", response_model=List[SubstationResponse])
def list_substations(db: Session = Depends(get_db)):
    return network_controller.get_all_substations(db)


@router.get("/substations/{substation_id}", response_model=SubstationResponse)
def get_substation(substation_id: str, db: Session = Depends(get_db)):
    sub = network_controller.get_substation_by_id(db, substation_id)
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Substation '{substation_id}' was not found in database.",
        )
    return sub


@router.get("/substations/{substation_id}/components", response_model=SubstationComponentsResponse)
def get_substation_components(
    substation_id: str,
    component_type: Optional[str] = "all",
    db: Session = Depends(get_db),
):

    return network_controller.get_substation_components(db, substation_id, component_type)


@router.get("/substations/{substation_id}/components/{component_type}", response_model=SubstationComponentsResponse)
def get_substation_components_by_type(
    substation_id: str,
    component_type: str,
    db: Session = Depends(get_db),
):

    return network_controller.get_substation_components(db, substation_id, component_type)



