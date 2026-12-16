import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { NavItem } from '../models/electrical.model';
import { NetworkService } from '../services/network.service';

@Component({
  selector: 'app-sidebar',
  standalone: true,
  imports: [CommonModule],
  template: `
    <aside class="w-[220px] bg-[#222528] border-r border-[#31353a] flex flex-col h-[calc(100vh-52px)] select-none text-xs text-gray-300">
      
      <!-- Primary Navigation -->
      <nav class="flex-1 py-2 overflow-y-auto">
        <ul class="space-y-0.5">
          <li *ngFor="let item of navItems">
            <button
              (click)="selectTab(item.id)"
              [class]="activeTab === item.id 
                ? 'w-full flex items-center px-4 py-2.5 bg-[#33373d] text-white font-semibold border-l-4 border-sky-400 text-left transition-colors' 
                : 'w-full flex items-center px-4 py-2.5 text-gray-300 hover:bg-[#2c2f34] hover:text-white border-l-4 border-transparent text-left transition-colors'"
            >
              <span class="mr-2.5 text-gray-400 text-[11px] font-mono">›</span>
              <span class="truncate">{{ item.label }}</span>
            </button>
          </li>
        </ul>

        <!-- My Applications Group (From Screenshot) -->
        <div class="mt-6 pt-4 border-t border-[#31353a]">
          <div class="px-4 pb-2 text-[11px] font-bold tracking-wider text-gray-400 uppercase">
            My Applications
          </div>
          <ul class="space-y-0.5">
            <li *ngFor="let app of myApps">
              <button
                (click)="openApp(app.id)"
                class="w-full flex items-center px-4 py-2 text-gray-400 hover:bg-[#2a2d32] hover:text-gray-200 text-left transition-colors text-xs"
              >
                <span class="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-3"></span>
                <span class="truncate">{{ app.label }}</span>
              </button>
            </li>
          </ul>
          <div *ngIf="appMessage" class="px-4 pt-2 text-[10px] leading-snug"
               [class.text-emerald-400]="!appMessageIsError" [class.text-amber-400]="appMessageIsError">
            {{ appMessage }}
          </div>
        </div>
      </nav>

      <!-- Sidebar Footer -->
      <div class="p-3 border-t border-[#31353a] bg-[#1d2023] flex items-center justify-between text-[11px] text-gray-400">
        <span>DUET Platform</span>
        <span class="font-mono text-emerald-400 text-[10px]">v1.1 MVP</span>
      </div>
    </aside>
  `
})
export class SidebarComponent {
  @Output() tabChange = new EventEmitter<string>();
  @Input() activeTab: string = 'network-analysis';

  navItems: NavItem[] = [
    { id: 'data-explorer', label: 'Data Explorer' },
    { id: 'agents', label: 'Agents' },
    { id: 'grid-operations', label: 'Grid Operations' },
    { id: 'network-analysis', label: 'Network Analysis' },
    { id: 'multi-circuit', label: 'Multi-Circuit View' },
    { id: 'outages', label: 'Outages' },
    { id: 'anomalies', label: 'Energy and Service point Anomalies' },
    { id: 'bookmarks', label: 'Bookmarks' },
    { id: 'preferences', label: 'Preferences' },
  ];

  myApps = [
    { id: 'n8n', label: 'n8n Client' },
    { id: 'qgis', label: 'QGIS Client' },
    { id: 'neplan', label: 'NEPLAN Client' }
  ];

  appMessage = '';
  appMessageIsError = false;

  constructor(private network: NetworkService) {}

  openApp(id: string) {
    if (id !== 'qgis') { return; }
    this.appMessageIsError = false;
    this.appMessage = 'Opening QGIS…';
    this.network.openInQgis('auto').subscribe({
      next: (res) => {
        const gs = res.sources?.geoserver ?? 0;
        const pg = res.sources?.postgres ?? 0;
        const from = [gs ? `${gs} from GeoServer` : '', pg ? `${pg} from PostGIS` : ''].filter(Boolean).join(', ');
        this.appMessage = `QGIS opened with ${res.layers} layers (${from}).` + (res.note ? ` ${res.note}` : '');
      },
      error: (err) => {
        // Could not launch QGIS from the backend: fall back to downloading the project file.
        this.appMessageIsError = true;
        this.appMessage = (err?.error?.detail || 'Could not start QGIS.') + ' Downloading the project file instead.';
        window.open(this.network.getQgisProjectUrl('auto'), '_blank');
      }
    });
  }

  selectTab(id: string) {
    this.activeTab = id;
    this.tabChange.emit(id);
  }
}
