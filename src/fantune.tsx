// Fan speeds made for this one handheld, where it is used: the checklist, the test as it runs, and
// what it found. The test itself runs in the backend (fantune.py) and goes on when the window closes.
import { ButtonItem, ConfirmModal, Focusable, showModal } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { FaMagic } from "react-icons/fa";
import { api, type FanTune, type State, type TunedFan } from "./api";
import { staysOn, syncAwake } from "./awake";
import { CurveChart, tempColor } from "./charts";
import { openDeveloper } from "./developer";
import { exactly, list, num } from "./say";
import { T } from "./strings";
import { ACCENT, Styles } from "./styles";
import { Press, Row, Steps, VerdictBox, type Step } from "./ui";

const X = T.fanTune;
const C = T.coolingTest;      // the same words as in the other test
const PARTS = ["rest", "light", "medium", "heavy"] as const;
/** In both, because many people know only one of them. */
const fahrenheit = (t: number) => Math.round(t * 1.8 + 32);
const both = (t: number | null | undefined) => (t == null ? "–" : `${Math.round(t)}°C / ${fahrenheit(t)}°F`);
const orange = "#ffa64d";

const Headline = () => <div style={{ fontSize: 18, fontWeight: 800, lineHeight: 1.3, marginBottom: 10 }}>{X.madeFor}</div>;

function Before({ test, note }: { test: FanTune; note: string | null }) {
  return (
    <>
      <Headline />
      <div style={{ fontSize: 14, lineHeight: 1.45, marginBottom: 12 }}>{X.how}</div>
      <div className="sl-card">
        <Steps steps={Object.entries(test.ready).map(([what, ok]) => ({
          text: X.ready[what] ?? what,
          detail: what === "quiet" && !ok && test.idle_w != null ? X.busyNow(exactly(test.idle_w)) : undefined,
          state: ok ? "done" : "todo",
        }))} />
      </div>
      <div style={{ marginTop: 12, fontSize: 14, lineHeight: 1.45 }}>
        <b>{X.hold}</b> {X.cover}
      </div>
      {note && <div className="sl-note" style={{ marginTop: 8, color: orange }}>{note}</div>}
    </>
  );
}

function Running({ state, test, stop }: { state: State; test: FanTune; stop: () => void }) {
  const { control_temp: temp } = state.sensors;
  const watts = test.watts;
  const at = PARTS.indexOf(test.part ?? "rest");
  const awake = staysOn();
  const found = (i: number) => (test.points[i] ? X.found(both(test.points[i].temp), test.points[i].fan) : undefined);
  const steps: Step[] = [
    ...PARTS.map((id, i): Step => ({ text: X.parts[id], detail: found(i) ?? (i === at ? X.finding : undefined), state: i < at ? "done" : i === at ? "busy" : "todo" })),
    { text: C.steps.back, state: "todo" },
  ];
  const now: [string, string][] = [
    [C.heat, both(temp)],
    ...(test.goal == null ? [] : [[X.goal, both(test.goal)] as [string, string]]),
    [C.fanNow, state.rpm == null ? "–" : `${num(state.rpm)} RPM`],
    [C.powerNow, watts == null ? "–" : exactly(watts)],
  ];
  return (
    <>
      <div style={{ fontSize: 17, fontWeight: 700 }}>{X.running}</div>
      <div className="sl-bar" style={{ height: 8, margin: "12px 0" }}>
        <div style={{ width: `${Math.round(test.done * 100)}%`, background: ACCENT }} />
      </div>
      <div className="sl-picks">
        <div className="sl-card">
          <Steps steps={steps} />
        </div>
        <div className="sl-card sl-kv" style={{ alignContent: "start" }}>
          {now.flatMap(([what, value]) => [<span key={what}>{what}</span>, <span key={`${what}=`}>{value}</span>])}
        </div>
      </div>
      {awake === false && <div className="sl-note" style={{ marginTop: 10, color: orange }}>{T.batteryTest.asleep}</div>}
      <Focusable className="sl-buttons" flow-children="row">
        <Press onPress={stop}>{C.stop}</Press>
      </Focusable>
    </>
  );
}

function Result({ state, r, again, stopUsing }: { state: State; r: TunedFan; again: () => void; stopUsing: () => void }) {
  const used = !!state.fan_tune?.used;
  return (
    <>
      <VerdictBox v={{ tone: "good", text: used ? X.inUse : X.notInUse, detail: X.made(new Date(r.at * 1000).toLocaleDateString(T.locale, { month: "long", day: "numeric" })) }} />
      <div style={{ margin: "14px 0 0" }}>
        <Headline />
      </div>
      <div className="sl-picks">
        <div className="sl-card">
          <CurveChart stepTemps={state.fan.step_temps} steps={r.steps} temp={state.sensors.control_temp} duty={used ? state.fan.requested : null} fahrenheit />
        </div>
        <div className="sl-card" style={{ display: "grid", gridTemplateColumns: "1fr auto auto", gap: "8px 10px", alignContent: "center", fontSize: 13, fontVariantNumeric: "tabular-nums" }}>
          {["", C.heat, C.fanNow].map((head, i) => (
            <span key={i} className="sl-note" style={{ textAlign: i ? "right" : undefined }}>{head}</span>
          ))}
          {r.points.flatMap((p, i) => [
            <span key={i}>{list(X.short[PARTS[i]], `${Math.round(p.watts)}\u00a0W`)}</span>,
            <b key={`${i}t`} style={{ textAlign: "right", whiteSpace: "nowrap", color: tempColor(p.temp) }}>{both(p.temp)}</b>,
            <b key={`${i}f`} style={{ textAlign: "right" }}>{p.fan}%</b>,
          ])}
        </div>
      </div>
      {r.hot && <div className="sl-note" style={{ marginTop: 10, color: orange }}>{X.hot}</div>}
      <Focusable className="sl-buttons" flow-children="row">
        {used && <Press onPress={stopUsing}>{X.stopUsing}</Press>}
        <Press onPress={again}>{C.again}</Press>
      </Focusable>
      <div className="sl-note">{X.when}</div>
    </>
  );
}

