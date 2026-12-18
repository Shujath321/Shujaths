from pydantic import BaseModel, ConfigDict
from typing import Optional, List, Any, Dict


class CircuitSegment(BaseModel):
    """One physical line section (a row of the 'distribution line' table) belonging to a circuit."""

    line_id: str
    name: Optional[str] = None
    circuit_id: str  # the circuit this copy of the section is listed under
    circuit_run: int = 1  # which parallel run of that circuit this is
    circuits: List[str] = []  # every circuit that passes through this section (shared infrastructure)
    feeder_id: Optional[str] = None
    from_asset: str
    to_asset: str
    voltage_kv: Optional[float] = None
    phase: Optional[str] = None
    construction_type: Optional[str] = None
    infrastructure_type: str = "UNSPECIFIED"  # OVERHEAD | UNDERGROUND | UNSPECIFIED
    conductor: Optional[str] = None
    circuit_count: int = 1  # parallel circuits carried by this section (no_of_circuits)
    length_m: Optional[float] = None
    status: Optional[str] = None
    connectivity_status: str = "UNVERIFIED"
    supporting_structures: List[str] = []  # pole / tower asset ids this section hangs on or terminates at
    attributes: Dict[str, Any] = {}
    geometry: Optional[Any] = None  # GeoJSON LineString / MultiLineString (EPSG:4326)

    model_config = ConfigDict(from_attributes=True)


class CircuitSummary(BaseModel):
    circuit_id: str
    feeder_id: Optional[str] = None
    name: str
    voltage_kv: Optional[float] = None  # set only when the whole circuit is at one voltage
    voltage_levels_kv: List[float] = []
    phase: Optional[str] = None
    infrastructure_types: List[str] = []
    construction_types: List[str] = []
    conductors: List[str] = []
    max_parallel_circuits: int = 1
    segment_count: int = 0
    total_length_m: float = 0.0
    status: str = "UNVERIFIED"  # worst line status in the circuit
    connectivity_status: str = "UNVERIFIED"
    connectivity_reason: Optional[str] = None
    source_asset: Optional[str] = None  # endpoint the circuit starts at
    end_asset: Optional[str] = None  # endpoint the circuit ends at (a busbar / board group or a pole)
    circuit_run: int = 1  # parallel run number when the route has parallel cables
    via: Optional[str] = None  # what tells this route apart from another with the same endpoints
    path_assets: List[str] = []  # every node from source to end, in order
    member_assets: List[str] = []  # outgoing feeders served by the end group
    stopped_at_open_switches: List[str] = []
    supporting_structures: List[str] = []
    display_order: int = 0  # stable index the UI uses to pick a distinct colour
    segments: List[CircuitSegment] = []

    model_config = ConfigDict(from_attributes=True)


class StructureSummary(BaseModel):
    """A pole or tower with the number of circuits it carries."""

    structure_id: str
    name: Optional[str] = None
    structure_type: str = "Pole"
    voltage_kv: Optional[float] = None
    status: Optional[str] = None
    declared_circuits: Optional[int] = None  # no_of_circuits recorded on the pole itself
    circuit_count: int = 0  # derived from the lines attached to it
    circuit_ids: List[str] = []
    coordinates: Optional[Any] = None  # [longitude, latitude]

    model_config = ConfigDict(from_attributes=True)


class CircuitListResponse(BaseModel):
    substation_id: str
    total_circuits: int
    total_segments: int
    total_structures: int
    circuits: List[CircuitSummary]
    structures: List[StructureSummary]
    warnings: List[str] = []


class CircuitDetailResponse(CircuitSummary):
    specifications: Dict[str, Any] = {}


class JumperConnection(BaseModel):
    """A connection made at a structure between two line sections of the same circuit.

    Jumpers are not stored in the database yet, so they are derived from the topology:
    an incoming and an outgoing section meeting at a pole form a THROUGH jumper, a single
    section ending at a pole is a TERMINATION.
    """

    jumper_id: str
    circuit_id: str
    circuit_run: int = 1
    kind: str  # THROUGH | TERMINATION
    termination_side: Optional[str] = None  # INCOMING | OUTGOING, only for TERMINATION
    from_line_id: Optional[str] = None
    to_line_id: Optional[str] = None
    from_asset: Optional[str] = None
    to_asset: Optional[str] = None
    status: str = "UNVERIFIED"  # CONNECTED | DISCONNECTED | UNVERIFIED
    derived: bool = True


class StructureCircuitsResponse(BaseModel):
    structure: StructureSummary
    circuits: List[CircuitSummary]
    jumpers: List[JumperConnection]
    warnings: List[str] = []
