// What the panel says about the state of the handheld, and when. The words themselves
// are in strings/, one file per language.
import type { Diagnosis, Num, Other, Preset, Source, State, StreamOffer } from "./api";
import { T } from "./strings";

export type Verdict = { tone: "good" | "wait" | "bad" | "idle"; text: string; detail?: string };
type Named = Record<string, [name: string, about: string]>;

export const num = (v: Num | undefined) => (v == null ? "?" : v.toLocaleString(T.locale));
/** Watts as they were measured, with one digit after the point. */
export const exactly = (v: number) => `${v.toLocaleString(T.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}\u00a0W`;

/** What the texts call this handheld. */
export const me = (s: State) => (s.handheld.name == null ? T.thisOne : T.called(s.handheld.name));
/** Its name on its own, not in a sentence. */
export const called = (s: State) => s.handheld.name;
/** The watts of a choice, or "" where only the maker knows them. */
const watts = (s: State, id: Preset) => {
  const w = s.watts[id];
  return w == null ? "" : s.can.exact ? `${w}\u00a0W` : T.roughly(`${w}\u00a0W`);
};
const zh = T.locale.startsWith("zh");
export const list = (...parts: string[]) => parts.filter(Boolean).join(zh ? "，" : ", ");
/** Whole sentences, one after the other. */
const all = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(zh ? "" : " ");
export const pair = (what: string, value: string | number) => what + (zh ? "：" : T.locale.startsWith("fr") ? "\u00a0: " : ": ") + value;

export const fanMissing = (s: State) => (s.old_bios ? T.fanMissing.oldBios : s.handheld.family === "legion" ? T.fanMissing.chip : T.fanMissing.driver);

export const conflict = (name: string, what: string) => T.conflict(name, T.controls[what] ?? what);

export function newHere(s: State): string {
  const N = T.newcomer;
  const { by_hand, id } = s.handheld;
  if (by_hand) return all(N.picked(me(s)), id === "go1" && N.noChip, N.pickedOff);
  return all(N.first(me(s)), s.control === "off" ? N.firstOff : N.firstOn);
}

export const noPower = (s: State): Verdict =>
  s.can.power_missing
    ? { tone: "idle", text: T.noPower.system(me(s)), detail: T.noPower.systemWhy }
    : { tone: "idle", text: T.noPower.model(me(s)), detail: T.noPower.modelWhy };

/** What the two sets of choices are called depends on what switches between them. */
export function sourceName({ source, settings }: State, id: Source): string {
  const [S, low] = [T.source, id === "battery"];
  if (source.by === "level") return (low ? S.below : S.above)(settings.switch_level);
  return low ? S.battery : S.charger;
}

export function sourceAbout({ source, settings }: State): string {
  const [P, low] = [T.source.pick, source.shown === "battery"];
  if (source.by === "level") return (low ? P.below : P.above)(settings.switch_level);
  return low ? P.battery : P.charger;
}

export const levelNote = (now: Num) => all(T.switching.level, now != null && T.switching.levelNow(now));

export const saveHelp = (s: State) => T.switching.saveHelp(watts(s, "indie"), s.can.fan === "chip");

export type Control = "together" | "separate" | "off";
/** Where the fan is not ours, "together" and "separately" would promise too much. */
export function controls(s: State): [id: Control, name: string, about: string][] {
  const { can } = s;
  const C = T.control;
  if (!can.power) return [["separate", C.yourself, C.yourFan], ["off", C.off, C.offFan(me(s))]];
  if (!can.fan) return [["together", C.byGame, C.togetherPower], ["separate", C.yourself, C.yourPower], ["off", C.off, C.offPower]];
  return [
    ["together", C.together, can.fan === "chip" ? C.togetherChip : C.togetherFan],
    ["separate", C.separately, C.yourBoth],
    ["off", C.off, C.offBoth(me(s))],
  ];
}

const DOTS: [Preset, string][] = [["indie", "#4c8dff"], ["middle", "#ffffff"], ["aaa", "#ff4d4d"], ["full", "#b06cff"]];
export function gameModes(s: State): [id: Preset, color: string, about: string][] {
  const about = s.can.fan === "chip" ? T.modes.withFan : T.modes.without;
  const tuned = s.can.fan === "chip" && s.settings.tuned_on && s.fan_tune?.result;      // one fan for every choice
  return DOTS.filter(([id]) => id !== "full" || s.can.full).map(([id, color]) => [id, color, list(tuned ? T.fanTune.fan : about[id][0], watts(s, id), about[id][1])]);
}