/** Steam hands `closeModal` to whatever is shown in a pop-up; `close` is ours, in case it does not. */
function TuneWindow({ first, closeModal, close }: { first: State; closeModal?: () => void; close: () => void }) {
  const [state, setState] = useState(first);
  const [retry, setRetry] = useState(false);
  const [seen, setSeen] = useState(!first.fan_tune?.part && first.fan_tune?.last !== "finished");      // a failed one from before is old news
  const [note, setNote] = useState<string | null>(null);
  const source = first.source.shown;
  const alive = useRef(true);
  const look = async () => {
    const next = await api.getState(source).catch(() => null);
    if (next && alive.current) setState(next);
  };
  useEffect(() => {
    const timer = setInterval(() => void look(), 1000);
    return () => {
      alive.current = false;
      open = null;
      clearInterval(timer);
    };
  }, []);
  const test = state.fan_tune;
  if (!test) return null;
  const failed = !seen && !!test.last && test.last !== "finished";
  const shown = test.part ? "running" : retry ? "how" : failed ? "failed" : test.result ? "result" : "how";
  const blocked = state.kid.locked ? C.locked : test.busy ? C.busy : null;
  const start = async () => {
    const answer = await api.startFanTune().catch(() => "error");
    setNote(answer === "started" ? null : answer === false ? C.locked : answer === "busy" ? C.busy : T.fanTest.notStarted);
    if (answer === "started") {
      setRetry(false);
      setSeen(false);
    }
    await look();
  };
  const use = (yes: boolean) => void api.useTuned(yes, source).then(look, () => undefined);
  const leave = closeModal ?? close;
  const buttons = {
    how: { ok: C.start, go: () => void start(), no: C.later },
    // Leaving never stops the test: that has its own button, so that B cannot do it by accident.
    running: { ok: T.batteryTest.hide, go: leave, no: undefined },
    failed: { ok: C.again, go: () => setRetry(true), no: C.done },
    result: test.used ? { ok: C.done, go: leave, no: undefined } : { ok: X.use, go: () => use(true), no: C.later },
  }[shown];
  const wrong = shown === "how" ? !!blocked || !Object.values(test.ready).every(Boolean) : shown === "result" && !test.used && state.kid.locked;
  return (
    <ConfirmModal
      strTitle={X.title}
      bAlertDialog={!buttons.no}
      bOKDisabled={wrong}
      strOKButtonText={buttons.ok}
      strCancelButtonText={buttons.no}
      onOK={buttons.go}
      onCancel={leave}
      closeModal={() => undefined}
    >
      <div className="sl sl-scroll" key={shown}>
        <Styles />
        {shown === "how" && <Before test={test} note={note ?? blocked} />}
        {shown === "running" && <Running state={state} test={test} stop={() => void api.stopFanTune().then(look, () => undefined)} />}
        {shown === "failed" && <VerdictBox v={{ tone: "idle", text: C.noResult, detail: X.reasons[test.last!] ?? C.reasons[test.last!] }} />}
        {(shown === "failed" || shown === "result") && state.is_test && (
          <Focusable className="sl-buttons" flow-children="row">
            <Press onPress={() => { leave(); openDeveloper(state); }}>Send report</Press>
          </Focusable>
        )}
        {shown === "result" && test.result && <Result state={state} r={test.result} again={() => setRetry(true)} stopUsing={() => use(false)} />}
      </div>
    </ConfirmModal>
  );
}

let open: (() => void) | null = null;

export function openTune(state: State) {
  open?.();
  const modal: { Close: () => void } = showModal(<TuneWindow first={state} close={() => modal.Close()} />, window, { strTitle: X.title });
  open = () => modal.Close();
}

export const closeTune = () => open?.();

/** News of the test from the backend. */
export function tuneNews(news: string, tell: (text: string) => void) {
  void syncAwake();
  if (!open && news !== "started" && !(PARTS as readonly string[]).includes(news)) tell(news === "finished" ? X.toastDone : X.reasons[news] ?? C.reasons[news] ?? C.noResult);
}

export function TuneButton({ state }: { state: State }) {
  const test = state.fan_tune;
  if (!test) return null;
  return (
    <Row>
      <ButtonItem layout="below" description={test.part ? X.running : test.used ? X.inUse : test.result ? X.notInUse : X.openHelp} onClick={() => openTune(state)}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          <FaMagic size={13} />
          {test.result ? X.title : X.open}
        </span>
      </ButtonItem>
    </Row>
  );
}
