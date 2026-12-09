from pydantic import BaseModel, Field
from typing import Any, Optional
from datetime import datetime


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    database: Any
    geoserver: Optional[Any] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