/** What is in use for a while instead of somebody's own choice, and why. */
export const easedSays = (name: Preset, why: State["eased_for"]) =>
  why === "stream"
    ? { text: T.stream.eased(T.modes.names[name]), detail: T.stream.easedWhy }
    : { text: T.battery.eased(T.modes.names[name]), detail: T.battery.easedWhy };

export const streamSwitch = ({ name, watts: w }: StreamOffer) =>
  w == null ? T.stream.switchTo(T.modes.names[name]) : T.battery.ease(T.modes.names[name], `${w}\u00a0W`);

/** A fan that the handheld steers itself is quietest when it is left alone. */
export function fans(s: State): Named {
  const { names: N, about: A } = T.fan;
  const device = A.device(me(s), s.handheld.maker);
  const custom: [string, string] = [N.custom, A.custom];
  const tuned: Named = s.fan_tune?.result ? { tuned: [T.fanTune.name, T.fanTune.about] } : {};
  return s.can.fan === "curve"
    ? { device: [N.device, all(device, A.quietest)], balanced: [N.cooler, A.cooler], loud: [N.coolest, A.coolest], custom }
    : { ...tuned, quiet: [N.quiet, A.quiet], balanced: [N.balanced, A.balanced], loud: [N.loud, A.loud], custom, device: [N.device, device] };
}

export const curveGuard = (t: number, s: State) => (s.fan.never_slower ? T.curve.guardNever(s.handheld.maker) : s.fan.least_hot ? T.curve.guardLeast(t, s.fan.least_hot) : T.curve.guard(t));

export function powers(s: State): Named {
  const { names: N, about: A } = T.power;
  const light = (id: string) => s.can.lights && T.power.lights[id];
  const { short } = s.can;
  const peak = s.power.full.ppt_pl3_fppt;
  const out: Named = {};
  for (const id of ["indie", "middle", "aaa"] as const) out[id] = [list(N[id], watts(s, id)), all(A[id], light(id))];
  if (s.can.full) out.full = [list(N.full, watts(s, "full")), all(peak != null && A.fullBurst(peak), A.full, light("full"))];
  if (s.can.own) {
    const burst = short != null && short > s.power.profile.tdp && A.ownBurst(short);
    out.own = [N.own, all(A.own, burst, light("own"), s.handheld.id === "gos" && A.ownLouder)];
  }
  out.steamos = [N.steamos, A.steamos];
  return out;
}

export const railNames = (s: State, files: string[]) =>
  (s.can.asked_only ? T.power.askedFor : T.power.inUse)(files.map((f) => T.power.rails[f]).join(" / "));

export const heatCapHelp = (s: State) =>
  all(s.can.modes && (s.can.full ? T.advanced.heatCapFull : T.advanced.heatCapOwn), T.advanced.heatCapHelp(s.settings.heat_cap_minutes, s.can.heat_floor));

export const batteryFlow = ({ battery_w: w, battery_status: status, ac_online: plugged }: State["sensors"]) => {
  const B = T.battery;
  if (!w) return (w == null && B.status[status ?? ""]) || B.idle;
  return w > 0 ? B.charging(exactly(w)) : (plugged ? B.losing : B.using)(exactly(-w));
};

const whole = (w: number) => `${w.toLocaleString(T.locale, { maximumFractionDigits: 1 })}\u00a0W`;

/** What the charger promised, or that there is none. */
export function chargerSays({ plugged, deal }: State["charging"]): string {
  const B = T.battery;
  if (!plugged && !deal) return B.noCharger;
  if (deal?.watts) return B.offers(whole(deal.watts));
  return deal?.kind === "usb" ? B.plainUsb : B.noWatts;
}

const CHARGE_TONES: Record<string, Verdict["tone"]> = { charges: "good", rests: "idle", measuring: "idle", even: "wait", slow: "wait", sinks: "wait" };

export function chargeVerdict({ why, deal, needs, watts: flow }: State["charging"]): Verdict | null {
  const B = T.battery;
  if (!why) return null;
  const offered = whole(deal?.watts ?? 0);
  const [text, detail] = why === "small" ? B.tooSmall(offered, whole(needs)) : why === "enough" ? B.bigEnough(offered) : why === "slow" ? B.tooSlow(exactly(flow ?? 0)) : B.why[why];
  return { tone: CHARGE_TONES[why] ?? "bad", text, detail };
}

