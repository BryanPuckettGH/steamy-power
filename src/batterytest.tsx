// What the battery test shows: how it works, how far it is, and what it found. The test itself runs in
// the backend (batterytest.py) and goes on there when the window closes.
import { Focusable } from "@decky/ui";
import type { BatteryResult, Num, State } from "./api";
import { staysOn } from "./awake";
import { batteryFlow, exactly, list, num } from "./say";
import { T } from "./strings";
import { ACCENT } from "./styles";
import { Press, Steps, VerdictBox, type Step } from "./ui";

const B = T.battery;
const X = T.batteryTest;
const STOP = 5;   // percent, as in batterytest.py
const [GOOD, FAIR] = [80, 65];   // percent of new

const one = (v: number, unit: string) => `${v.toLocaleString(T.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}\u00a0${unit}`;
const lasting = (s: number) => {
  const m = Math.round(s / 60);
  return [m >= 60 && B.hours(Math.floor(m / 60)), (m < 60 || m % 60) && B.minutes(m % 60)].filter(Boolean).join(" ");
};
const day = (at: number) => new Date(at * 1000).toLocaleDateString(T.locale, { year: "numeric", month: "short", day: "numeric" });

/** The result in a few words, or null when the test was too short for one. */
export const inShort = (r: BatteryResult): string | null =>
  r.percent != null ? X.head(r.percent) : r.whole != null ? X.headPlain(one(r.whole, "Wh")) : null;

/** Before the start: everything has to be green. `note`: why it can't be prepared. */
export function Checks({ state, note, stop }: { state: State; note: string | null; stop: () => void }) {
  const { state: phase, full } = state.battery_test;
  const { battery_pct: percent, ac_online: plugged } = state.sensors;
  if (note) return <div style={{ fontSize: 14, lineHeight: 1.45, color: "#ffa64d" }}>{note}</div>;
  const playing = state.game.appid != null;
  const steps: Step[] = [
    { state: plugged ? "done" : "todo", text: X.plug, detail: plugged ? undefined : X.plugHelp },
    { state: full ? "done" : plugged ? "busy" : "todo", text: X.full, detail: full ? undefined : list(X.fullNow(percent ?? 0), batteryFlow(state.sensors)) },
    { state: playing ? "todo" : "done", text: X.noGame, detail: playing ? X.noGameHelp : undefined },
  ];
  return (
    <>
      <div style={{ fontSize: 14, lineHeight: 1.45, marginBottom: 12 }}>{X.how(STOP)}</div>
      <div className="sl-card">
        <Steps steps={steps} />
      </div>
      <div className="sl-note" style={{ marginTop: 10, fontSize: 13 }}>{full ? X.upright : X.waitingText}</div>
      <div className="sl-note" style={{ marginTop: 6, fontSize: 13 }}>{X.back}</div>
      {phase && (
        <Focusable className="sl-buttons" flow-children="row">
          <Press onPress={stop}>{X.stop}</Press>
        </Focusable>
      )}
    </>
  );
}

/** After Start: pull the plug, then every setting as it is made, then how far it is. */
export function Progress({ state, stop }: { state: State; stop: () => void }) {
  const { state: phase, run } = state.battery_test;
  const running = phase === "running" ? run : null;
  const { set } = running ?? {};
  const made = (ok: boolean | null | undefined, text: string): Step[] => (ok == null ? [] : [{ state: ok ? "done" : "busy", text }]);
  const middle = state.watts.middle;
  const steps: Step[] = [
    { state: running ? "done" : "busy", text: X.unplug, detail: running ? undefined : X.unplugHelp },
    ...(running && set
      ? [
          ...made(set.screen, X.setScreen(running.bright)),
          ...made(set.fan, X.setFan),
          ...made(set.power, middle ? X.setPower(`${middle}\u00a0W`) : X.setPowerPlain),
          ...(staysOn() === false ? [] : made(!!staysOn(), X.setAwake)),
          ...made(set.load, X.setLoad(`${running.aim_w}\u00a0W`)),
        ]
      : []),
  ];
  return (
    <>
      <div style={{ fontSize: 17, fontWeight: 700, marginBottom: 12 }}>{running ? X.running : X.ready}</div>
      {running && (
        <div className="sl-bar" style={{ height: 8, margin: "0 0 12px" }}>
          <div style={{ width: `${Math.round(Math.min(1, (running.start - running.end) / Math.max(1, running.start - STOP)) * 100)}%`, background: ACCENT }} />
        </div>
      )}
      <div className="sl-picks">
        <div className="sl-card">
          <Steps steps={steps} />
        </div>
        {running && (
          <div className="sl-card sl-kv" style={{ alignContent: "start" }}>
            <span>{B.level}</span>
            <span>{state.sensors.battery_pct ?? "?"}%</span>
            <span>{B.left}</span>
            <span>{running.left_s == null ? B.measuring : X.left(lasting(running.left_s))}</span>
            <span>{X.lasted}</span>
            <span>{lasting(running.seconds)}</span>
            <span>{X.gave}</span>
            <span>{one(running.wh, "Wh")}</span>
          </div>
        )}
      </div>
      {running && staysOn() === false && <div className="sl-note" style={{ marginTop: 10, color: "#ffa64d" }}>{X.asleep}</div>}
      <div className="sl-note" style={{ marginTop: 10, fontSize: 13 }}>{X.upright}</div>
      <Focusable className="sl-buttons" flow-children="row">
        <Press onPress={stop}>{X.stop}</Press>
      </Focusable>
    </>
  );
}

