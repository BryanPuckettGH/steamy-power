// Is the fan dirty? The checklist, the test as it runs, what it found, and how to clean the fan. The
// test itself runs in the backend (coolingtest.py) and goes on there when the window closes.
import { ButtonItem, ConfirmModal, Focusable, showModal } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { FaBroom } from "react-icons/fa";
import { api, type CoolingResult, type CoolingTest, type State } from "./api";
import { staysOn, syncAwake } from "./awake";
import { HOT, OK, WARM } from "./charts";
import { exactly, num } from "./say";
import { T } from "./strings";
import { ACCENT, Styles } from "./styles";
import { deg, Press, Row, Steps, Toggle, VerdictBox, type Step } from "./ui";

const X = T.coolingTest;
type View = "test" | "how" | "guide";
const FAN_RPM = 6000;      // FAN in coolingtest.py
/** Degrees per watt: the two ends of the scale, and GOOD and BAD as in the backend. */
const [FROM, GOOD, BAD, TO] = [1.4, 2.3, 2.7, 3.6];
const along = (v: number) => Math.max(2, Math.min(98, ((v - FROM) / (TO - FROM)) * 100));
const COLORS: Record<string, string> = { good: OK, unsure: WARM, worse: WARM, bad: HOT };
const TONES = { good: "good", unsure: "wait", worse: "wait", bad: "bad" } as const;
const orange = "#ffa64d";

/** From clean to dusty, and where this one is. */
function Scale({ r }: { r: CoolingResult }) {
  return (
    <div style={{ margin: "18px 4px 14px" }}>
      <div style={{ position: "relative", height: 10, borderRadius: 5, background: `linear-gradient(90deg, ${OK} ${along(GOOD) - 8}%, ${WARM} ${along(GOOD) + 5}%, ${WARM} ${along(BAD) - 5}%, ${HOT} ${along(BAD) + 12}%)` }}>
        <div
          style={{ position: "absolute", top: -5, left: `${along(r.per_watt)}%`, width: 20, height: 20, marginLeft: -10, borderRadius: 10, boxSizing: "border-box", background: "#fff", border: `4px solid ${COLORS[r.grade]}`, boxShadow: "0 1px 5px #000a" }}
        />
      </div>
      <div className="sl-note" style={{ display: "flex", justifyContent: "space-between", marginTop: 9 }}>
        <span>{X.clean}</span>
        <span>{X.dusty}</span>
      </div>
    </div>
  );
}

function Before({ test, note }: { test: CoolingTest; note: string | null }) {
  return (
    <>
      <div style={{ fontSize: 14, lineHeight: 1.45, marginBottom: 12 }}>{X.how}</div>
      <div className="sl-card">
        <Steps steps={Object.entries(test.ready).map(([what, ok]) => ({ text: X.ready[what] ?? what, state: ok ? "done" : "todo" }))} />
      </div>
      <div className="sl-note" style={{ marginTop: 10, fontSize: 13 }}>{X.keep}</div>
      {note && <div className="sl-note" style={{ marginTop: 8, color: orange }}>{note}</div>}
    </>
  );
}

function Running({ state, test, stop }: { state: State; test: CoolingTest; stop: () => void }) {
  const high = test.part === "high";
  const { control_temp: temp, apu_w: watts } = state.sensors;
  const steady = state.rpm != null && Math.abs(state.rpm - FAN_RPM) < FAN_RPM * 0.15;
  const awake = staysOn();
  const now: [string, string][] = [
    [X.heat, deg(temp)],
    [X.fanNow, state.rpm == null ? "–" : `${num(state.rpm)} RPM`],
    [X.powerNow, watts == null ? "–" : exactly(watts)],
  ];
  const steps: Step[] = [
    { text: X.steps.power, state: state.power.status === "ok" ? "done" : "busy" },
    { text: X.steps.fan, state: steady ? "done" : "busy" },
    ...(awake === false ? [] : [{ text: X.steps.awake, state: awake ? "done" : "busy" } as Step]),
    { text: X.steps.low, state: high ? "done" : "busy" },
    { text: X.steps.high, state: high ? "busy" : "todo" },
    { text: X.steps.back, state: "todo" },
  ];
  return (
    <>
      <div style={{ fontSize: 17, fontWeight: 700 }}>{X.running}</div>
      <div className="sl-bar" style={{ height: 8, margin: "12px 0" }}>
        <div style={{ width: `${Math.round((test.done || 0) * 100)}%`, background: ACCENT }} />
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
      <div className="sl-note" style={{ marginTop: 10, fontSize: 13 }}>{X.keep}</div>
      <Focusable className="sl-buttons" flow-children="row">
        <Press onPress={stop}>{X.stop}</Press>
      </Focusable>
    </>
  );
}