/** Next to the choices: the reason where one is known, else only that it goes down. */
export function weakCharger({ charging }: State): string {
  const v = ["basic", "small", "enough"].includes(charging.why ?? "") && chargeVerdict(charging);
  return v ? all(v.text + (zh ? "。" : "."), v.detail) : T.battery.weak;
}

export function timeLeft(minutes: Num): string {
  const B = T.battery;
  if (minutes == null) return B.measuring;
  if (minutes < 10) return B.under(B.minutes(10));
  const m = minutes < 60 ? Math.round(minutes / 5) * 5 : Math.round(minutes / 10) * 10;
  const [hours, rest] = [Math.floor(m / 60), m % 60];
  return T.roughly([hours && B.hours(hours), rest && B.minutes(rest)].filter(Boolean).join(" "));
}

export const helpHint = (s: State) => (s.can.fan === "chip" ? T.help.hintFan : s.handheld.tested ? undefined : T.help.hintReport);

export function biosNote(s: State) {
  if (s.handheld.id !== "go1") return null;
  const has = !!s.info.bios?.startsWith("N3CN42WW");
  return { warn: has, text: has ? T.help.biosHave : T.help.biosWarn };
}

export const progress = (stage: string | null, done: number) => T.help.progress(done, T.help.stages[stage ?? ""] ?? T.help.stages.start);

export const modeName = (m: string | null | undefined) => T.help.modes[m ?? "unknown"] ?? m ?? "";

const LIGHTS = { "low-power": "#4c8dff", balanced: "#ffffff", performance: "#ff4d4d", custom: "#b06cff" };
export const powerLights = () => (Object.keys(LIGHTS) as (keyof typeof LIGHTS)[]).map((m) => [LIGHTS[m], T.help.lights[m]]);

export const modeNow = ({ mode: m, can }: State) => (m ? ((can.lights && T.help.modeLights[m]) || modeName(m)) : "–");

export function modeChanged({ was, by_plugin, ago }: NonNullable<State["mode_change"]>): string {
  const H = T.help;
  const when = ago < 90 ? H.seconds(ago) : ago < 5400 ? H.minutes(Math.round(ago / 60)) : H.hours(Math.round(ago / 3600));
  return (by_plugin ? H.changedByUs : H.changedByOther)(modeName(was), when);
}

export const recorded = ({ loud, quiet }: State["chip_states"]) => (loud ? (quiet ? T.help.recordedBoth : T.help.recordedLoud) : null);

export function aboutDevice(s: State): string {
  const { id, by_hand, tested } = s.handheld;
  if (id == null) return T.about.unknown;
  if (by_hand) return T.about.picked(me(s));
  return tested ? me(s) : T.about.untested(me(s));
}

export function aboutPoints(s: State): [string, string][] {
  const A = T.about;
  const chip = s.can.fan === "chip";
  return [A.trust, [A.right, chip ? A.rightAll : A.rightPower], [A.matters, chip ? A.mattersFan : A.mattersHot]];
}

/** Where things are, for the first time somebody opens the app. */
export function tour(s: State): [part: "control" | "battery" | "help" | "advanced", title: string, text: string][] {
  const W = T.tour;
  const [, name, about] = controls(s)[0];
  const rest: ReturnType<typeof tour> = [
    ["battery", T.battery.title, W.battery],
    ["help", T.help.title, W.help],
    ["advanced", T.advanced.title, W.advanced],
  ];
  return s.can.power || s.can.fan ? [["control", T.control.title, all(W.begin(name), about)], ...rest] : rest;
}

/** What another app of ours can do on this handheld. */
export const otherDoes = (s: State, which: Other) =>
  which === "glowy" && !["legion", "ally", "claw"].includes(s.handheld.family ?? "") ? T.others.whatDark : T.others.what[which];

/** The message for a fan that stands still. */
export const stoppedToast = (t: number | null, why?: string) => (why === "broken" || t == null ? T.toast.broken : T.toast.stopped(Math.round(t)));

/** A fan that stands still although it should not, and what has helped other owners. */
export function stoppedVerdict(s: State): Verdict {
  const S = T.stopped;
  if (s.fan_stopped === "broken") return { tone: "bad", text: S.broken, detail: S.brokenHelp(me(s)) };
  return { tone: "bad", text: S.hot(Math.round(s.sensors.control_temp ?? 0)), detail: s.can.fan_program ? S.hotRestart(me(s)) : S.hotHelp };
}

