from fastapi import APIRouter
from app.schemas import HealthResponse
from app.controllers import health_controller

router = APIRouter(tags=["General"])


@router.get("/")
def root():
    return health_controller.get_root_info()


@router.get("/health", response_model=HealthResponse)
def health_check():
    return health_controller.get_health_status()
