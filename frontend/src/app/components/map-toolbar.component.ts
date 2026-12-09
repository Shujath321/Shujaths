import { Component, EventEmitter, Output } from '@angular/core';

/** Map buttons shown under OpenLayers' zoom control. */
@Component({
  selector: 'app-map-toolbar',
  standalone: true,
  template: `
    <div class="absolute top-20 left-3 z-10 p-0.5 rounded-md border border-[#363a40] bg-[#1f2124]/85">
      <button
        type="button"
        (click)="centerMap.emit()"
        title="Center map on substation"
        aria-label="Center map on substation"
        class="block m-px w-[26px] h-[26px] rounded bg-[#25282c] text-[#e2e8f0] text-base font-semibold leading-none
               hover:bg-blue-500 hover:text-white focus-visible:bg-blue-500 focus-visible:text-white focus-visible:outline-none"
      >
        ⌖
      </button>
    </div>
  `
})
export class MapToolbarComponent {
  @Output() centerMap = new EventEmitter<void>();
}
