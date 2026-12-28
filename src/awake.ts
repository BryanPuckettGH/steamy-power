// Keeps the screen on while a test runs. Steam has no call for that, only its own timers: the
// screen saver, sleep, and the screen going dim, each with and without the charger. They become
// "never" and get their old values back. Those are kept in the backend first, so that a crash in
// between cannot lose them.
import { api, type Timers } from "./api";

const TIMERS: Record<string, number> = {
  system_idle_suspend_battery_sec: 24003, system_idle_suspend_ac_sec: 24004,
  system_idle_screensaver_battery_sec: 24008, system_idle_screensaver_ac_sec: 24009,
};

// These belong to the system and not to Steam's client: another call, and seconds with a fraction.
// Numbers from Valve's CMsgSystemManagerSettings.
const DIMS: Record<string, number> = { idle_backlight_dim_battery_seconds: 1, idle_backlight_dim_ac_seconds: 2 };
const NAMES = [...Object.keys(TIMERS), ...Object.keys(DIMS)];

type Steam = {
  settingsStore?: { clientSettings?: Record<string, unknown> };
  SteamClient?: {
    Settings?: { SetSetting?: (message: string) => unknown };
    System?: { UpdateSettings?: (message: string) => unknown; RegisterForSettingsChanges?: (tell: (data: ArrayBuffer) => void) => { unregister?: () => void } | undefined };
  };
};
const steam = window as unknown as Steam;

const dims: Record<string, number> = {};
let watch: { unregister?: () => void } | null = null;

/** The numbers with a fraction in one of Steam's messages. Everything else in it is passed over. */
export function fractions(data: ArrayBuffer): Map<number, number> {
  const view = new DataView(data);
  const found = new Map<number, number>();
  let at = 0;
  const number = () => {
    let v = 0;
    for (let up = 1; ; up *= 128) {
      const b = view.getUint8(at++);
      v += (b & 127) * up;
      if (b < 128) return v;
    }
  };
  while (at < view.byteLength) {
    const key = number();
    const kind = key % 8;
    if (kind === 0) number();
    else if (kind === 1) at += 8;
    else if (kind === 2) at += number();
    else if (kind === 5) {
      found.set((key - kind) / 8, view.getFloat32(at, true));
      at += 4;
    } else break;
  }
  return found;
}

/** Steam tells the values right after one asks to hear of changes, and each time only some of them. */
async function hearDims() {
  if (watch) return;
  try {
    watch = steam.SteamClient?.System?.RegisterForSettingsChanges?.((data) => {
      try {
        const found = fractions(data);
        for (const [name, id] of Object.entries(DIMS)) if (found.has(id)) dims[name] = Math.round(found.get(id)!);
      } catch (e) {
        console.error("Steamy Power: Steam's screen timers could not be read", e);
      }
    }) ?? null;
  } catch (e) {
    console.error("Steamy Power: Steam does not tell its screen timers", e);
  }
  for (let i = 0; i < 10 && Object.keys(DIMS).some((name) => !(name in dims)); i++) await new Promise((r) => setTimeout(r, 200));
}

const now = (name: string) => {
  const v = name in DIMS ? dims[name] : steam.settingsStore?.clientSettings?.[name];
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
    if (name in DIMS) {
      const value = new Uint8Array(4);
      new DataView(value.buffer).setFloat32(0, seconds, true);
      await steam.SteamClient?.System?.UpdateSettings?.(btoa(String.fromCharCode(DIMS[name] * 8 + 5, ...value)));
    } else await steam.SteamClient?.Settings?.SetSetting?.(btoa(String.fromCharCode(...bytes(TIMERS[name] * 8), ...bytes(seconds))));
  } catch (e) {
    console.error("Steamy Power: a timer of Steam could not be set", name, e);
  }
  for (let i = 0; i < 10 && now(name) !== seconds; i++) await new Promise((r) => setTimeout(r, 200));
  const said = now(name) === seconds;
  // Without an answer it may still have worked. Then it has to be put back later all the same.
  if (name in DIMS) dims[name] = seconds;
  return said;
}

let held: Timers | null = null;      // what we switched off
let works: boolean | null = null;
/** Whether the screen will stay on. False: the owner has to do it. null: not known yet. */
export const staysOn = () => works;

async function sync() {
  const { awake, timers } = await api.batteryTestTimers(null, false);
  if (awake || timers) await hearDims();
  if (awake) {
    const names = NAMES;
    if (names.some((name) => now(name) === null)) works = false;
    const on = names.filter((name) => (now(name) ?? 0) > 0);
    if (!on.length) {
      held ??= timers;
      works ??= true;
      return;
    }
    const before: Timers = { ...Object.fromEntries(on.map((name) => [name, now(name)!])), ...timers };
    if (!timers || on.some((name) => !(name in timers))) await api.batteryTestTimers(before, true);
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
      if (!NAMES.includes(name)) continue;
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
  for (const [name, seconds] of Object.entries(held ?? {})) if (NAMES.includes(name)) void put(name, seconds);
  held = null;
  watch?.unregister?.();
  watch = null;
}
