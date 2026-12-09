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

export interface NavItem {
  id: string;
  label: string;
  icon?: string;
  badge?: string;
}