export function Result({ state, again }: { state: State; again: () => void }) {
  const { last: r, older, off_s: off } = state.battery_test;
  if (!r) return null;
  const grade = r.percent == null ? null : r.percent >= GOOD ? "good" : r.percent >= FAIR ? "fair" : "poor";
  const both = (wh: Num, mah: Num) => (wh == null ? "–" : one(wh, "Wh") + (mah == null ? "" : ` / ${num(mah)}\u00a0mAh`));
  const notes = [
    X.reasons[r.reason],
    r.reason === "died" && X.died(r.end),
    r.fell && X.fell(r.fell[0], r.fell[1]),
    r.steady === false && X.uneven,
    r.slept_s > 0 && X.slept,
    r.whole != null && X.estimate(r.start, r.end),
  ].filter(Boolean);
  const facts: [string, string][] = [
    ...(r.whole != null ? [[X.holds, both(r.whole, r.mah.whole)]] : []),
    ...(r.whole != null && r.new_wh != null ? [[X.fresh, both(r.new_wh, r.mah.new)], [X.lost, both(r.lost, r.mah.lost)]] : []),
    [X.tookLong, lasting(r.seconds)],
    ...(r.new_lasts_s != null ? [[X.newLong, lasting(r.new_lasts_s)]] : []),
    [X.load, exactly(r.watts)],
    ...(r.volts[0] != null && r.volts[1] != null ? [[X.voltage, X.fromTo(one(r.volts[0], "V"), one(r.volts[1], "V"))]] : []),
    ...(state.health.percent != null ? [[X.own, `${state.health.percent}%`]] : []),
  ] as [string, string][];
  return (
    <>
      {off != null && (
        <div style={{ marginBottom: 10 }}>
          <VerdictBox v={{ tone: "wait", text: X.offIn(`${Math.floor(off / 60)}:${String(off % 60).padStart(2, "0")}`), detail: X.offWhy }} />
        </div>
      )}
      <VerdictBox
        v={{ tone: grade ? ({ good: "good", fair: "wait", poor: "bad" } as const)[grade] : "idle", text: inShort(r) ?? X.short, detail: grade ? X.grades[grade] : undefined }}
      />
      <div className="sl-card sl-kv" style={{ marginTop: 10 }}>
        {facts.flatMap(([what, value]) => [<span key={what}>{what}</span>, <span key={`${what}=`}>{value}</span>])}
      </div>
      <div className="sl-note" style={{ marginTop: 8 }}>
        {day(r.at)}. {notes.join(" ")}
      </div>
      {older.length > 0 && (
        <>
          <div className="sl-group">{X.older}</div>
          <div className="sl-kv" style={{ marginTop: 6 }}>
            {older.flatMap((o) => [
              <span key={o.at}>{day(o.at)}</span>,
              <span key={`${o.at}=`}>{[o.percent != null && `${o.percent}%`, o.whole != null && one(o.whole, "Wh"), lasting(o.seconds)].filter(Boolean).join(" / ")}</span>,
            ])}
          </div>
        </>
      )}
      {off == null && (
        <Focusable className="sl-buttons" flow-children="row">
          <Press onPress={again}>{X.again}</Press>
        </Focusable>
      )}
    </>
  );
}
