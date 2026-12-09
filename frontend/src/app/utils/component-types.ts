export interface ComponentTypeOption {
  value: string;
  label: string;
  count: number;
}

export const SUBSTATION_COMPONENT_OPTIONS: ComponentTypeOption[] = [
  { value: 'ALL', label: 'All Asset Classes', count: 120 },
  { value: 'fuse', label: '⚡ Fuse', count: 3 },
  { value: 'distribution_transformer', label: '⚡ Distribution Transformer', count: 3 },
  { value: 'air_cb', label: '⚡ Air Circuit Breaker - ACB', count: 3 },
  { value: 'breaker', label: '⚡ Circuit Breaker - MCCB', count: 14 },
  { value: 'load_break_switch', label: '⚡ Load Break Switch - SFU', count: 15 },
  { value: 'switch', label: '⚡ Air-Break Switch - ABS', count: 5 },
  { value: 'bus_bar', label: '⚡ Bus Bar', count: 4 },
  { value: 'bus_coupler', label: '⚡ Bus Coupler', count: 1 },
  { value: 'distribution_line', label: '⚡ Distribution Line', count: 58 },
  { value: 'pole', label: '⚡ Pole', count: 11 },
  { value: 'structure_boundary', label: '⚡ Structure Boundary', count: 3 },
];
