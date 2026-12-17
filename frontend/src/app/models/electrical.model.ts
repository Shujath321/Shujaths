export interface Device {
  device_id: string;
  asset_id?: string;
  name: string;
  device_type: string;
  subtype?: string;
  substation?: string;
  nominal_voltage_kv?: number;
  voltage_kv?: number;
  hv_kv?: number;
  lv_kv?: number;
  lv_v?: number;
  rated_kva?: number;
  rating_a?: number;
  impedance_percent?: number;
  impedance_?: number;
  status: string;
  condition?: string;
  remarks?: string;
  coordinates?: [number, number];
  latitude?: number;
  longitude?: number;
  [key: string]: any;
}

export interface Line {
  line_id: string;
  line_name?: string;
  feeder_id?: string;
  from_asset: string;
  to_asset: string;
  operating_voltage_kv: number;
  phase?: string;
  construction_type?: string;
  conductor_type?: string;
  length_m?: number;
  status?: string;
  condition?: string;
  remarks?: string;
  coordinates?: number[][];
}

export interface Substation {
  id: number;
  substation_id: string;
  name: string;
  facility_type?: string;
  owner?: string;
  voltage_hv_kv?: number;
  voltage_lv_kv?: number;
  total_capacity_mva?: number;
  status?: string;
  region?: string;
  center_coordinates?: [number, number];
  assets_summary?: {
    total_components: number;
    air_circuit_breakers: number;
    breakers: number;
    bus_couplers: number;
    busbars: number;
    distribution_lines: number;
    total_line_length_m: number;
    distribution_transformers: number;
    fuses: number;
    load_break_switches: number;
    poles: number;
    structure_boundaries: number;
    switches: number;
  };
}

export interface TraceResponse {
  status: string;
  start_asset_id: string;
  direction: string;
  total_lines_traced: number;
  total_devices_energized: number;
  traced_line_ids: string[];
  energized_devices: string[];
  stopped_at_open_switches: string[];
}

export interface SubstationComponentItem {
  id?: number;
  fid?: number;
  asset_id: string;
  device_id?: string;
  name?: string;
  substation?: string;
  component_type: string;
  table_name: string;
  status?: string;
  rating_a?: number;
  voltage_kv?: number;
  hv_kv?: number;
  lv_v?: number;
  rated_kva?: number;
  impedance_?: number;
  vector_gro?: string;
  cooling?: string;
  mfg_year?: number;
  fault_leve?: number;
  poles?: string;
  make?: string;
  fuse_type?: string;
  remarks?: string;
  coordinates?: [number, number];
  latitude?: number;
  longitude?: number;
  geojson?: any;
  geojson_centroid?: any;
  [key: string]: any;
}

export interface SubstationComponentsResponse {
  substation_id: string;
  requested_type: string;
  total_count: number;
  components: SubstationComponentItem[];
}

// ---------------- Multi-Circuit Visualization ----------------

export type InfrastructureType = 'OVERHEAD' | 'UNDERGROUND' | 'UNSPECIFIED';

export interface CircuitSegment {
  line_id: string;
  name?: string;
  circuit_id: string;      // the circuit this copy of the section is listed under
  circuit_run: number;
  circuits: string[];      // every circuit passing through this section (shared infrastructure)
  feeder_id?: string;
  from_asset: string;
  to_asset: string;
  voltage_kv?: number;
  phase?: string;
  construction_type?: string;
  infrastructure_type: InfrastructureType;
  conductor?: string;
  circuit_count: number;
  length_m?: number;
  status?: string;
  connectivity_status: string;
  supporting_structures: string[];
  attributes: Record<string, any>;
  geometry?: any; // GeoJSON LineString / MultiLineString
}

export interface CircuitSummary {
  circuit_id: string;
  feeder_id?: string;
  name: string;
  voltage_kv?: number;
  voltage_levels_kv: number[];
  phase?: string;
  infrastructure_types: string[];
  construction_types: string[];
  conductors: string[];
  max_parallel_circuits: number;
  segment_count: number;
  total_length_m: number;
  status: string;
  connectivity_status: string;
  connectivity_reason?: string;
  source_asset?: string;
  end_asset?: string;
  circuit_run: number;
  via?: string;
  path_assets: string[];
  member_assets: string[];
  stopped_at_open_switches: string[];
  supporting_structures: string[];
  display_order: number;
  segments: CircuitSegment[];
}

export interface CircuitDetail extends CircuitSummary {
  specifications: Record<string, any>;
}

export interface StructureSummary {
  structure_id: string;
  name?: string;
  structure_type: string;
  voltage_kv?: number;
  status?: string;
  declared_circuits?: number;
  circuit_count: number;
  circuit_ids: string[];
  coordinates?: [number, number];
}

export interface CircuitListResponse {
  substation_id: string;
  total_circuits: number;
  total_segments: number;
  total_structures: number;
  circuits: CircuitSummary[];
  structures: StructureSummary[];
  warnings: string[];
}

export interface JumperConnection {
  jumper_id: string;
  circuit_id: string;
  circuit_run: number;
  kind: 'THROUGH' | 'TERMINATION';
  termination_side?: 'INCOMING' | 'OUTGOING';
  from_line_id?: string;
  to_line_id?: string;
  from_asset?: string;
  to_asset?: string;
  status: 'CONNECTED' | 'DISCONNECTED' | 'UNVERIFIED';
  derived: boolean;
}

export interface StructureCircuitsResponse {
  structure: StructureSummary;
  circuits: CircuitSummary[];
  jumpers: JumperConnection[];
  warnings: string[];
}

/** Emitted so a Pole Elevation View can open for a pole / tower and the circuits it carries. */
export interface PoleElevationRequest {
  structureId: string;
  circuitIds: string[];
}

export interface NavItem {
  id: string;
  label: string;
  icon?: string;
  badge?: string;
}
