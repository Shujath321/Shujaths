import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HeaderComponent } from './components/header.component';
import { SidebarComponent } from './components/sidebar.component';
import { NetworkAnalysisComponent } from './components/network-analysis.component';
import { MultiCircuitViewComponent } from './components/multi-circuit-view.component';
import { PoleElevationRequest } from './models/electrical.model';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule,
    HeaderComponent,
    SidebarComponent,
    NetworkAnalysisComponent,
    MultiCircuitViewComponent
  ],
  template: `
    <div class="h-screen w-screen flex flex-col bg-[#1c1e21] overflow-hidden font-sans">
      <!-- Global Top Header -->
      <app-header></app-header>

      <!-- App Body Layout -->
      <div class="flex-1 flex overflow-hidden">
        <!-- Sidebar Navigation -->
        <app-sidebar [activeTab]="activeTab" (tabChange)="onTabChange($event)"></app-sidebar>

        <!-- Main Feature Content -->
        <main class="flex-1 flex overflow-hidden">
          <app-network-analysis *ngIf="activeTab === 'network-analysis'"></app-network-analysis>

          <app-multi-circuit-view
            *ngIf="activeTab === 'multi-circuit'"
            (openPoleElevation)="onOpenPoleElevation($event)"
          ></app-multi-circuit-view>

          <div *ngIf="activeTab !== 'network-analysis' && activeTab !== 'multi-circuit'" class="flex-1 flex items-center justify-center text-gray-500 text-sm">
            <span *ngIf="activeTab === 'pole-elevation' && poleElevationRequest; else genericModule">
              Pole Elevation View for
              <span class="text-sky-400 font-semibold mx-1">{{ poleElevationRequest.structureId }}</span>
              ({{ poleElevationRequest.circuitIds.length }} circuit(s)) is under development. Back to
              <span class="text-emerald-400 font-semibold ml-1 cursor-pointer" (click)="onTabChange('multi-circuit')">Multi-Circuit View</span>.
            </span>
            <ng-template #genericModule>
              Module <span class="text-sky-400 font-semibold mx-1">{{ activeTab }}</span> is under development. Switch to <span class="text-emerald-400 font-semibold ml-1 cursor-pointer" (click)="onTabChange('network-analysis')">Network Analysis</span>.
            </ng-template>
          </div>
        </main>
      </div>
    </div>
  `
})
export class AppComponent {
  activeTab: string = 'network-analysis';
  /** Pole / tower (and its circuits) the Pole Elevation View should open for. */
  poleElevationRequest: PoleElevationRequest | null = null;

  onTabChange(tabId: string) {
    this.activeTab = tabId;
  }

  onOpenPoleElevation(request: PoleElevationRequest) {
    this.poleElevationRequest = request;
    this.activeTab = 'pole-elevation';
  }
}
