// The clock of the particle animation: how much path every particle has
// covered since the animation started. The viewport advances `clock` on
// every rendered frame; components that display the time read the store,
// which follows a few times a second.
import { create } from "zustand";

export const clock = { path_m: 0 };

export const useParticleClock = create<{ path_m: number }>()(() => ({ path_m: 0 }));

export function publishClock(): void {
  if (useParticleClock.getState().path_m !== clock.path_m) useParticleClock.setState({ path_m: clock.path_m });
}
