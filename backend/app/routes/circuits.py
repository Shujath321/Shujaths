from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.config import get_db
from app.schemas.circuit import (
    CircuitListResponse,
    CircuitDetailResponse,
    StructureCircuitsResponse,
)
from app.controllers import circuit_controller

router = APIRouter(prefix="/api/v1", tags=["Multi-Circuit Visualization"])


@router.get("/circuits", response_model=CircuitListResponse)
def list_circuits(
    substation_id: str = "all",
    infrastructure: str = "all",
    db: Session = Depends(get_db),
):
    """All circuits with geometry, configuration, status and connectivity.

    `infrastructure` filters sections: all | overhead | underground | unspecified.
    """
    return circuit_controller.get_circuits(db, substation_id, infrastructure)


@router.get("/circuits/{circuit_id}", response_model=CircuitDetailResponse)
def get_circuit(circuit_id: str, db: Session = Depends(get_db)):
    circuit = circuit_controller.get_circuit_by_id(db, circuit_id)
    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit '{circuit_id}' was not found.",
        )
    return circuit


@router.get("/structures/{structure_id}/circuits", response_model=StructureCircuitsResponse)
def get_structure_circuits(structure_id: str, db: Session = Depends(get_db)):
    """Circuits and jumper connections at one pole or tower (feeds the Pole Elevation View)."""
    result = circuit_controller.get_structure_circuits(db, structure_id)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pole or tower '{structure_id}' was not found.",
        )
    return result