/** Slow ever since it slept, whatever is picked, and what has helped other owners. */
export const slowVerdict = (cure: string, name: string = T.thisOne): Verdict => ({
  tone: "wait",
  text: T.slow.title,
  detail: cure === "plug" ? T.slow.plug : T.slow.nap(name),
});

/** Why the power is not what was picked, and what helps. */
export function powerProblem(s: State): Verdict | null {
  const { can, power, source, settings } = s;
  const P = T.problem;
  const wait = (text: string, detail: string): Verdict => ({ tone: "wait", text, detail });
  if (!can.power || !source.live || settings.power_owner !== "app") return null;
  switch (power.ready ? power.status : "failed") {
    case "ok":
      return s.limit_ignored ? wait(P.ignored(me(s)), P.ignoredHelp) : null;
    case "low_battery":
      return wait(P.low(s.handheld.maker), P.lowHelp);
    case "yielded":
      return wait(P.yielded, P.yieldedHelp);
    case "contested":
      return wait(P.contested, P.contestedHelp);
    default:
      return wait(P.failed, can.asked_only || s.limit == null ? P.failedHelp : P.failedLimit);
  }
}

/** Whether the sentence at the top is about the fan. Then a problem with the power needs its own place. */
export const fanOnTop = (s: State) => s.can.fan === "chip" || s.fan.status !== "off";

/** The one sentence at the top. Where the maker's fan stays in charge, it is about the
 * power. Green only when the measured watts agree, which they can only do in a game. */
export function headline(s: State): Verdict {
  const { can, power, source, settings } = s;
  const S = T.top;
  if (fanOnTop(s)) return fanVerdict(s);
  if (!can.power) return { tone: "idle", text: S.ownFan(me(s)) };
  if (!source.live || settings.power_owner !== "app") return { tone: "idle", text: S.ownBoth(me(s)) };
  const problem = powerProblem(s);
  if (problem) return problem;
  const id = s.game_mode ?? "middle";
  const now = s.sensors.apu_w;
  const proven = s.limit != null && now != null && now > s.limit * 0.6 && now <= s.limit * 1.25 + 2;
  const name = s.control === "together" ? T.modes.names[id] : T.power.names[id as Preset];
  return {
    tone: proven ? "good" : "idle",
    text: id === "own" ? S.setOwn(`${power.profile.tdp}\u00a0W`) : S.set(list(name, watts(s, id as Preset))),
    detail: all(now != null && S.measured(exactly(now)), S.theirFan(me(s))),
  };
}

/** The same for a fan that is ours. Green only when the measured RPM agrees. */
function fanVerdict(s: State): Verdict {
  const { fan: f, mode } = s;
  const P = T.proof;
  const rpm = num(s.rpm);
  const asked = num(f.requested);
  switch (f.status) {
    case "off":
      return { tone: "idle", text: T.top.ownFan(me(s)) };
    case "set":
      return { tone: "idle", text: P.set, detail: P.setHelp(rpm) };
    case "ok":
      return { tone: "good", text: s.rpm === 0 ? P.okOff : P.ok, detail: T.top.measured(`${rpm} RPM`) };
    case "settling":
      return { tone: "idle", text: P.settling, detail: P.now(rpm) };
    case "firmware_minimum":
      return { tone: "idle", text: P.minimum, detail: P.minimumHelp };
    case "recovering":
      return { tone: "bad", text: P.wrong, detail: all(P.wrongHelp(asked, rpm), f.step ? P.hotStep(f.step) : P.ignoring, P.trying(f.attempts, f.max_attempts)) };
    case "unverified":
      return { tone: "wait", text: P.unverified(asked) };
    case "guard":
      return { tone: "wait", text: P.guard(rpm), detail: P.guardHelp };
    case "guard_slow":
      return { tone: "bad", text: P.guardSlow(rpm), detail: P.guardSlowHelp };
    case "paused":
      return { tone: "idle", text: P.paused };
    case "switched_off":
      return { tone: "wait", text: P.switchedOff, detail: P.switchedOffHelp };
    case "needs_custom":
      return { tone: "wait", text: P.needsCustom, detail: P.needsCustomHelp };
    case "stuck":
      return { tone: "bad", text: T.fanTest.restart, detail: T.fanTest.restartHelp };
    case "checking":
      return { tone: "wait", text: T.help.checking };
    case "write_failed":
      return { tone: "bad", text: P.refused };
    case "gave_up":
      switch (f.gave_up) {
        case "contested":
          return { tone: "bad", text: P.contested, detail: P.contestedHelp };
        case "write_failed":
          return { tone: "bad", text: P.refused, detail: P.refusedHelp };
        case "stuck":
          return { tone: "bad", text: T.fanTest.restart, detail: T.fanTest.restartHelp };
        case "error":
          return { tone: "bad", text: P.error, detail: P.errorHelp };
        default: {
          // Some firmware is reported to follow a custom fan table only in Custom mode.
          const next = s.can.fan !== "chip" ? P.gaveUpReport : mode && mode !== "custom" ? P.gaveUpMode(modeName(mode)) : P.gaveUpNext;
          return { tone: "bad", text: P.gaveUp(f.max_attempts, rpm), detail: all(P.gaveUpHelp, next) };
        }
      }
    default:
      return { tone: "wait", text: f.status };
  }
}

