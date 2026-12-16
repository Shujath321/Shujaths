import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { APP_CONFIG } from '../utils/config';
import {
  Device,
  Line,
  Substation,
  TraceResponse,
  SubstationComponentsResponse,
  CircuitListResponse,
  CircuitDetail,
  StructureCircuitsResponse
} from '../models/electrical.model';

@Injectable({
  providedIn: 'root'
})
export class NetworkService {
  private readonly baseUrl = APP_CONFIG.apiBaseUrl;

  constructor(private http: HttpClient) {}

  getBaseUrl(): string {
    return this.baseUrl;
  }

  // 1. Devices & Assets
  getDevices(): Observable<Device[]> {
    return this.http.get<Device[]>(`${this.baseUrl}/devices`);
  }

  getDevice(deviceId: string): Observable<Device> {
    return this.http.get<Device>(`${this.baseUrl}/devices/${deviceId}`);
  }

  // 2. Lines & Topology
  getLines(): Observable<Line[]> {
    return this.http.get<Line[]>(`${this.baseUrl}/lines`);
  }

  // 3. Substations
  getSubstations(): Observable<Substation[]> {
    return this.http.get<Substation[]>(`${this.baseUrl}/substations`);
  }

  getSubstation(id: string): Observable<Substation> {
    return this.http.get<Substation>(`${this.baseUrl}/substations/${id}`);
  }

  // 4. Substation Components Filter (All 11 Component Types)
  getSubstationComponents(
    substationId: string,
    componentType: string = 'all'
  ): Observable<SubstationComponentsResponse> {
    return this.http.get<SubstationComponentsResponse>(
      `${this.baseUrl}/substations/${substationId}/components/${componentType}`
    );
  }

  // 5. Network Trace & Operations
  runTrace(startAssetId: string, direction: string = 'downstream'): Observable<TraceResponse> {
    return this.http.post<TraceResponse>(`${this.baseUrl}/network/trace`, {
      start_asset_id: startAssetId,
      direction: direction
    });
  }

  // 6. Multi-Circuit Visualization
  getCircuits(
    substationId: string = 'all',
    infrastructure: string = 'all'
  ): Observable<CircuitListResponse> {
    return this.http.get<CircuitListResponse>(`${this.baseUrl}/circuits`, {
      params: { substation_id: substationId, infrastructure }
    });
  }

  getCircuit(circuitId: string): Observable<CircuitDetail> {
    return this.http.get<CircuitDetail>(`${this.baseUrl}/circuits/${encodeURIComponent(circuitId)}`);
  }

  getStructureCircuits(structureId: string): Observable<StructureCircuitsResponse> {
    return this.http.get<StructureCircuitsResponse>(
      `${this.baseUrl}/structures/${encodeURIComponent(structureId)}/circuits`
    );
  }

  openInQgis(source: 'auto' | 'postgres' | 'geoserver' = 'auto'): Observable<any> {
    return this.http.post(`${this.baseUrl}/qgis/open?source=${source}`, {});
  }

  getQgisProjectUrl(source: 'auto' | 'postgres' | 'geoserver' = 'auto'): string {
    return `${this.baseUrl}/qgis/project?source=${source}`;
  }

  toggleSwitch(switchId: string): Observable<any> {
    return this.http.patch(`${this.baseUrl}/switches/${switchId}/toggle`, {});
  }
}
