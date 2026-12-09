from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Any, Dict


class DeviceResponse(BaseModel):
    device_id: str
    name: Optional[str] = None
    device_type: str
    subtype: Optional[str] = None
    substation: Optional[str] = None
    nominal_voltage_kv: Optional[float] = None
    hv_kv: Optional[float] = None
    lv_kv: Optional[float] = None
    rated_kva: Optional[float] = None
    rating_a: Optional[float] = None
    impedance_percent: Optional[float] = None
    status: Optional[str] = "IN SERVICE"
    condition: Optional[str] = None
    remarks: Optional[str] = None
    coordinates: Optional[Any] = None  # [longitude, latitude]

    model_config = ConfigDict(from_attributes=True)


class DeviceDetailResponse(BaseModel):
    id: Optional[int] = None
    fid: Optional[float] = None
    asset_id: str
    device_id: Optional[str] = None  # Alias for asset_id
    name: Optional[str] = None
    substation: Optional[str] = None
    table_name: Optional[str] = None
    device_type: Optional[str] = None

    status: Optional[str] = None
    Status: Optional[str] = None
    DeviceType: Optional[str] = None
    device_cla: Optional[str] = None
    remarks: Optional[str] = None

    coordinates: Optional[Any] = None  # [longitude, latitude]
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    geojson: Optional[Any] = None
    geojson_centroid: Optional[Any] = None

    rated_kva: Optional[float] = None
    hv_kv: Optional[float] = None
    lv_v: Optional[float] = None
    impedance_: Optional[float] = None
    vector_gro: Optional[str] = None
    cooling: Optional[str] = None
    mfg_year: Optional[int] = None
    hv_amps: Optional[float] = None
    lv_amps: Optional[float] = None

    rating_a: Optional[float] = None
    voltage_kv: Optional[float] = None
    fault_leve: Optional[float] = None
    poles: Optional[str] = None
    make: Optional[str] = None
    release: Optional[str] = None
    ct_ratio: Optional[str] = None
    fuse_type: Optional[str] = None
    protects_a: Optional[str] = None

    x_site_sub: Optional[str] = None
    x_feeder_i: Optional[str] = None
    x_conditio: Optional[str] = None
    x_operatio: Optional[str] = None
    x_region: Optional[str] = None
    x_latitude: Optional[str] = None
    x_longitud: Optional[str] = None
    x_transfor: Optional[str] = None
    x_hv_node_: Optional[str] = None
    x_lv_node_: Optional[str] = None
    x_transf_1: Optional[str] = None
    x_rated_ca: Optional[str] = None
    x_voltage_: Optional[str] = None
    x_phase: Optional[str] = None
    x_mounting: Optional[str] = None
    x_tap_chan: Optional[str] = None
    x_tap_posi: Optional[str] = None
    x_tap_rang: Optional[str] = None
    x_neutral_: Optional[str] = None
    x_earthing: Optional[str] = None
    x_source_d: Optional[str] = None
    x_target_d: Optional[str] = None

    nominal_voltage_kv: Optional[float] = None
    impedance_percent: Optional[float] = None

    model_config = ConfigDict(extra="allow", from_attributes=True)



class JunctionResponse(BaseModel):
    junction_id: str
    name: Optional[str] = None
    junction_type: str
    voltage_level_kv: float
    substation: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class LineResponse(BaseModel):
    line_id: str
    line_name: Optional[str] = None
    feeder_id: Optional[str] = None
    from_asset: str
    to_asset: str
    operating_voltage_kv: float
    phase: Optional[str] = None
    construction_type: Optional[str] = None
    conductor_type: Optional[str] = None
    length_m: Optional[float] = None
    status: Optional[str] = None
    condition: Optional[str] = None
    remarks: Optional[str] = None
    substation: Optional[str] = None
    coordinates: Optional[Any] = None  # List of [longitude, latitude] GPS points

    model_config = ConfigDict(from_attributes=True)


class TraceRequest(BaseModel):
    start_asset_id: str
    direction: Optional[str] = "downstream"  # "downstream", "upstream", or "both"