function Result({ r, clean, again, cleaned }: { r: CoolingResult; clean: () => void; again: () => void; cleaned: (yes: boolean) => void }) {
  const change = r.change == null ? null : !r.differs ? X.same : r.change > 0 ? X.worseBy(r.change) : X.betterBy(-r.change);
  const per = r.per_watt.toLocaleString(T.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const facts: [string, string][] = [
    [X.hottest, deg(r.high.temp)],
    ...(r.reason === "hot" ? [] : [[X.perWatt, `${per}°`] as [string, string]]),
    ...(change && r.than ? [[X.than[r.than], change] as [string, string]] : []),
  ];
  const notes = [r.reason === "hot" && X.hotEnd, r.warm_place && X.warmPlace, X.estimate].filter(Boolean);
  const good = r.grade === "good";
  return (
    <>
      <VerdictBox v={{ tone: TONES[r.grade], text: r.paste ? X.stillHot : X.grades[r.grade], detail: r.paste ? X.paste : X.says[r.grade] }} />
      <Scale r={r} />
      <div className="sl-card sl-kv">
        {facts.flatMap(([what, value]) => [<span key={what}>{what}</span>, <span key={`${what}=`}>{value}</span>])}
      </div>
      <Focusable className="sl-buttons" flow-children="row">
        <Press on={!good} onPress={clean}>{X.guide}</Press>
        <Press onPress={again}>{X.again}</Press>
      </Focusable>
      <Toggle label={X.justCleaned} help={X.justCleanedHelp} on={r.cleaned} set={cleaned} />
      <div className="sl-note" style={{ marginTop: 6 }}>{notes.join(" ")}</div>
    </>
  );
}

function List({ title, steps }: { title: string; steps: readonly string[] }) {
  return (
    <>
      <div className="sl-group">{title}</div>
      <div style={{ display: "grid", gridTemplateColumns: "24px 1fr", gap: "9px 10px", margin: "10px 0 4px", fontSize: 14, lineHeight: 1.4 }}>
        {steps.flatMap((step, i) => [
          <span key={i} style={{ width: 22, height: 22, borderRadius: 11, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 12, fontWeight: 700, background: "var(--accent-soft)", color: ACCENT }}>
            {i + 1}
          </span>,
          <span key={step}>{step}</span>,
        ])}
      </div>
    </>
  );
}

/** Steam hands `closeModal` to whatever is shown in a pop-up; `close` is ours, in case it does not. */
function CoolingWindow({ first, closeModal, close }: { first: State; closeModal?: () => void; close: () => void }) {
  const [state, setState] = useState(first);
  const [view, setView] = useState<View>("test");
  const [note, setNote] = useState<string | null>(null);
  const alive = useRef(true);
  const look = async () => {
    const next = await api.getState(null).catch(() => null);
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
  const test = state.cooling_test;
  if (!test) return null;
  const shown = view === "guide" ? view : test.part ? "running" : view === "how" ? view : test.last && !test.last.result ? "failed" : test.result ? "result" : "how";
  const blocked = state.kid.locked ? X.locked : test.busy ? X.busy : null;
  const start = async () => {
    const answer = await api.startCoolingTest().catch(() => "error");
    setNote(answer === "started" ? null : answer === false ? X.locked : answer === "busy" ? X.busy : T.fanTest.notStarted);
    if (answer === "started") setView("test");
    await look();
  };
  const leave = closeModal ?? close;
  const buttons = {
    how: { ok: X.start, go: () => void start(), no: X.later, out: leave },
    // Leaving never stops the test: that has its own button, so that B cannot do it by accident.
    running: { ok: T.batteryTest.hide, go: leave, no: undefined, out: leave },
    failed: { ok: X.again, go: () => setView("how"), no: X.done, out: leave },
    result: { ok: X.done, go: leave, no: undefined, out: leave },
    guide: { ok: X.back, go: () => setView("test"), no: undefined, out: () => setView("test") },
  }[shown];
  return (
    <ConfirmModal
      strTitle={shown === "guide" ? X.guideTitle : X.title}
      bAlertDialog={!buttons.no}
      bOKDisabled={shown === "how" && (!!blocked || !Object.values(test.ready).every(Boolean))}
      strOKButtonText={buttons.ok}
      strCancelButtonText={buttons.no}
      onOK={buttons.go}
      onCancel={buttons.out}
      closeModal={() => undefined}
    >
      <div className="sl sl-scroll" key={shown}>
        <Styles />
        {shown === "how" && <Before test={test} note={note ?? blocked} />}
        {shown === "running" && <Running state={state} test={test} stop={() => void api.stopCoolingTest().then(look, () => undefined)} />}
        {shown === "failed" && test.last && (
          <>
            <VerdictBox v={{ tone: "idle", text: X.noResult, detail: X.reasons[test.last.reason] }} />
            {test.last.reason === "hot" && (
              <Focusable className="sl-buttons" flow-children="row">
                <Press onPress={() => setView("guide")}>{X.guide}</Press>
              </Focusable>
            )}
          </>
        )}
        {shown === "result" && test.result && (
          <Result r={test.result} clean={() => setView("guide")} again={() => setView("how")} cleaned={(yes) => void api.coolingCleaned(yes).then(look, () => undefined)} />
        )}
        {shown === "guide" && (
          <>
            <List title={X.outside} steps={X.outsideSteps} />
            <List title={X.inside} steps={X.insideSteps} />
          </>
        )}
      </div>
    </ConfirmModal>
  );
}

let open: (() => void) | null = null;

export function openCooling(state: State) {
  open?.();
  const modal: { Close: () => void } = showModal(<CoolingWindow first={state} close={() => modal.Close()} />, window, { strTitle: X.title });
  open = () => modal.Close();
}

export const closeCooling = () => open?.();

/** News of the test from the backend. */
export function coolingNews(news: string, tell: (text: string) => void) {
  void syncAwake();
  if (!open && news !== "started" && news !== "high") tell(news === "finished" || news === "hot" ? X.toastDone : X.reasons[news] ?? X.noResult);
}

export function CoolingButton({ state }: { state: State }) {
  const test = state.cooling_test;
  if (!test) return null;
  return (
    <Row>
      <ButtonItem layout="below" description={test.part ? X.running : test.result ? (test.result.paste ? X.stillHot : X.grades[test.result.grade]) : X.openHelp} onClick={() => openCooling(state)}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          <FaBroom size={13} />
          {X.open}
        </span>
      </ButtonItem>
    </Row>
  );
}