/** Why the fan has to be tested again, if it was before. */
export const testProblem = (s: State) => T.fanTest.locked[s.fan_test?.locked ?? ""];

/** How the last fan test ended. */
export function testVerdict(s: State): Verdict {
  const F = T.fanTest;
  const last = s.fan_test?.last;
  const won = last?.tried.find((t) => t.why === null);
  if (last?.restart) return { tone: "bad", text: F.restart, detail: F.restartHelp };
  if (last?.passed && won) {
    const [first, second] = won.speeds.map(num);
    return { tone: "good", text: F.passed, detail: all(F.passedHelp(first, second), F.passedNext(controls(s)[s.can.power ? 1 : 0][1])) };
  }
  if (last?.why) return { tone: "wait", text: F.early, detail: F.why[last.why] };
  const why = last?.tried.map((t) => F.why[t.why ?? ""]).find(Boolean);
  return why ? { tone: "wait", text: F.failed, detail: why } : { tone: "bad", text: F.failed, detail: F.failedHelp };
}

/** What the whole diagnosis points at, in one sentence plus what to do next. */
export function diagnosisVerdict(d: Diagnosis): Verdict {
  const D = T.diagnosis;
  const rpm = num(d.firmware_rpm);
  switch (d.conclusion) {
    case "works_now":
      return { tone: "good", text: D.works, detail: D.worksHelp };
    case "table_fixes_it":
      return { tone: "good", text: D.fixes, detail: D.fixesHelp };
    case "override_was_stuck":
      return { tone: "good", text: D.stuck, detail: all(D.stuckHelp(rpm, num(d.override_cleared_rpm)), D.windows, D.stuckAgain) };
    case "override_returns":
      return { tone: "bad", text: D.returns, detail: all(D.returnsHelp, D.windows, D.details) };
    case "chip_thinks_hot":
      return { tone: "bad", text: d.step ? D.thinksHotStep(d.step) : D.thinksHot, detail: D.thinksHotHelp };
    case "mode_matters":
      return { tone: "wait", text: D.modeMatters(list(...(d.quiet_modes ?? []).map(modeName))), detail: D.modeMattersHelp };
    case "nothing_moves_it":
      return { tone: "bad", text: D.nothing(rpm), detail: D.nothingHelp };
    case "table_ignored":
      return { tone: "bad", text: D.ignored, detail: D.ignoredHelp };
    default:
      return { tone: "wait", text: D.early, detail: D.earlyWhy[d.why ?? ""] };
  }
}

/** The measurements behind the verdict, one line each. */
export function diagnosisLines(d: Diagnosis): string[] {
  const D = T.diagnosis;
  const out: string[] = [];
  const line = (label: string, v: Num | undefined) => v != null && out.push(pair(label, `${num(v)} RPM`));
  line(D.firmware, d.firmware_rpm);
  if (d.override != null) out.push(d.override ? D.startOn : D.startOff);
  line(D.cleared, d.override_cleared_rpm);
  line(D.testOn, d.override_on_rpm);
  line(D.testOff, d.after_override_rpm);
  line(D.table1, d.table_1_rpm);
  line(D.table2, d.table_2_rpm);
  for (const [m, v] of Object.entries(d.modes ?? {})) {
    if (v.refused) out.push(D.modeRefused(modeName(m)));
    else line(D.mode(modeName(m)), v.rpm);
    if (v.reverted_after != null) out.push(D.modeReverted(modeName(m), modeName(v.reverted_to), v.reverted_after));
  }
  for (const f of d.findings) {
    if (f.code === "ec_version") out.push(D.versions(f.bios, f.ec));
    if (f.code === "other_tool") out.push(D.otherTool(f.name));
    if (f.code === "sensor_hot") out.push(D.hotSensor(f.name, f.temp, f.cpu));
  }
  return out;
}
