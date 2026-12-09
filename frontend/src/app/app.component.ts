import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HeaderComponent } from './components/header.component';
import { SidebarComponent } from './components/sidebar.component';
import { NetworkAnalysisComponent } from './components/network-analysis.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule,
    HeaderComponent,
    SidebarComponent,
    NetworkAnalysisComponent
  ],
  template: `
    <div class="h-screen w-screen flex flex-col bg-[#1c1e21] overflow-hidden font-sans">
      <!-- Global Top Header -->
      <app-header></app-header>

      <!-- App Body Layout -->
      <div class="flex-1 flex overflow-hidden">
        <!-- Sidebar Navigation -->
        <app-sidebar (tabChange)="onTabChange($event)"></app-sidebar>

        <!-- Main Feature Content -->
        <main class="flex-1 flex overflow-hidden">
          <app-network-analysis *ngIf="activeTab === 'network-analysis'"></app-network-analysis>
          
          <div *ngIf="activeTab !== 'network-analysis'" class="flex-1 flex items-center justify-center text-gray-500 text-sm">
            Module <span class="text-sky-400 font-semibold mx-1">{{ activeTab }}</span> is under development. Switch to <span class="text-emerald-400 font-semibold ml-1 cursor-pointer" (click)="activeTab = 'network-analysis'">Network Analysis</span>.
          </div>
        </main>
      </div>
    </div>
  `
})
export class AppComponent {
  activeTab: string = 'network-analysis';

  onTabChange(tabId: string) {
    this.activeTab = tabId;
  }
}
