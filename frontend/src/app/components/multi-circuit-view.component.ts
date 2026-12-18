import { AfterViewInit, Component, DestroyRef, ElementRef, EventEmitter, OnDestroy, Output, ViewChild, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import OlMap from 'ol/Map';
import View from 'ol/View';
import TileLayer from 'ol/layer/Tile';
import VectorLayer from 'ol/layer/Vector';
import XYZ from 'ol/source/XYZ';
import VectorSource from 'ol/source/Vector';
import Feature, { FeatureLike } from 'ol/Feature';
import Overlay from 'ol/Overlay';
import GeoJSON from 'ol/format/GeoJSON';
import Point from 'ol/geom/Point';
import { Geometry } from 'ol/geom';
import { createEmpty, extend, isEmpty } from 'ol/extent';
import { fromLonLat } from 'ol/proj';
import { Coordinate } from 'ol/coordinate';
import { APP_CONFIG } from '../utils/config';
import { NetworkService } from '../services/network.service';
import {
  CircuitDetail,
  CircuitListResponse,
  CircuitSegment,
  CircuitSummary,
  JumperConnection,
  PoleElevationRequest,
  StructureCircuitsResponse,
  StructureSummary
} from '../models/electrical.model';
import {
  Emphasis,
  circuitColor,
  connectivityBadgeClass,
  sectionStyles,
  structureStyles
} from '../utils/circuit.utils';

const DEFAULT_CENTER: [number, number] = [79.5315, 17.9855]; // NIT Warangal SS01 (lon, lat)
const DEFAULT_ZOOM = 17;

interface SpecEntry { label: string; value: string; }

/** A circuit that passes through a drawn line section, with the colour it is shown in. */
interface SectionCircuit { id: string; color: string; }

/** One row of the pole schematic: a jumper drawn between the incoming and outgoing section. */
interface SchematicRow {
  y: number;
  jumper: JumperConnection;
  color: string;
  stroke: string;
  dash: string;
  hasLeft: boolean;
  hasRight: boolean;
  leftLabel: string;
  rightLabel: string;
}

const SCHEMATIC_ROW_HEIGHT = 40;

/**
 * Multi-Circuit Visualization: shows every circuit on poles, towers and underground routes,
 * lets the user select a circuit for its specification and connectivity status, and shows the
 * jumper connections of a selected pole / tower with a hand-off to the Pole Elevation View.
 */
@Component({
  selector: 'app-multi-circuit-view',
  standalone: true,
  imports: [CommonModule, FormsModule],
  host: { class: 'flex-1 flex flex-col h-full overflow-hidden text-gray-200' },
  template: `
    <div class="flex-1 grid grid-cols-12 grid-rows-1 overflow-hidden bg-[#2a2d31]">

      <!-- LEFT: circuit list + details -->
      <div class="col-span-5 border-r border-[#383c42] bg-[#292c30] flex flex-col h-full min-h-0">

        <!-- Filters -->
        <div class="p-4 border-b border-[#363a40] bg-[#24272b] space-y-2">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold text-gray-100">Multi-Circuit Visualization</span>
            <span *ngIf="data" class="text-[10px] text-gray-400 font-mono">
              {{ data.total_circuits }} circuits · {{ data.total_segments }} sections · {{ data.total_structures }} structures
            </span>
          </div>
          <div class="flex items-center gap-2">
            <select
              [(ngModel)]="infrastructure"
              (change)="load()"
              class="flex-1 bg-[#1e2023] border border-[#444850] rounded px-2 py-1.5 text-xs text-white focus:border-sky-500 outline-none cursor-pointer"
            >
              <option value="all">All infrastructure</option>
              <option value="overhead">Overhead / pole lines</option>
              <option value="underground">Underground cables</option>
            </select>
            <button (click)="load()" class="px-3 py-1.5 bg-[#40444a] hover:bg-[#4d525a] text-gray-100 text-xs font-semibold rounded border border-[#525760]">
              Reload
            </button>
            <button (click)="clearSelection()" [disabled]="!hasSelection"
              class="px-3 py-1.5 bg-[#2e333b] hover:bg-[#3a4049] disabled:opacity-40 text-gray-200 text-xs rounded border border-[#444a54]">
              Clear
            </button>
          </div>
        </div>

        <!-- Circuit list -->
        <div class="flex-1 min-h-0 flex flex-col">
          <div class="px-4 py-2 bg-[#202225] border-b border-[#363a40] text-xs text-gray-300 font-semibold flex items-center justify-between">
            <span>Circuits ({{ data?.circuits?.length ?? 0 }})</span>
            <span class="text-[11px] text-gray-400 font-normal">Click to inspect · tick to show / hide</span>
          </div>

          <div class="flex-1 overflow-y-auto divide-y divide-[#32363c]">
            <div *ngIf="loading" class="p-6 text-center text-xs text-sky-400 animate-pulse">Loading circuits…</div>

            <div *ngIf="!loading && error" class="m-3 p-3 bg-rose-950/40 border border-rose-800/60 rounded text-xs text-rose-300">
              ⚠️ {{ error }}
              <button (click)="load()" class="ml-2 underline">Retry</button>
            </div>

            <div *ngIf="!loading && !error && data && data.circuits.length === 0" class="p-6 text-center text-xs text-gray-400">
              No circuits found for this filter.
            </div>

            <div
              *ngFor="let c of data?.circuits; trackBy: trackCircuit"
              (click)="selectCircuit(c.circuit_id, true)"
              [class]="selectedCircuitId === c.circuit_id
                ? 'p-3 bg-[#333a44] border-l-4 border-sky-400 cursor-pointer'
                : 'p-3 hover:bg-[#2c3035] cursor-pointer border-l-4 border-transparent'"
            >
              <div class="flex items-start gap-2.5">
                <input type="checkbox" class="mt-0.5 cursor-pointer"
                  [checked]="!hidden.has(c.circuit_id)"
                  (click)="$event.stopPropagation()"
                  (change)="toggleVisible(c.circuit_id)" />
                <div class="flex-1 min-w-0">
                  <div class="flex items-center justify-between gap-2">
                    <span class="flex items-center gap-2 min-w-0">
                      <span class="inline-block w-7 shrink-0" [style.border-top]="swatch(c)"></span>
                      <span class="text-xs font-bold text-gray-100 truncate" [title]="c.circuit_id">{{ c.name }}</span>
                    </span>
                    <span class="text-[10px] px-1.5 py-0.5 rounded uppercase font-mono font-semibold shrink-0"
                      [ngClass]="badge(c.connectivity_status)">{{ c.connectivity_status }}</span>
                  </div>
                  <div class="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[10px] text-gray-400 mt-1">
                    <span *ngIf="c.voltage_levels_kv.length">{{ c.voltage_levels_kv.join(' / ') }} kV</span>
                    <span>{{ c.segment_count }} section{{ c.segment_count === 1 ? '' : 's' }}</span>
                    <span>{{ c.total_length_m | number:'1.0-0' }} m</span>
                    <span>{{ c.infrastructure_types.join(' + ') | lowercase }}</span>
                    <span *ngIf="c.member_assets.length" class="text-sky-300">{{ c.member_assets.length }} outgoing feeders</span>
                    <span *ngIf="c.max_parallel_circuits > 1" class="text-amber-300 font-mono">parallel run {{ c.circuit_run }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Details: selected circuit / structure -->
        <div class="border-t border-[#363a40] bg-[#1e2023] max-h-[52%] overflow-y-auto">

          <!-- Data quality notes -->
          <details *ngIf="data && data.warnings.length" class="px-4 py-2 border-b border-[#2c3035] text-[11px] text-amber-300/90">
            <summary class="cursor-pointer">{{ data.warnings.length }} data note(s)</summary>
            <ul class="mt-1 space-y-1 text-gray-400 list-disc pl-4">
              <li *ngFor="let w of data.warnings">{{ w }}</li>
            </ul>
          </details>

          <div *ngIf="detailLoading" class="p-4 text-xs text-sky-400 animate-pulse">Loading…</div>
          <div *ngIf="detailError" class="p-4 text-xs text-rose-300">⚠️ {{ detailError }}</div>

          <!-- Circuit -->
          <div *ngIf="selectedCircuit && !detailLoading" class="p-4 space-y-3">
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-bold text-gray-100 truncate" [title]="selectedCircuit.circuit_id">{{ selectedCircuit.name }}</span>
              <span class="text-[10px] px-1.5 py-0.5 rounded uppercase font-mono font-semibold"
                [ngClass]="badge(selectedCircuit.connectivity_status)">{{ selectedCircuit.connectivity_status }}</span>
            </div>
            <div class="text-[11px] text-gray-400">{{ selectedCircuit.connectivity_reason }}</div>
            <div *ngIf="selectedCircuit.stopped_at_open_switches.length" class="text-[11px] text-amber-300">
              Stopped at open switch: <span class="font-mono">{{ selectedCircuit.stopped_at_open_switches.join(', ') }}</span>
            </div>

            <div class="grid grid-cols-2 gap-x-4 gap-y-1 text-[11px]">
              <ng-container *ngFor="let e of specEntries">
                <span class="text-gray-400">{{ e.label }}</span>
                <span class="text-gray-100 break-words">{{ e.value }}</span>
              </ng-container>
              <span class="text-gray-400">Status</span>
              <span class="text-gray-100">{{ selectedCircuit.status }}</span>
              <span class="text-gray-400">From</span>
              <span class="text-gray-100 font-mono">{{ selectedCircuit.source_asset || 'Not available' }}</span>
              <span class="text-gray-400">To</span>
              <span class="text-gray-100 font-mono">{{ selectedCircuit.end_asset || 'Not available' }}</span>
            </div>

            <div *ngIf="selectedCircuit.supporting_structures.length">
              <div class="text-[11px] text-gray-400 mb-1">Supporting structures (click to inspect jumpers)</div>
              <div class="flex flex-wrap gap-1.5">
                <button *ngFor="let s of selectedCircuit.supporting_structures"
                  (click)="selectStructure(s, true)"
                  class="px-2 py-0.5 rounded bg-[#2e333b] hover:bg-[#3a4049] border border-[#444a54] text-[11px] text-sky-200 font-mono">
                  {{ s }}
                </button>
              </div>
            </div>
          </div>

          <!-- Structure -->
          <div *ngIf="selectedStructure && !detailLoading" class="p-4 space-y-3">
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-bold text-gray-100">
                {{ selectedStructure.structure.structure_type }} {{ selectedStructure.structure.structure_id }}
              </span>
              <span class="text-[10px] text-gray-400 font-mono">
                {{ selectedStructure.structure.circuit_count }} circuit(s)
              </span>
            </div>
            <div class="text-[11px] text-gray-400">{{ selectedStructure.structure.name || 'Not available' }}</div>
            <div *ngFor="let w of selectedStructure.warnings" class="text-[11px] text-amber-300">⚠ {{ w }}</div>

            <!-- Jumper schematic -->
            <svg *ngIf="schematic.length" [attr.viewBox]="'0 0 320 ' + schematicHeight" class="w-full bg-[#171a1d] rounded border border-[#2c3035]">
              <rect x="156" y="6" width="8" [attr.height]="schematicHeight - 12" rx="2" fill="#6366f1" opacity="0.85" />
              <line x1="140" x2="180" y1="12" y2="12" stroke="#6366f1" stroke-width="3" />
              <ng-container *ngFor="let r of schematic">
                <line *ngIf="r.hasLeft" x1="14" x2="150" [attr.y1]="r.y" [attr.y2]="r.y" [attr.stroke]="r.color" stroke-width="3" />
                <line *ngIf="r.hasRight" x1="170" x2="306" [attr.y1]="r.y" [attr.y2]="r.y" [attr.stroke]="r.color" stroke-width="3" />
                <path *ngIf="r.jumper.kind === 'THROUGH'"
                  [attr.d]="'M150 ' + r.y + ' Q160 ' + (r.y - 18) + ' 170 ' + r.y"
                  fill="none" [attr.stroke]="r.stroke" stroke-width="3" [attr.stroke-dasharray]="r.dash" />
                <circle *ngIf="r.jumper.kind === 'TERMINATION' && r.hasLeft" cx="150" [attr.cy]="r.y" r="3.5" [attr.fill]="r.stroke" />
                <circle *ngIf="r.jumper.kind === 'TERMINATION' && r.hasRight" cx="170" [attr.cy]="r.y" r="3.5" [attr.fill]="r.stroke" />
                <text *ngIf="r.hasLeft" x="14" [attr.y]="r.y - 7" fill="#9ca3af" font-size="8" font-family="monospace">{{ r.leftLabel }}</text>
                <text *ngIf="r.hasRight" x="306" [attr.y]="r.y - 7" fill="#9ca3af" font-size="8" font-family="monospace" text-anchor="end">{{ r.rightLabel }}</text>
              </ng-container>
            </svg>

            <div class="space-y-1">
              <div *ngFor="let j of selectedStructure.jumpers" class="flex items-center justify-between gap-2 text-[11px]">
                <span class="min-w-0 truncate">
                  <span class="font-mono text-gray-300">{{ j.jumper_id }}</span>
                  <span class="text-gray-500"> · {{ j.kind | lowercase }}</span>
                  <span class="text-gray-500" [title]="j.circuit_id"> · {{ circuitName(j.circuit_id) }}</span>
                </span>
                <span class="text-[10px] px-1.5 py-0.5 rounded uppercase font-mono shrink-0" [ngClass]="badge(j.status)">{{ j.status }}</span>
              </div>
              <div *ngIf="!selectedStructure.jumpers.length" class="text-[11px] text-gray-400">No circuits are attached to this structure.</div>
            </div>
            <div class="text-[10px] text-gray-500">Jumpers are derived from line topology (no jumper table exists yet).</div>

            <button (click)="requestElevation()"
              class="px-4 py-1.5 bg-gradient-to-r from-sky-600 to-cyan-600 hover:from-sky-500 hover:to-cyan-500 text-white text-xs font-semibold rounded border border-sky-400 shadow">
              Open Pole Elevation View
            </button>
          </div>

          <div *ngIf="!selectedCircuit && !selectedStructure && !detailLoading && !detailError" class="p-4 text-[11px] text-gray-400">
            Select a circuit line or a pole on the map (or in the list) to see its specification, connectivity and jumpers.
          </div>
        </div>
      </div>

      <!-- RIGHT: map -->
      <div class="col-span-7 bg-[#23262a] flex flex-col h-full relative">
        <div class="px-4 py-2.5 bg-[#1f2124] border-b border-[#363a40] flex items-center justify-between z-10">
          <span class="text-xs font-bold text-gray-200">Circuit overlay</span>
          <button (click)="fitAll()" class="text-[11px] text-sky-400 hover:text-sky-300 underline">Fit to network</button>
        </div>

        <div class="flex-1 relative overflow-hidden">
          <div #mapContainer class="w-full h-full bg-[#272b30]"></div>

          <!-- Legend -->
          <div class="absolute bottom-3 left-3 z-10 bg-[#1b1d20]/90 border border-[#363a40] rounded p-2.5 text-[10px] text-gray-300 space-y-1">
            <div class="flex items-center gap-2"><span class="inline-block w-8 border-t-[3px] border-sky-400"></span>Overhead / pole line</div>
            <div class="flex items-center gap-2"><span class="inline-block w-8 border-t-[3px] border-dashed border-sky-400"></span>Underground cable</div>
            <div class="flex items-center gap-2"><span class="inline-block w-8 border-t-[3px] border-dotted border-sky-400"></span>Unspecified</div>
            <div class="flex items-center gap-2"><span class="inline-block w-8 border-t-[3px] border-dashed border-rose-500"></span>Out of service</div>
            <div class="flex items-center gap-2"><span class="inline-block w-8 border-t-[3px] border-sky-400 opacity-50"></span>De-energized</div>
            <div class="flex items-center gap-2"><span class="inline-block w-3 h-3 rounded-full bg-indigo-500 border border-white"></span>Pole / tower, 1 circuit</div>
            <div class="flex items-center gap-2"><span class="inline-block w-3 h-3 rounded-full bg-amber-500 border border-white"></span>Pole / tower, 2+ circuits</div>
            <div class="text-gray-500">Colour stripes on one line = circuits that share that section.</div>
          </div>

          <!-- Hover tooltip -->
          <div #tipEl class="pointer-events-none z-20">
            <div *ngIf="tip" class="bg-[#111315]/95 border border-[#3e4248] rounded px-2 py-1 text-[10px] text-gray-100 shadow-lg whitespace-nowrap">
              <div class="font-bold">{{ tip.title }}</div>
              <div *ngFor="let l of tip.lines" class="text-gray-300">{{ l }}</div>
            </div>
          </div>

          <!-- Click popup -->
          <div #popupEl class="ol-popup-card" [class.hidden]="!popupSegment">
            <button (click)="closePopup()" class="absolute top-1 right-2 text-gray-400 hover:text-gray-700 font-bold text-xs">&times;</button>
            <div *ngIf="popupSegment" style="font-size: 11px; color: #334155; line-height: 1.5; min-width: 210px;">
              <div style="font-size: 13px; font-weight: 700; color: #0f172a;">{{ popupSegment.line_id }}</div>
              <div style="color: #475569; margin-bottom: 4px;">{{ popupSegment.name || 'Not available' }}</div>
              <div *ngIf="popupCircuitIds.length === 1"><b>Circuit:</b> {{ circuitName(popupCircuitIds[0]) }}</div>
              <div *ngIf="popupCircuitIds.length > 1" style="margin: 2px 0 4px;">
                <b>{{ popupCircuitIds.length }} circuits share this section.</b> Click one to inspect:
                <div *ngFor="let cid of popupCircuitIds" style="margin-top: 2px;">
                  <button (click)="pickCircuit(cid)"
                    [style.font-weight]="cid === selectedCircuitId ? '700' : '400'"
                    style="text-align: left; color: #0369a1; text-decoration: underline; cursor: pointer;">{{ circuitName(cid) }}</button>
                </div>
              </div>
              <div><b>Voltage:</b> {{ popupSegment.voltage_kv !== null && popupSegment.voltage_kv !== undefined ? popupSegment.voltage_kv + ' kV' : 'Not available' }}</div>
              <div><b>Phase:</b> {{ popupSegment.phase || 'Not available' }}</div>
              <div><b>Construction:</b> {{ popupSegment.construction_type || 'Not available' }}</div>
              <div><b>Conductor:</b> {{ popupSegment.conductor || 'Not available' }}</div>
              <div><b>Parallel cables:</b> {{ popupSegment.circuit_count }}</div>
              <div><b>Length:</b> {{ popupSegment.length_m !== null && popupSegment.length_m !== undefined ? (popupSegment.length_m | number:'1.0-1') + ' m' : 'Not available' }}</div>
              <div><b>Status:</b> {{ popupSegment.status || 'Not available' }} · <b>{{ popupSegment.connectivity_status }}</b></div>
              <div *ngIf="popupSegment.supporting_structures.length"><b>Structures:</b> {{ popupSegment.supporting_structures.join(', ') }}</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  `
})
export class MultiCircuitViewComponent implements AfterViewInit, OnDestroy {
  /** Fired when the user asks for the Pole Elevation View of the selected pole / tower. */
  @Output() openPoleElevation = new EventEmitter<PoleElevationRequest>();

  @ViewChild('mapContainer') mapContainer!: ElementRef<HTMLElement>;
  @ViewChild('popupEl') popupEl!: ElementRef<HTMLElement>;
  @ViewChild('tipEl') tipEl!: ElementRef<HTMLElement>;

  private readonly service = inject(NetworkService);
  private readonly destroyRef = inject(DestroyRef);

  // data / filters
  infrastructure = 'all';
  loading = true;
  error: string | null = null;
  data: CircuitListResponse | null = null;
  hidden = new Set<string>();

  // selection
  selectedCircuitId: string | null = null;
  selectedCircuit: CircuitDetail | null = null;
  specEntries: SpecEntry[] = [];
  selectedStructure: StructureCircuitsResponse | null = null;
  schematic: SchematicRow[] = [];
  schematicHeight = 60;
  detailLoading = false;
  detailError: string | null = null;
  popupSegment: CircuitSegment | null = null;
  popupCircuitIds: string[] = [];
  private popupCoordinate: Coordinate | null = null;
  tip: { title: string; lines: string[] } | null = null;

  // map
  private map?: OlMap;
  private popupOverlay!: Overlay;
  private tipOverlay!: Overlay;
  private readonly circuitSource = new VectorSource();
  private readonly structureSource = new VectorSource();
  private readonly circuitLayer = new VectorLayer({ source: this.circuitSource });
  private readonly structureLayer = new VectorLayer({ source: this.structureSource });
  private emphasisIds = new Set<string>();
  private selectedStructureId: string | null = null;
  private token = 0; // drops out-of-order responses when the user clicks quickly
  private hoverKey = '';

  get hasSelection(): boolean {
    return !!(this.selectedCircuit || this.selectedStructure || this.selectedCircuitId);
  }

  ngAfterViewInit() {
    this.initMap();
    this.load();
  }

  ngOnDestroy() {
    this.map?.setTarget(undefined);
  }

  // ---------------------------------------------------------------- data loading

  load() {
    this.loading = true;
    this.error = null;
    this.service.getCircuits('all', this.infrastructure)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (res) => {
          this.data = res;
          this.loading = false;
          this.clearSelection(false);
          this.renderMap();
          this.fitAll();
        },
        error: () => {
          this.loading = false;
          this.error = 'Failed to reach API at ' + this.service.getBaseUrl() + '. Please verify the backend is running.';
        }
      });
  }

  // ---------------------------------------------------------------- map setup

  private initMap() {
    this.popupOverlay = new Overlay({
      element: this.popupEl.nativeElement,
      autoPan: { animation: { duration: 250 } },
    });
    this.tipOverlay = new Overlay({
      element: this.tipEl.nativeElement,
      offset: [14, 14],
      positioning: 'top-left',
      stopEvent: false,
    });

    this.map = new OlMap({
      target: this.mapContainer.nativeElement,
      layers: [
        new TileLayer({
          source: new XYZ({
            url: APP_CONFIG.mapTilesUrl,
            attributions: '© OpenStreetMap contributors © Geoapify',
            maxZoom: 19,
          }),
        }),
        this.circuitLayer,
        this.structureLayer,
      ],
      overlays: [this.popupOverlay, this.tipOverlay],
      view: new View({ center: fromLonLat(DEFAULT_CENTER), zoom: DEFAULT_ZOOM, maxZoom: 21 }),
    });

    this.map.on('click', (evt) => {
      const f = this.hit(evt.pixel);
      if (!f) {
        this.closePopup();
        return;
      }
      if (f.get('kind') === 'structure') {
        this.selectStructure(f.get('structureId') as string, false);
      } else {
        this.onSectionClick(f.get('segment') as CircuitSegment, f.get('circuits') as SectionCircuit[], evt.coordinate);
      }
    });

    this.map.on('pointermove', (evt) => {
      if (evt.dragging) return;
      const f = this.hit(evt.pixel);
      const target = this.map!.getTargetElement();
      if (target) target.style.cursor = f ? 'pointer' : '';
      if (!f) {
        if (this.hoverKey) {
          this.hoverKey = '';
          this.tip = null;
          this.tipOverlay.setPosition(undefined);
        }
        return;
      }
      const key = f.get('kind') === 'structure'
        ? 's:' + f.get('structureId')
        : 'l:' + (f.get('segment') as CircuitSegment).line_id;
      if (key !== this.hoverKey) {
        this.hoverKey = key;
        this.tip = this.buildTip(f);
      }
      this.tipOverlay.setPosition(evt.coordinate);
    });
  }

  private hit(pixel: number[]): FeatureLike | undefined {
    const map = this.map!;
    const structure = map.forEachFeatureAtPixel(pixel, f => f, {
      layerFilter: l => l === this.structureLayer,
      hitTolerance: 4,
    });
    return structure ?? map.forEachFeatureAtPixel(pixel, f => f, {
      layerFilter: l => l === this.circuitLayer,
      hitTolerance: 6,
    });
  }

  private buildTip(f: FeatureLike): { title: string; lines: string[] } {
    if (f.get('kind') === 'structure') {
      const s = f.get('structure') as StructureSummary;
      return {
        title: `${s.structure_type} ${s.structure_id}`,
        lines: [`${s.circuit_count} circuit(s)`, ...(s.status ? [`Status: ${s.status}`] : [])],
      };
    }
    const seg = f.get('segment') as CircuitSegment;
    const circuits = f.get('circuits') as SectionCircuit[];
    return {
      title: circuits.length === 1 ? this.circuitName(circuits[0].id) : `${circuits.length} circuits share this section`,
      lines: [
        `${seg.line_id}${seg.voltage_kv != null ? ' · ' + seg.voltage_kv + ' kV' : ''}`,
        `${seg.infrastructure_type.toLowerCase()} · ${seg.connectivity_status}`,
      ],
    };
  }

  // ---------------------------------------------------------------- map rendering

  private renderMap() {
    this.circuitSource.clear();
    this.structureSource.clear();
    this.closePopup();
    if (!this.data) return;

    // One feature per physical section, drawn once on its real geometry. Circuits that carry the
    // section are recorded on the feature and shown as colour stripes along that same line.
    const sections = new Map<string, { seg: CircuitSegment; circuits: SectionCircuit[] }>();
    for (const circuit of this.data.circuits) {
      if (this.hidden.has(circuit.circuit_id)) continue;
      const color = circuitColor(circuit.display_order);
      for (const seg of circuit.segments) {
        if (!seg.geometry) continue;
        const entry = sections.get(seg.line_id) ?? { seg, circuits: [] };
        entry.circuits.push({ id: circuit.circuit_id, color });
        sections.set(seg.line_id, entry);
      }
    }

    const geojson = new GeoJSON();
    sections.forEach(({ seg, circuits }) => {
      let geom: Geometry | null;
      try {
        geom = geojson.readGeometry(seg.geometry, {
          dataProjection: 'EPSG:4326',
          featureProjection: 'EPSG:3857',
        });
      } catch {
        return;
      }
      if (!geom) return;
      const feature = new Feature(geom);
      feature.setProperties({ kind: 'segment', segment: seg, circuits });
      this.circuitSource.addFeature(feature);
    });

    for (const s of this.data.structures) {
      if (!s.coordinates || s.coordinates.length !== 2) continue;
      const feature = new Feature(new Point(fromLonLat([s.coordinates[0], s.coordinates[1]])));
      feature.setProperties({ kind: 'structure', structureId: s.structure_id, structure: s });
      this.structureSource.addFeature(feature);
    }
    this.applyEmphasis();
  }

  /** Restyle everything: selected circuits stay bold, the rest fade while something is selected. */
  private applyEmphasis() {
    const active = this.emphasisIds.size > 0;
    for (const f of this.circuitSource.getFeatures()) {
      const circuits = f.get('circuits') as SectionCircuit[];
      let colors = circuits.map(c => c.color);
      let emphasis: Emphasis = 'normal';
      if (active) {
        const picked = circuits.filter(c => this.emphasisIds.has(c.id));
        if (picked.length) {
          colors = picked.map(c => c.color);
          emphasis = 'selected';
        } else {
          emphasis = 'dimmed';
        }
      }
      f.setStyle(sectionStyles(f.get('segment') as CircuitSegment, colors, emphasis));
    }
    for (const f of this.structureSource.getFeatures()) {
      f.setStyle(structureStyles(f.get('structure') as StructureSummary, f.get('structureId') === this.selectedStructureId));
    }
  }

  fitAll() {
    if (!this.map) return;
    const extent = this.circuitSource.getExtent();
    if (extent && !this.circuitSource.isEmpty() && !isEmpty(extent)) {
      this.map.getView().fit(extent, { padding: [60, 60, 60, 60], maxZoom: 19, duration: 400 });
    } else {
      this.map.getView().animate({ center: fromLonLat(DEFAULT_CENTER), zoom: DEFAULT_ZOOM, duration: 400 });
    }
  }

  private fitCircuit(circuitId: string) {
    if (!this.map) return;
    const extent = createEmpty();
    for (const f of this.circuitSource.getFeatures()) {
      if ((f.get('circuits') as SectionCircuit[]).some(c => c.id === circuitId)) {
        const g = f.getGeometry();
        if (g) extend(extent, g.getExtent());
      }
    }
    if (!isEmpty(extent)) {
      this.map.getView().fit(extent, { padding: [80, 80, 80, 80], maxZoom: 19, duration: 400 });
    }
  }

  // ---------------------------------------------------------------- selection

  selectCircuit(circuitId: string, fromList: boolean, seg?: CircuitSegment, coordinate?: Coordinate) {
    const token = ++this.token;
    this.selectedCircuitId = circuitId;
    this.selectedStructure = null;
    this.selectedStructureId = null;
    this.schematic = [];
    this.emphasisIds = new Set([circuitId]);
    this.applyEmphasis();
    this.detailError = null;
    this.detailLoading = true;

    if (fromList) {
      this.closePopup();
      this.fitCircuit(circuitId);
    } else if (seg && coordinate) {
      this.popupSegment = seg;
      this.popupOverlay.setPosition(coordinate);
    }

    this.service.getCircuit(circuitId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (detail) => {
          if (token !== this.token) return;
          this.detailLoading = false;
          this.selectedCircuit = detail;
          this.specEntries = this.toSpecEntries(detail.specifications);
        },
        error: () => {
          if (token !== this.token) return;
          this.detailLoading = false;
          this.selectedCircuit = null;
          this.detailError = `Could not load circuit ${circuitId}.`;
        }
      });
  }

  selectStructure(structureId: string, fromPanel: boolean) {
    const token = ++this.token;
    this.selectedCircuit = null;
    this.specEntries = [];
    this.selectedStructure = null;
    this.selectedStructureId = structureId;
    this.closePopup();
    this.detailError = null;
    this.detailLoading = true;

    this.service.getStructureCircuits(structureId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (res) => {
          if (token !== this.token) return;
          this.detailLoading = false;
          this.selectedStructure = res;
          this.selectedStructureId = res.structure.structure_id;
          this.selectedCircuitId = null;
          this.emphasisIds = new Set(res.circuits.map(c => c.circuit_id));
          this.buildSchematic(res);
          this.applyEmphasis();
          this.panToStructure(res.structure, fromPanel);
        },
        error: () => {
          if (token !== this.token) return;
          this.detailLoading = false;
          this.selectedStructureId = null;
          this.detailError = `Could not load structure ${structureId}.`;
        }
      });
  }

  clearSelection(rerender = true) {
    this.token++;
    this.selectedCircuitId = null;
    this.selectedCircuit = null;
    this.specEntries = [];
    this.selectedStructure = null;
    this.selectedStructureId = null;
    this.schematic = [];
    this.emphasisIds = new Set();
    this.detailError = null;
    this.detailLoading = false;
    this.closePopup();
    if (rerender) this.applyEmphasis();
  }

  /** A section is one line that may carry several circuits: pick directly, or ask which one. */
  private onSectionClick(seg: CircuitSegment, circuits: SectionCircuit[], coordinate: Coordinate) {
    const ids = circuits.map(c => c.id);
    this.popupCircuitIds = ids;
    this.popupCoordinate = coordinate;
    if (ids.length === 1) {
      this.selectCircuit(ids[0], false, seg, coordinate);
    } else {
      this.popupSegment = seg;
      this.popupOverlay.setPosition(coordinate);
    }
  }

  pickCircuit(circuitId: string) {
    if (this.popupSegment && this.popupCoordinate) {
      this.selectCircuit(circuitId, false, this.popupSegment, this.popupCoordinate);
    }
  }

  closePopup() {
    this.popupCircuitIds = [];
    this.popupSegment = null;
    this.popupOverlay?.setPosition(undefined);
  }

  toggleVisible(circuitId: string) {
    if (this.hidden.has(circuitId)) this.hidden.delete(circuitId);
    else this.hidden.add(circuitId);
    this.renderMap();
  }

  requestElevation() {
    if (!this.selectedStructure) return;
    this.openPoleElevation.emit({
      structureId: this.selectedStructure.structure.structure_id,
      circuitIds: this.selectedStructure.circuits.map(c => c.circuit_id),
    });
  }

  private panToStructure(s: StructureSummary, zoomIn: boolean) {
    if (!this.map || !s.coordinates || s.coordinates.length !== 2) return;
    const center = fromLonLat([s.coordinates[0], s.coordinates[1]]);
    const view = this.map.getView();
    view.animate({ center, zoom: zoomIn ? Math.max(view.getZoom() ?? 0, 19) : view.getZoom(), duration: 350 });
  }

  // ---------------------------------------------------------------- pole schematic

  private buildSchematic(res: StructureCircuitsResponse) {
    const order = new globalThis.Map<string, number>(res.circuits.map(c => [c.circuit_id, c.display_order]));
    this.schematic = res.jumpers.map((j, i) => {
      const color = circuitColor(order.get(j.circuit_id) ?? 0);
      const stroke = j.status === 'DISCONNECTED' ? '#ef4444' : j.status === 'UNVERIFIED' ? '#9ca3af' : color;
      const dash = j.status === 'DISCONNECTED' ? '4 3' : j.status === 'UNVERIFIED' ? '2 3' : '';
      const hasLeft = j.kind === 'THROUGH' || j.termination_side === 'INCOMING';
      const hasRight = j.kind === 'THROUGH' || j.termination_side === 'OUTGOING';
      return {
        y: 34 + i * SCHEMATIC_ROW_HEIGHT,
        jumper: j,
        color,
        stroke,
        dash,
        hasLeft,
        hasRight,
        leftLabel: j.from_line_id ?? '',
        rightLabel: (j.kind === 'THROUGH' ? j.to_line_id : j.from_line_id) ?? '',
      };
    });
    this.schematicHeight = 34 + Math.max(res.jumpers.length, 1) * SCHEMATIC_ROW_HEIGHT - 10;
  }

  // ---------------------------------------------------------------- template helpers

  trackCircuit = (_: number, c: CircuitSummary) => c.circuit_id;

  /** Readable circuit name ("SS01-OHL → SS01-LV01A via ..."); the id is only used for lookups. */
  circuitName(circuitId: string): string {
    return this.data?.circuits.find(c => c.circuit_id === circuitId)?.name ?? circuitId;
  }

  badge(status: string | undefined): string {
    return connectivityBadgeClass(status);
  }

  /** Small line sample next to each circuit: colour = circuit, dash = infrastructure. */
  swatch(c: CircuitSummary): string {
    const types = c.infrastructure_types;
    const style = types.length === 1 && types[0] === 'OVERHEAD' ? 'solid'
      : types.length === 1 && types[0] === 'UNDERGROUND' ? 'dashed'
      : types.length === 1 ? 'dotted' : 'double';
    return `${style === 'double' ? 5 : 3}px ${style} ${circuitColor(c.display_order)}`;
  }

  private toSpecEntries(spec: Record<string, any>): SpecEntry[] {
    const pretty = (k: string) => {
      const s = k.replace(/_/g, ' ');
      return s.charAt(0).toUpperCase() + s.slice(1);
    };
    const fmt = (v: any): string => {
      if (Array.isArray(v)) return v.length ? v.join(', ') : 'Not available';
      if (v === null || v === undefined || v === '') return 'Not available';
      return typeof v === 'number' ? String(Math.round(v * 1000) / 1000) : String(v); // keeps 0.433 kV intact
    };
    return Object.entries(spec).map(([k, v]) => ({ label: pretty(k), value: fmt(v) }));
  }
}
