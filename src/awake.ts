// Keeps the screen on while the battery test runs. Steam has no call for that, only its own
// timers in Settings: the screen going dark, and sleep, each with and without the charger. They become "never" and get their old values
// back. Those are kept in the backend first, so that a crash in between cannot lose them.
import { api, type Timers } from "./api";

const TIMERS: Record<string, number> = {
  system_idle_suspend_battery_sec: 24003, system_idle_suspend_ac_sec: 24004,
  system_idle_screensaver_battery_sec: 24008, system_idle_screensaver_ac_sec: 24009,
};

type Steam = {
  settingsStore?: { clientSettings?: Record<string, unknown> };
  SteamClient?: { Settings?: { SetSetting?: (message: string) => unknown } };
};
const steam = window as unknown as Steam;
const now = (name: string) => {
  const v = steam.settingsStore?.clientSettings?.[name];
  return typeof v === "number" ? v : null;
};

/** A number as Steam's messages hold it: seven bits at a time, the lowest first. */
function bytes(v: number): number[] {
  const out = [];
  for (; v > 127; v = Math.floor(v / 128)) out.push((v % 128) + 128);
  return [...out, v];
}

/** True once Steam itself shows the new value. */
async function put(name: string, seconds: number): Promise<boolean> {
  try {
    await steam.SteamClient?.Settings?.SetSetting?.(btoa(String.fromCharCode(...bytes(TIMERS[name] * 8), ...bytes(seconds))));
  } catch (e) {
    console.error("Steamy Power: a timer of Steam could not be set", name, e);
  }
  for (let i = 0; i < 10 && now(name) !== seconds; i++) await new Promise((r) => setTimeout(r, 200));
  return now(name) === seconds;
}

let held: Timers | null = null;      // what we switched off
let works: boolean | null = null;
/** Whether the screen will stay on. False: the owner has to do it. null: not known yet. */
export const staysOn = () => works;

async function sync() {
  const { awake, timers } = await api.batteryTestTimers(null, false);
  if (awake) {
    const names = Object.keys(TIMERS);
    if (names.some((name) => now(name) === null)) works = false;
    const on = names.filter((name) => (now(name) ?? 0) > 0);
    if (!on.length) {
      held ??= timers;
      works ??= true;
      return;
    }
    const before: Timers = { ...Object.fromEntries(on.map((name) => [name, now(name)!])), ...timers };
    if (!timers) await api.batteryTestTimers(before, true);
    held = before;
    let all = works ?? true;
    for (const name of on) all = (await put(name, 0)) && all;
    works = all;
    return;
  }
  works = null;
  if (timers) {
    let back = true;
    // Whoever has picked something else in the meantime keeps that.
    for (const [name, seconds] of Object.entries(timers)) {
      if (!(name in TIMERS)) continue;
      if (now(name) === null) back = false;      // Steam is still starting
      else if (now(name) === 0) back = (await put(name, seconds)) && back;
    }
    if (!back) throw new Error("not back yet");
    await api.batteryTestTimers(null, true);
    held = null;
  }
}

let last: Promise<void> = Promise.resolve();
let again: ReturnType<typeof setTimeout> | undefined;
/** One after the other: the end of a test must not overtake its start. */
export const syncAwake = () =>
  (last = last.then(sync).then(
    () => clearTimeout(again),
    (e) => {
      console.error("Steamy Power: the screen timers, trying again", e);
      clearTimeout(again);
      again = setTimeout(syncAwake, 15000);
    },
  ));

/** The app is going away, maybe for good: put them back without asking the backend. */
export function letGo() {
  clearTimeout(again);
  for (const [name, seconds] of Object.entries(held ?? {})) if (name in TIMERS) void put(name, seconds);
  held = null;
}
