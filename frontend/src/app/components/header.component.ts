import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-header',
  standalone: true,
  imports: [CommonModule],
  template: `
    <header class="h-[52px] bg-[#1c1e21] border-b border-[#33373c] text-white flex items-center justify-between px-4 z-30 select-none">
      <!-- Left Branding -->
      <div class="flex items-center gap-4">
        <button class="text-gray-300 hover:text-white text-lg p-1 transition-colors">
          <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16"></path>
          </svg>
        </button>

        <div class="flex items-center gap-3">
          <!-- DUET LOGO -->
          <span class="text-xl font-bold tracking-[0.25em] text-gray-100 font-sans">duet</span>
          
          <div class="h-5 w-[1px] bg-gray-600"></div>

          <!-- HITACHI BRANDING -->
          <div class="flex flex-col">
            <span class="text-sm font-extrabold tracking-wider leading-none text-white">HITACHI</span>
            <span class="text-[8px] text-gray-400 tracking-tight leading-none mt-0.5">Inspire the Next</span>
          </div>
        </div>
      </div>

      <!-- Right User Controls -->
      <div class="flex items-center gap-4 text-xs">
        <div class="flex items-center gap-2 bg-[#282b2f] hover:bg-[#32363b] px-3 py-1.5 rounded border border-[#3e4247] transition-colors cursor-pointer">
          <div class="w-5 h-5 rounded-full bg-sky-600 flex items-center justify-center text-white font-semibold text-[10px]">
            DU
          </div>
          <span class="text-gray-200 font-medium">duet user</span>
        </div>

        <button class="bg-[#2c3035] hover:bg-[#383d43] text-gray-300 hover:text-white px-3 py-1.5 rounded border border-[#3e4247] transition-colors text-xs font-medium">
          Sign out
        </button>
      </div>
    </header>
  `
})
export class HeaderComponent {}
