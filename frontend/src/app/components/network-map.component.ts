import { AfterViewInit, Component, ElementRef, EventEmitter, Input, Output, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import Map from 'ol/Map';
import View from 'ol/View';
import TileLayer from 'ol/layer/Tile';
import VectorLayer from 'ol/layer/Vector';
import XYZ from 'ol/source/XYZ';
import VectorSource from 'ol/source/Vector';
import Feature from 'ol/Feature';
import Overlay from 'ol/Overlay';
import GeoJSON from 'ol/format/GeoJSON';
import Point from 'ol/geom/Point';
import { fromLonLat } from 'ol/proj';
import { Coordinate } from 'ol/coordinate';
import { APP_CONFIG } from '../utils/config';
import { TraceResponse } from '../models/electrical.model';
import {
  getNodeColor,
  createPopupHtml,
  getDottedLineStyle,
  DOTTED_BOUNDARY_STYLE,
  getPointDotStyle,
  getSearchDottedRingStyle,
  getEnergizedRingStyle
} from '../utils/map.utils';
import { MapToolbarComponent } from './map-toolbar.component';

// NIT Warangal Substation 01 Coordinates: [79.5315, 17.9855] (Lon, Lat)
const DEFAULT_CENTER: [number, number] = [79.5315, 17.9855];
const DEFAULT_ZOOM = 16;

/** OpenLayers map of substation components: rendering, popup, highlights, trace rings and centering. */
@Component({
  selector: 'app-network-map',
  standalone: true,
  imports: [CommonModule, MapToolbarComponent],
  host: { class: 'col-span-7 bg-[#23262a] flex flex-col h-full relative' },
  template: `
    <!-- Map Header -->
    <div class="px-4 py-2.5 bg-[#1f2124] border-b border-[#363a40] flex items-center justify-between z-10">
      <div class="flex items-center gap-2">
        <span class="text-xs font-bold text-gray-200">Simulator source</span>
        <span class="text-[10px] bg-emerald-950 text-emerald-400 px-2 py-0.5 rounded border border-emerald-800">
          PostGIS Connected (OpenLayers)
        </span>
      </div>

      <!-- Trace stats badge if trace was run -->
      <div *ngIf="lastTrace" class="text-xs flex items-center gap-2">
        <span class="text-emerald-400 font-medium">⚡ {{ lastTrace.total_lines_traced }} Lines Traced</span>
        <span class="text-sky-400 font-medium">● {{ lastTrace.total_devices_energized }} Assets</span>
      </div>
    </div>

    <!-- OpenLayers Map Container -->
    <div class="flex-1 w-full h-full relative overflow-hidden">
      <div #mapContainer class="w-full h-full bg-[#272b30]"></div>

      <!-- Map Toolbar (below the zoom buttons) -->
      <app-map-toolbar (centerMap)="centerMap()"></app-map-toolbar>

      <!-- OpenLayers Popup Overlay -->
      <div #popupContainer class="ol-popup-card hidden">
        <button (click)="closePopup()" class="absolute top-1 right-2 text-gray-400 hover:text-gray-700 font-bold text-xs">&times;</button>
        <div #popupContent></div>
      </div>
    </div>

    <!-- Map Status Footer Caption -->
    <div class="px-4 py-2 bg-[#1b1d20] border-t border-[#31353a] text-[11px] text-gray-400 flex flex-col gap-0.5 z-10">
      <div class="flex items-center justify-between">
        <span class="font-medium text-gray-300">VM2 simulator coordinates · Substation Components Layer</span>
        <span class="text-sky-400 font-mono">{{ selectedArea }}</span>
      </div>
      <div class="text-[10px] text-gray-400">
        Components rendered in dotted form via OpenLayers. Click any node to inspect attributes.
      </div>
    </div>
  `
})
export class NetworkMapComponent implements AfterViewInit {
  @Input() selectedArea: string = '';
  @Input() lastTrace: TraceResponse | null = null;
  /** Emitted when the user clicks a component on the map. */
  @Output() itemClick = new EventEmitter<any>();

  @ViewChild('mapContainer') mapContainer!: ElementRef;
  @ViewChild('popupContainer') popupContainer!: ElementRef;
  @ViewChild('popupContent') popupContent!: ElementRef;

  private map?: Map;
  private overlay!: Overlay;
  private pendingComponents: any[] = [];
  private markersSource = new VectorSource();
  private traceSource = new VectorSource();
  private searchHighlightSource = new VectorSource();
  private markersLayer = new VectorLayer({ source: this.markersSource });
  private traceLayer = new VectorLayer({ source: this.traceSource });
  private searchHighlightLayer = new VectorLayer({ source: this.searchHighlightSource });

  ngAfterViewInit() {
    this.initMap();
  }

  private initMap() {
    // Popup Overlay
    this.overlay = new Overlay({
      element: this.popupContainer.nativeElement,
      autoPan: {
        animation: {
          duration: 250,
        },
      },
    });

    this.map = new Map({
      target: this.mapContainer.nativeElement,
      layers: [
        // Dark styled basemap
        new TileLayer({
          source: new XYZ({
            url: APP_CONFIG.mapTilesUrl,
            attributions: '© OpenStreetMap contributors © Geoapify',
            maxZoom: 19,
          }),
        }),
        this.markersLayer,
        this.traceLayer,
        this.searchHighlightLayer,
      ],
      overlays: [this.overlay],
      view: new View({
        center: fromLonLat(DEFAULT_CENTER),
        zoom: DEFAULT_ZOOM,
        maxZoom: 21,
      }),
    });

    // Click listener for features
    this.map.on('click', (evt) => {
      const feature = this.map!.forEachFeatureAtPixel(evt.pixel, (f) => f);
      if (feature) {
        const item = feature.get('item');
        if (item) {
          this.showPopup(item, evt.coordinate);
          this.itemClick.emit(item);
        }
      } else {
        this.closePopup();
      }
    });

    // Pointer hover cursor
    this.map.on('pointermove', (evt) => {
      const hit = this.map!.hasFeatureAtPixel(evt.pixel);
      const target = this.map!.getTargetElement();
      if (target) {
        target.style.cursor = hit ? 'pointer' : '';
      }
    });

    // If components already loaded, render them in dotted form
    if (this.pendingComponents.length > 0) {
      this.renderComponents(this.pendingComponents);
    }
  }

  closePopup() {
    if (this.overlay) {
      this.overlay.setPosition(undefined);
    }
    if (this.popupContainer) {
      this.popupContainer.nativeElement.classList.add('hidden');
    }
  }

  private showPopup(item: any, coordinate: Coordinate) {
    if (!this.popupContainer || !this.popupContent || !this.overlay) return;
    this.popupContent.nativeElement.innerHTML = createPopupHtml(item);
    this.popupContainer.nativeElement.classList.remove('hidden');
    this.overlay.setPosition(coordinate);
  }

  /** Fit the map to every loaded component, or return to the default view when nothing is loaded. */
  centerMap() {
    if (!this.map) return;
    const view = this.map.getView();
    const extent = this.markersSource.getExtent();
    if (!this.markersSource.isEmpty() && extent && isFinite(extent[0])) {
      view.fit(extent, {
        padding: [50, 50, 50, 50],
        maxZoom: 18,
        duration: 500,
      });
    } else {
      view.animate({ center: fromLonLat(DEFAULT_CENTER), zoom: DEFAULT_ZOOM, duration: 500 });
    }
  }

  clearSearchHighlight() {
    this.searchHighlightSource.clear();
  }

  clearMarkers() {
    this.markersSource.clear();
    this.searchHighlightSource.clear();
  }

  clearSelectionOverlays() {
    this.traceSource.clear();
    this.searchHighlightSource.clear();
    this.closePopup();
  }

  renderComponents(components: any[]) {
    this.pendingComponents = components;
    if (!this.map) return;
    this.markersSource.clear();
    this.searchHighlightSource.clear();
    this.closePopup();

    const geojsonFormat = new GeoJSON();

    components.forEach(item => {
      const color = getNodeColor(item.type);

      // 1. Polygon / MultiPolygon (e.g. Structure boundary)
      if (item.geojson && (item.geojson.type === 'Polygon' || item.geojson.type === 'MultiPolygon')) {
        try {
          const features = geojsonFormat.readFeatures(item.geojson, {
            featureProjection: 'EPSG:3857',
            dataProjection: 'EPSG:4326',
          });
          features.forEach(f => {
            f.setStyle(DOTTED_BOUNDARY_STYLE);
            f.set('item', item);
            this.markersSource.addFeature(f);

            // Centroid dot marker so boundary appears in dotted form
            const extent = f.getGeometry()?.getExtent();
            if (extent) {
              const center = [(extent[0] + extent[2]) / 2, (extent[1] + extent[3]) / 2];
              const centerFeature = new Feature(new Point(center));
              centerFeature.setStyle(getPointDotStyle(color, 8));
              centerFeature.set('item', item);
              this.markersSource.addFeature(centerFeature);
            }
          });
        } catch (e) {
          console.warn('Error parsing polygon GeoJSON:', e);
        }
      }
      // 2. LineString / MultiLineString (e.g. Distribution Line)
      else if (item.geojson && (item.geojson.type === 'LineString' || item.geojson.type === 'MultiLineString')) {
        try {
          const features = geojsonFormat.readFeatures(item.geojson, {
            featureProjection: 'EPSG:3857',
            dataProjection: 'EPSG:4326',
          });
          features.forEach(f => {
            f.setStyle(getDottedLineStyle(color));
            f.set('item', item);
            this.markersSource.addFeature(f);

            // Midpoint dot marker so line is visible as a dot in graph
            const extent = f.getGeometry()?.getExtent();
            if (extent) {
              const center = [(extent[0] + extent[2]) / 2, (extent[1] + extent[3]) / 2];
              const centerFeature = new Feature(new Point(center));
              centerFeature.setStyle(getPointDotStyle(color, 6));
              centerFeature.set('item', item);
              this.markersSource.addFeature(centerFeature);
            }
          });
        } catch (e) {
          console.warn('Error parsing line GeoJSON:', e);
        }
      }
      // 3. Point equipment (Fuse, Transformer, Breaker, Switch, Busbar, Pole, etc.)
      else if (item.coordinates && item.coordinates.length === 2) {
        const coord = fromLonLat([item.coordinates[0], item.coordinates[1]]);
        const pointFeature = new Feature(new Point(coord));

        // Circular dot marker with crisp white border and high contrast
        const isFuseOrKey = (item.type || '').toLowerCase().includes('fuse') ||
                            (item.type || '').toLowerCase().includes('transformer');
        const radius = isFuseOrKey ? 8 : (item.type === 'Substation' ? 10 : 6.5);

        pointFeature.setStyle(getPointDotStyle(color, radius));
        pointFeature.set('item', item);
        this.markersSource.addFeature(pointFeature);
      }
    });

    // Auto zoom and fit bounds so selected components are centered
    if (!this.markersSource.isEmpty()) {
      this.centerMap();
    }
  }

  highlightAsset(item: any) {
    this.searchHighlightSource.clear();

    let lon: number | null = null;
    let lat: number | null = null;
    if (item.coordinates && item.coordinates.length === 2) {
      lon = item.coordinates[0];
      lat = item.coordinates[1];
    } else if (item.longitude && item.latitude) {
      lon = item.longitude;
      lat = item.latitude;
    }

    if (lon !== null && lat !== null && this.map) {
      const coord = fromLonLat([lon, lat]);

      // 1. Outer pulsing dotted target ring
      const ringFeature = new Feature(new Point(coord));
      ringFeature.setStyle(getSearchDottedRingStyle());
      this.searchHighlightSource.addFeature(ringFeature);

      // 2. Inner highlighted dot marker
      const centerFeature = new Feature(new Point(coord));
      centerFeature.setStyle(getPointDotStyle(getNodeColor(item.type), 8));
      centerFeature.set('item', item);
      this.searchHighlightSource.addFeature(centerFeature);

      // Pan & zoom smoothly directly to that asset dot
      this.map.getView().animate({ center: coord, zoom: 18, duration: 500 });
      this.showPopup(item, coord);
    }
  }

  /** Pan to the most recently selected node. */
  panToLastSelected(selectedNodes: any[]) {
    if (selectedNodes.length > 0) {
      const last = selectedNodes[selectedNodes.length - 1];
      if (last.coordinates && this.map && last.coordinates.length === 2) {
        const coord = fromLonLat([last.coordinates[0], last.coordinates[1]]);
        this.map.getView().animate({ center: coord, duration: 300 });
      }
    }
  }

  /** Draw energized rings for the given items. */
  showTrace(energizedItems: any[]) {
    this.traceSource.clear();
    energizedItems.forEach(item => {
      if (item.coordinates && item.coordinates.length === 2 && this.map) {
        const coord = fromLonLat([item.coordinates[0], item.coordinates[1]]);
        const traceFeature = new Feature(new Point(coord));
        traceFeature.setStyle(getEnergizedRingStyle());
        traceFeature.set('item', item);
        this.traceSource.addFeature(traceFeature);
      }
    });
  }
}