class TraceResponse(BaseModel):
    status: str = "success"
    start_asset_id: str
    direction: str
    total_lines_traced: int
    total_devices_energized: int
    traced_line_ids: List[str]
    energized_devices: List[str]
    stopped_at_open_switches: List[str] = []


class SwitchToggleRequest(BaseModel):
    new_status: Optional[str] = None  # Optional: "OPEN", "CLOSED", "TRIPPED". If omitted, toggles automatically.


class SwitchToggleResponse(BaseModel):
    status: str = "success"
    asset_id: str
    device_type: str
    table: str
    previous_status: str
    current_status: str
    message: str


class SubstationAssetSummary(BaseModel):
    total_components: int = 0
    air_circuit_breakers: int = 0
    breakers: int = 0
    bus_couplers: int = 0
    busbars: int = 0
    distribution_lines: int = 0
    total_line_length_m: float = 0.0
    distribution_transformers: int = 0
    fuses: int = 0
    load_break_switches: int = 0
    poles: int = 0
    structure_boundaries: int = 0
    switches: int = 0


class SubstationResponse(BaseModel):
    id: int
    fid: Optional[float] = None
    substation_id: str
    name: str
    substation_code: Optional[str] = None
    facility_type: Optional[str] = None
    owner: Optional[str] = None
    voltage_hv_kv: Optional[float] = None
    voltage_lv_kv: Optional[float] = None
    total_capacity_mva: Optional[float] = None
    status: Optional[str] = "IN SERVICE"
    site_substation: Optional[str] = None
    region: Optional[str] = None
    circle: Optional[str] = None
    area: Optional[str] = None
    division: Optional[str] = None
    subdivision: Optional[str] = None
    drawing_number: Optional[str] = None
    description: Optional[str] = None
    transformer_count: Optional[int] = None
    incoming_feeders_count: Optional[int] = None
    outgoing_ways_count: Optional[int] = None
    peak_demand_kva: Optional[float] = None
    firm_capacity: Optional[str] = None
    scada_enabled: Optional[str] = None
    control_type: Optional[str] = None
    earthing_type: Optional[str] = None
    condition: Optional[str] = None
    remarks: Optional[str] = None
    hv_bus_configuration: Optional[str] = None
    lv_bus_configuration: Optional[str] = None
    feeder_id: Optional[str] = None
    source_device: Optional[str] = None
    number_of_busbars: Optional[int] = None
    latitude_dms: Optional[str] = None
    longitude_dms: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    center_coordinates: Optional[List[float]] = None  # [longitude, latitude]
    boundary_geometry: Optional[Any] = None  # GeoJSON Polygon / MultiPolygon
    assets_summary: Optional[SubstationAssetSummary] = None
    raw_attributes: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(extra="allow", from_attributes=True)


class SubstationComponentItem(BaseModel):
    id: Optional[int] = None
    fid: Optional[float] = None
    asset_id: str
    device_id: Optional[str] = None
    name: Optional[str] = None
    substation: Optional[str] = None
    component_type: str
    table_name: str
    status: Optional[str] = None
    Status: Optional[str] = None
    DeviceType: Optional[str] = None
    rating_a: Optional[float] = None
    voltage_kv: Optional[float] = None
    hv_kv: Optional[float] = None
    lv_v: Optional[float] = None
    rated_kva: Optional[float] = None
    impedance_: Optional[float] = None
    vector_gro: Optional[str] = None
    cooling: Optional[str] = None
    mfg_year: Optional[int] = None
    fault_leve: Optional[float] = None
    poles: Optional[str] = None
    make: Optional[str] = None
    fuse_type: Optional[str] = None
    remarks: Optional[str] = None
    coordinates: Optional[Any] = None  # [longitude, latitude]
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    geojson: Optional[Any] = None
    geojson_centroid: Optional[Any] = None

    model_config = ConfigDict(extra="allow", from_attributes=True)


class SubstationComponentsResponse(BaseModel):
    substation_id: str
    requested_type: str
    total_count: int
    components: List[SubstationComponentItem]

    model_config = ConfigDict(from_attributes=True)


