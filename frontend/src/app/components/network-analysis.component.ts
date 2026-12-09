import { Component, OnInit, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { NetworkService } from '../services/network.service';
import { Substation, Device, TraceResponse, SubstationComponentItem } from '../models/electrical.model';
import { SUBSTATION_COMPONENT_OPTIONS, ComponentTypeOption } from '../utils/component-types';
import { getBadgeClass } from '../utils/map.utils';
import { NetworkMapComponent } from './network-map.component';

@Component({
  selector: 'app-network-analysis',
  standalone: true,
  imports: [CommonModule, FormsModule, NetworkMapComponent],
  template: `
    <div class="flex-1 flex flex-col h-full bg-[#2a2d31] overflow-hidden text-gray-200">
      
      <!-- Ask Question Top Bar -->
      <div class="px-5 py-2.5 bg-[#202326] border-b border-[#31353a] flex items-center gap-3">
        <div class="flex-1 flex items-center bg-[#2b2e33] rounded-full px-4 py-1.5 border border-[#3e4248]">
          <span class="text-gray-400 mr-2">🔍</span>
          <input
            type="text"
            [(ngModel)]="searchPrompt"
            (keyup.enter)="onSearchClick()"
            placeholder="Ask a question or enter Asset ID..."
            class="bg-transparent border-0 outline-none text-xs text-gray-100 w-full placeholder-gray-400"
          />
          <button (click)="onSearchClick()" class="text-sky-400 hover:text-sky-300 text-sm font-bold pl-2">
            ➤
          </button>
        </div>
      </div>

      <!-- Main Work Area Split Grid -->
      <div class="flex-1 grid grid-cols-12 grid-rows-1 gap-0 overflow-hidden">
        
        <!-- LEFT COLUMN: Search & Matching Elements -->
        <div class="col-span-5 border-r border-[#383c42] bg-[#292c30] flex flex-col h-full">
          
          <!-- Search Criteria Form -->
          <div class="p-4 border-b border-[#363a40] space-y-3 bg-[#24272b]">
            <div class="flex items-center gap-2">
              <div class="flex-1">
                <input
                  type="text"
                  [(ngModel)]="searchAssetId"
                  (keyup.enter)="onSearchClick()"
                  placeholder="Asset ID (e.g. SS01-HFG-TR1).."
                  class="w-full bg-[#1e2023] border border-[#444850] rounded px-3 py-1.5 text-xs text-white placeholder-gray-400 focus:border-sky-500 outline-none font-mono"
                />
              </div>

              <span class="text-xs font-bold text-gray-300 px-1">OR</span>

              <div class="w-32">
                <select
                  [(ngModel)]="selectedArea"
                  (change)="onAreaChange()"
                  class="w-full bg-[#1e2023] border border-[#444850] rounded px-2 py-1.5 text-xs text-white focus:border-sky-500 outline-none cursor-pointer"
                >
                  <option *ngFor="let sub of substations" [value]="sub.substation_id">
                    {{ sub.substation_id }} ({{ sub.name || sub.substation_id }})
                  </option>
                  <option *ngIf="substations.length === 0" value="SS01">SS01</option>
                  <option value="ALL">All Areas</option>
                </select>
              </div>

              <div class="flex-1">
                <select
                  [(ngModel)]="selectedAssetClass"
                  (change)="onAssetClassChange()"
                  class="w-full bg-[#1e2023] border border-[#444850] rounded px-2 py-1.5 text-xs text-white focus:border-sky-500 outline-none cursor-pointer"
                >
                  <option *ngFor="let opt of componentOptions" [value]="opt.value">
                    {{ opt.label }} ({{ opt.count }})
                  </option>
                </select>
              </div>
            </div>

            <!-- Action Buttons: Search and Analyse -->
            <div class="flex items-center gap-3 pt-1">
              <button
                (click)="onSearchClick()"
                class="px-5 py-1.5 bg-[#40444a] hover:bg-[#4d525a] text-gray-100 text-xs font-semibold rounded border border-[#525760] shadow-sm transition-all"
              >
                Search
              </button>

              <button
                (click)="runAnalysis()"
                [disabled]="selectedNodes.length === 0"
                class="px-5 py-1.5 bg-gradient-to-r from-sky-600 to-cyan-600 hover:from-sky-500 hover:to-cyan-500 disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-semibold rounded border border-sky-400 shadow transition-all flex items-center gap-1.5"
              >
                <span>⚡</span>
                <span>Analyse</span>
              </button>

              <span *ngIf="isAnalyzing" class="text-xs text-sky-400 animate-pulse">Running trace...</span>
            </div>
          </div>

          <!-- Matching Elements Header & Scrollable List -->
          <div class="flex-1 flex flex-col min-h-0 bg-[#26282c]">
            <div class="px-4 py-2 bg-[#202225] border-b border-[#363a40] flex items-center justify-between text-xs text-gray-300 font-semibold">
              <span class="flex items-center gap-1.5">
                <span class="text-[10px]">▼</span>
                <span>Matching elements ({{ filteredElements.length }})</span>
              </span>
              <span class="text-[11px] text-gray-400 font-normal">Select node to inspect</span>
            </div>

            <div class="flex-1 overflow-y-auto divide-y divide-[#32363c]">
              <!-- Loading State -->
              <div *ngIf="isLoading" class="p-6 text-center text-xs text-sky-400 flex items-center justify-center gap-2">
                <span class="animate-pulse font-mono">⏳</span>
                <span>Connecting to backend at http://127.0.0.1:8000...</span>
              </div>

              <!-- Error State -->
              <div *ngIf="!isLoading && errorMessage" class="p-4 bg-rose-950/40 border border-rose-800/60 rounded m-3 text-xs text-rose-300">
                <div class="font-bold flex items-center gap-1.5">
                  <span>⚠️</span> {{ errorMessage }}
                </div>
                <button (click)="loadSubstationComponents()" class="mt-2.5 px-3 py-1 bg-rose-800 hover:bg-rose-700 text-white rounded text-[11px] font-semibold transition-colors">
                  Reset & Load SS01
                </button>
              </div>

              <!-- Empty State -->
              <div *ngIf="!isLoading && !errorMessage && filteredElements.length === 0" class="p-6 text-center text-xs text-gray-400">
                No matching elements found.
              </div>

              <!-- Elements Cards -->
              <div
                *ngFor="let item of filteredElements"
                (click)="toggleNodeSelection(item)"
                [class]="isSelected(item.id) 
                  ? 'p-3 bg-[#333a44] border-l-4 border-sky-400 cursor-pointer transition-colors' 
                  : 'p-3 hover:bg-[#2c3035] cursor-pointer transition-colors border-l-4 border-transparent'"
              >
                <div class="flex items-start gap-2.5">
                  <div class="mt-0.5">
                    <span *ngIf="isSelected(item.id)" class="text-sky-400 text-xs">◉</span>
                    <span *ngIf="!isSelected(item.id)" class="text-gray-500 text-xs">○</span>
                  </div>
                  <div class="flex-1 min-w-0">
                    <div class="flex items-center justify-between gap-2">
                      <span class="text-xs font-bold text-gray-100 truncate">{{ item.id }}</span>
                      <span class="text-[10px] px-1.5 py-0.5 rounded uppercase font-mono font-semibold"
                        [ngClass]="getBadge(item.type)"
                      >
                        {{ item.type }}
                      </span>
                    </div>
                    <div class="text-[11px] text-gray-400 truncate mt-0.5">{{ item.name }}</div>
                    <div class="flex items-center gap-3 text-[10px] text-gray-400 mt-1">
                      <span *ngIf="item.voltage">{{ item.voltage }} kV</span>
                      <span *ngIf="item.rating_a" class="text-sky-300 font-mono">{{ item.rating_a }} A</span>
                      <span *ngIf="item.rated_kva" class="text-amber-300 font-mono">{{ item.rated_kva }} kVA</span>
                      <span *ngIf="item.status" [class]="item.status === 'CLOSED' || item.status === 'IN SERVICE' ? 'text-emerald-400' : 'text-rose-400'">
                        {{ item.status }}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Selected Nodes Footer Panel -->
          <div class="p-3 bg-[#1e2023] border-t border-[#363a40]">
            <div class="flex items-center justify-between text-xs mb-2">
              <span class="font-bold text-gray-300">Selected Nodes ({{ selectedNodes.length }})</span>
              <button
                (click)="clearSelection()"
                class="text-[11px] text-sky-400 hover:text-sky-300 underline cursor-pointer"
              >
                Clear selection
              </button>
            </div>

            <!-- Chips Container -->
            <div class="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto">
              <span
                *ngFor="let node of selectedNodes"
                class="inline-flex items-center gap-1.5 px-2 py-1 rounded bg-[#2e333b] border border-[#444a54] text-xs text-sky-200 font-mono"
              >
                <span>{{ node.id }}</span>
                <button (click)="removeNode(node.id, $event)" class="text-gray-400 hover:text-white font-bold ml-1">
                  ✕
                </button>
              </span>
              <span *ngIf="selectedNodes.length === 0" class="text-xs text-gray-400 italic">
                No nodes selected. Click any matching element above.
              </span>
            </div>
          </div>
        </div>
        <!-- RIGHT COLUMN: Simulator Source OpenLayers Map -->
        <app-network-map
          [selectedArea]="selectedArea"
          [lastTrace]="lastTrace"
          (itemClick)="toggleNodeSelection($event)"
        ></app-network-map>


      </div>
    </div>
  `
})
export class NetworkAnalysisComponent implements OnInit {
  @ViewChild(NetworkMapComponent, { static: true }) mapView?: NetworkMapComponent;

  // Search parameters
  searchPrompt: string = '';
  searchAssetId: string = '';
  selectedArea: string = 'SS01';
  selectedAssetClass: string = 'ALL';
  componentOptions: ComponentTypeOption[] = SUBSTATION_COMPONENT_OPTIONS;

  // Data lists
  substations: Substation[] = [];
  currentComponents: any[] = [];
  filteredElements: any[] = [];
  selectedNodes: any[] = [];
  isLoading: boolean = true;
  errorMessage: string | null = null;

  // Trace state
  isAnalyzing: boolean = false;
  lastTrace: TraceResponse | null = null;

  constructor(private networkService: NetworkService) {}

  ngOnInit() {
    this.loadNetworkData();
  }

  loadNetworkData() {
    this.isLoading = true;
    this.errorMessage = null;

    // 1. In Area: Call all substations API
    this.networkService.getSubstations().subscribe({
      next: (subs) => {
        this.substations = subs;
        if (subs.length > 0 && !this.selectedArea) {
          this.selectedArea = subs[0].substation_id;
        }
        // 2. Fetch components for selected substation (e.g. SS01)
        this.loadSubstationComponents();
      },
      error: (err) => {
        console.error('Failed to load substations:', err);
        this.selectedArea = 'SS01';
        this.loadSubstationComponents();
      }
    });

    // Note: No call to /api/v1/lines as requested!
  }

  onSearchClick() {
    const aid = (this.searchAssetId || this.searchPrompt).trim();
    if (aid) {
      // User entered an Asset ID: call ONLY the device API
      this.callDeviceApi(aid);
    } else {
      // Empty: load components for selected substation and asset class
      this.loadSubstationComponents();
    }
  }

  private callDeviceApi(assetId: string) {
    this.isLoading = true;
    this.errorMessage = null;
    this.mapView?.clearSearchHighlight();

    // Call ONLY this API: GET /api/v1/devices/{asset_id}
    this.networkService.getDevice(assetId).subscribe({
      next: (device: Device) => {
        this.isLoading = false;
        const item = this.mapDeviceToItem(device);
        this.currentComponents = [item];
        this.filteredElements = [item];
        this.selectedNodes = [item];

        this.mapView?.renderComponents([item]);
        this.mapView?.highlightAsset(item);
      },
      error: (err: any) => {
        this.isLoading = false;
        this.filteredElements = [];
        this.selectedNodes = [];
        this.mapView?.clearMarkers();
        this.errorMessage = `Asset with ID "${assetId}" was not found in the database.`;
      }
    });
  }

  onAreaChange() {
    this.searchAssetId = '';
    this.loadSubstationComponents();
  }

  onAssetClassChange() {
    this.searchAssetId = '';
    this.loadSubstationComponents();
  }

  loadSubstationComponents() {
    this.isLoading = true;
    this.errorMessage = null;
    this.mapView?.clearSearchHighlight();

    const compType = this.selectedAssetClass === 'ALL' ? 'all' : this.selectedAssetClass;
    const subId = this.selectedArea === 'ALL' ? 'all' : this.selectedArea;

    // Call substation components API: GET /api/v1/substations/{substation_id}/components/{component_type}
    this.networkService.getSubstationComponents(subId, compType).subscribe({
      next: (res) => {
        this.isLoading = false;
        const mapped = res.components.map(c => this.mapComponentItem(c));
        this.currentComponents = mapped;
        this.filteredElements = mapped;

        // Pre-select first item if available
        if (mapped.length > 0) {
          this.selectedNodes = [mapped[0]];
        } else {
          this.selectedNodes = [];
        }

        this.mapView?.renderComponents(mapped);
      },
      error: (err) => {
        this.isLoading = false;
        console.error('Failed to load substation components:', err);
        this.errorMessage = 'Failed to reach API at ' + this.networkService.getBaseUrl() + '. Please verify the backend server is running.';
      }
    });
  }

  toggleNodeSelection(item: any) {
    const idx = this.selectedNodes.findIndex(n => n.id === item.id);
    if (idx >= 0) {
      this.selectedNodes.splice(idx, 1);
    } else {
      this.selectedNodes.push(item);
    }
    this.mapView?.panToLastSelected(this.selectedNodes);
  }

  isSelected(id: string): boolean {
    return this.selectedNodes.some(n => n.id === id);
  }

  removeNode(id: string, event: Event) {
    event.stopPropagation();
    this.selectedNodes = this.selectedNodes.filter(n => n.id !== id);
    this.mapView?.panToLastSelected(this.selectedNodes);
  }

  clearSelection() {
    this.selectedNodes = [];
    this.mapView?.clearSelectionOverlays();
    this.lastTrace = null;
    this.mapView?.panToLastSelected(this.selectedNodes);
  }

  private mapDeviceToItem(d: Device): any {
    let voltage = d.nominal_voltage_kv || d.voltage_kv || d.hv_kv;
    if (!voltage && d.lv_v) {
      voltage = d.lv_v > 50 ? d.lv_v / 1000 : d.lv_v;
    }
    if (!voltage) {
      voltage = 11.0;
    }

    const coords = d.coordinates || (d.longitude && d.latitude ? [d.longitude, d.latitude] : null);

    return {
      id: d.asset_id || d.device_id,
      name: d.name || d.device_id,
      type: d.device_type || 'Device',
      voltage: voltage,
      status: d.status || 'IN SERVICE',
      rating_a: d.rating_a,
      rated_kva: d.rated_kva,
      table_name: d['table_name'],
      coordinates: coords,
      latitude: d.latitude || (coords ? coords[1] : undefined),
      longitude: d.longitude || (coords ? coords[0] : undefined),
      geojson: d['geojson'],
      raw: d
    };
  }

  private mapComponentItem(c: SubstationComponentItem): any {
    let voltage = c.voltage_kv || c.hv_kv;
    if (!voltage && c.lv_v) {
      voltage = c.lv_v > 50 ? c.lv_v / 1000 : c.lv_v;
    }
    if (!voltage) {
      voltage = 11.0;
    }

    return {
      id: c.asset_id,
      name: c.name || c.asset_id,
      type: c.component_type || 'Component',
      voltage: voltage,
      status: c.status || 'CLOSED',
      rating_a: c.rating_a,
      rated_kva: c.rated_kva,
      table_name: c.table_name,
      coordinates: c.coordinates,
      latitude: c.latitude,
      longitude: c.longitude,
      geojson: c.geojson
    };
  }

  getBadge(type: string): string {
    return getBadgeClass(type);
  }

  runAnalysis() {
    if (this.selectedNodes.length === 0) return;
    const seedAsset = this.selectedNodes[0].id;

    this.isAnalyzing = true;
    this.networkService.runTrace(seedAsset, 'downstream').subscribe({
      next: (res) => {
        this.isAnalyzing = false;
        this.lastTrace = res;

        // Highlight energized devices among current elements in dotted form
        const energizedSet = new Set(res.energized_devices || []);
        this.mapView?.showTrace(this.filteredElements.filter(item => energizedSet.has(item.id)));
      },
      error: (err) => {
        this.isAnalyzing = false;
        console.error('Trace error:', err);
      }
    });
  }
}
