// The full diagnostic: the window that asks for it once, a few questions, the run, and the thanks. The tests
// themselves run in the backend (lab.py) and go on there when the window closes. At the end the results are
// sent by themselves, which this window says before the start.
import { ButtonItem, ConfirmModal, Focusable, showModal, SliderField } from "@decky/ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { FaChevronRight, FaClock, FaEnvelope, FaHeartbeat, FaLock } from "react-icons/fa";
import { api, type Lab, type LabAnswers, type LabNumbers, type Results, type State } from "./api";
import { staysOn, syncAwake } from "./awake";
import { Heavy } from "./heavy";
import { SteamyLogo } from "./logo";
import { exactly, me, num } from "./say";
import { T } from "./strings";
import { ACCENT, Styles } from "./styles";
import { Press, Row, VerdictBox } from "./ui";

const X = T.diagnostic;
const orange = "#ffa64d";
type View = "invite" | "questions" | "running" | "ended" | "report";

const text = { fontSize: 14, lineHeight: 1.5, margin: "0 0 10px" };

function Invite({ state, minutes }: { state: State; minutes: number | null }) {
  const mine = me(state);
  if (state.diagnostic.measured) {
    return (
      <>
        <div className="sl-about-top" style={{ marginBottom: 14 }}>
          <SteamyLogo size={64} />
          <div style={{ fontSize: 14, lineHeight: 1.5 }}>{X.own(mine)}</div>
        </div>
        <p style={text}>{X.ownNews}</p>
        <p style={text}>{X.ownFriends}</p>
        <p style={{ ...text, margin: 0 }}>{X.signed}</p>
      </>
    );
  }
  const points: [ReactNode, string, string][] = [
    [<FaClock />, X.points.time, X.points.timeHelp(minutes ?? 20)],
    [<FaEnvelope />, X.points.sent, X.points.sentHelp],
    [<FaLock />, X.points.where, X.points.whereHelp],
  ];
  return (
    <>
      <p style={text}>{X.big}</p>
      <p style={{ ...text, marginBottom: 6 }}><b>{X.ask(mine)}</b></p>
      <p style={{ ...text, marginBottom: 14 }}>{X.signed}</p>
      <div className="sl-about-list">
        {points.map(([icon, title, help]) => (
          <div key={title} className="sl-about-point">
            <span>{icon}</span>
            <div>
              {title}
              <small>{help}</small>
            </div>
          </div>
        ))}
      </div>
      <div className="sl-note" style={{ marginTop: 10 }}>{X.findLater}</div>
    </>
  );
}

type Answers = Partial<LabAnswers> & { room_f: number };
const ASKED: ["place" | "fan" | "cover", string, Record<string, string>][] = [["place", X.place, X.places], ["fan", X.fan, X.fans], ["cover", X.cover, X.covers]];

function Questions({ a, set, note }: { a: Answers; set: (change: Partial<Answers>) => void; note: string | null }) {
  return (
    <>
      {ASKED.map(([id, asks, choices]) => (
        <div key={id}>
          <div style={{ fontSize: 14, fontWeight: 600, margin: "4px 0 6px" }}>{asks}</div>
          <Focusable className="sl-buttons" style={{ marginTop: 0 }} flow-children="row">
            {Object.entries(choices).map(([value, label]) => (
              <Press key={value} on={a[id] === value} onPress={() => set({ [id]: value })}>{label}</Press>
            ))}
          </Focusable>
        </div>
      ))}
      <SliderField label={X.room(a.room_f, Math.round((a.room_f - 32) / 1.8))} value={a.room_f} min={50} max={100} step={1} onChange={(room_f) => set({ room_f })} />
      <div className="sl-note" style={{ marginTop: 8, fontSize: 13, color: note ? orange : undefined }}>{note ?? X.before}</div>
    </>
  );
}

/** Whole minutes and whole percent only: whatever changes on the screen uses power, and this measures how much. */
function Running({ lab, whole, drawn, stop }: { lab: Lab; whole: number; drawn: { current: boolean }; stop: () => void }) {
  const done = whole ? Math.max(0, Math.min(100, Math.round((1 - lab.left_s / whole) * 100))) : 0;
  const minutes = Math.ceil(lab.left_s / 60);
  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12 }}>
        <span style={{ fontSize: 17, fontWeight: 700 }}>{X.running}</span>
        <span style={{ fontSize: 14, whiteSpace: "nowrap" }}>{minutes > 1 ? X.minutesLeft(minutes) : X.lastMinute}</span>
      </div>
      <div className="sl-bar" style={{ height: 10, margin: "12px 0 6px" }}>
        <div style={{ width: `${done}%`, background: ACCENT }} />
      </div>
      <div className="sl-note" style={{ fontSize: 13 }}>{X.parts[lab.test ?? "break"] ?? ""}</div>
      <div className="sl-card" style={{ marginTop: 12, fontSize: 13, lineHeight: 1.5, display: "grid", gap: 8 }}>
        <div style={staysOn() === false ? { color: orange } : undefined}><b>{X.awake}</b></div>
        <div>{X.charger}</div>
        <div>{X.normal}</div>
      </div>
      {lab.moving && (
        <>
          <style>{"@keyframes sl-lab { to { transform: rotate(360deg); } }"}</style>
          <div style={{ width: 40, height: 40, margin: "12px auto 0", borderRadius: "50%", border: `5px solid ${orange}`, borderTopColor: "transparent", animation: "sl-lab 1s linear infinite" }} />
        </>
      )}
      {lab.draw > 0 && <Heavy level={lab.draw} drawn={drawn} />}
      <Focusable className="sl-buttons" flow-children="row">
        <Press onPress={stop}>{X.stop}</Press>
      </Focusable>
    </>
  );
}

/** What somebody gets out of it right away. */
function Found({ n }: { n: LabNumbers }) {
  const most = (at: number) => n.rows.reduce<number | null>((v, r) => (typeof r[at] === "number" && (v === null || (r[at] as number) > v) ? (r[at] as number) : v), null);
  const rest = n.rows.find((r) => r[0] === "rest" && r[2] != null)?.[2] as number | undefined;
  const hot = most(3), fast = most(4);
  const facts: [string, string][] = [];
  if (rest != null) facts.push([X.atRest, exactly(rest)]);
  if (hot != null) facts.push([X.hottest, `${Math.round(hot)}°C (${Math.round(hot * 1.8 + 32)}°F)`]);
  if (fast) facts.push([X.fastest, `${num(fast)} RPM`]);
  if (!facts.length) return null;
  return (
    <>
      <div className="sl-group" style={{ marginBottom: 8 }}>{X.found}</div>
      <div className="sl-card sl-kv">{facts.flatMap(([what, value]) => [<span key={what}>{what}</span>, <span key={`${what}=`}>{value}</span>])}</div>
    </>
  );
}

function Ended({ state, results, n, see, send }: { state: State; results: Results; n: LabNumbers | null; see: () => void; send: () => void }) {
  const { run, busy, error } = results;
  const waits = !!run?.complete && !run.sent;
  return (
    <>
      <VerdictBox
        v={
          run?.sent ? { tone: "good", text: X.sentTitle, detail: X.sentText(me(state)) }
            : waits && (busy || !error) ? { tone: "wait", text: X.sending }
              : waits ? { tone: "wait", text: X.notSent, detail: X.notSentText }
                : { tone: "idle", text: X.stopped, detail: busy ? X.sending : X.stoppedText }
        }
      />
      {n && <Found n={n} />}
      <Focusable className="sl-buttons" flow-children="row">
        {waits && !busy && !!error && <Press on onPress={send}>{X.tryNow}</Press>}
        {!run?.sent && !waits && !busy && <Press onPress={send}>{X.sendThis}</Press>}
        <Press onPress={see}>{X.see}</Press>
      </Focusable>
    </>
  );
}

/** Steam hands `closeModal` to whatever is shown in a pop-up; `close` is ours, in case it does not. */
function DiagnosticWindow({ first, begin, closeModal, close }: { first: State; begin: View; closeModal?: () => void; close: () => void }) {
  const [state, setState] = useState(first);
  const [lab, setLab] = useState<Lab | null>(null);
  const [results, setResults] = useState<Results | null>(null);
  const [numbers, setNumbers] = useState<LabNumbers | null>(null);
  const [view, setView] = useState<View>(begin);
  const [answers, setAnswers] = useState<Answers>({ room_f: 70 });
  const [note, setNote] = useState<string | null>(null);
  const [report, setReport] = useState("");
  const [goesOn, setGoesOn] = useState(false);      // the rest of a run that was stopped
  const alive = useRef(true);
  const drawn = useRef(false);
  const whole = useRef(0);
  const leave = closeModal ?? close;
  const look = async () => {
    const [l, r] = await Promise.all([api.labState(drawn.current), api.resultsState()]).catch(() => [null, null] as const);
    if (!alive.current || !l || !r) return;
    if (l.testing) whole.current = Math.max(whole.current, l.left_s);
    setLab(l);
    setResults(r);
    setView((v) => (l.testing || l.finishing ? "running" : v === "running" ? "ended" : v));
  };
  useEffect(() => {
    void look();
    void api.getState(null).then((s) => s && alive.current && setState(s), () => undefined);
    const timer = setInterval(() => void look(), 1000);
    return () => {
      alive.current = false;
      open = null;
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    if (view === "ended") void api.labNumbers().then((n) => alive.current && setNumbers(n), () => undefined);
  }, [view]);
  const ready = !!(answers.place && answers.fan && answers.cover);
  const start = async (which: "diagnostic" | "left", given: Answers) => {
    whole.current = 0;
    const said = await api.runTests(which, given as LabAnswers, true).catch(() => "failed");
    if (!alive.current) return;
    if (said !== "started") return setNote(said === false ? T.coolingTest.locked : X.cant[said] ?? X.cantStart);
    setNote(null);
    setView("running");
    await look();
  };
  const see = () => void api.labReport().then((r) => {
    setReport(r);
    setView("report");
  }, () => undefined);
  const again = () => {
    setGoesOn((lab?.left ?? 0) > 0);
    if (lab?.answers) setAnswers(lab.answers);
    setNote(null);
    setView("questions");
  };
  const stopped = view === "ended" && !!results?.run && !results.run.complete && !results.run.sent && !results.busy;
  const own = view === "invite" && state.diagnostic.measured;
  const buttons = {
    invite: own ? { title: X.ownTitle, ok: T.close, go: leave, no: undefined, out: leave } : { title: X.inviteTitle(me(state)), ok: X.start, go: () => setView("questions"), no: X.later, out: leave },
    questions: { title: X.questions, ok: X.go, go: () => void start(goesOn ? "left" : "diagnostic", answers), no: X.later, out: leave },
    // Leaving never stops the run: that has its own button, so that B cannot do it by accident.
    running: { title: X.title, ok: X.hide, go: leave, no: undefined, out: leave },
    ended: stopped ? { title: X.title, ok: X.goOn, go: again, no: T.close, out: leave } : { title: X.title, ok: T.done, go: leave, no: undefined, out: leave },
    report: { title: X.see, ok: T.coolingTest.back, go: () => setView("ended"), no: undefined, out: () => setView("ended") },
  }[view];
  return (
    <ConfirmModal
      strTitle={buttons.title}
      bAlertDialog={!buttons.no}
      bOKDisabled={view === "questions" && !ready}
      strOKButtonText={buttons.ok}
      strCancelButtonText={buttons.no}
      onOK={buttons.go}
      onCancel={buttons.out}
      closeModal={() => undefined}
    >
      <div className="sl sl-scroll" key={view}>
        <Styles />
        {view === "invite" && <Invite state={state} minutes={lab?.minutes.diagnostic ?? null} />}
        {view === "questions" && <Questions a={answers} set={(change) => setAnswers((v) => ({ ...v, ...change }))} note={note} />}
        {view === "running" && lab && <Running lab={lab} whole={whole.current} drawn={drawn} stop={() => void api.stopTests().then(look, look)} />}
        {view === "ended" && results && <Ended state={state} results={results} n={numbers} see={see} send={() => void api.sendResults("").then(look, look)} />}
        {view === "report" && (
          <>
            <div className="sl-note">{X.seen}</div>
            {/* In pieces, so that the stick can scroll through it. */}
            {report.split("\n").reduce<string[][]>((all, line, i) => (i % 12 ? all[all.length - 1].push(line) : all.push([line]), all), []).map((lines, i) => (
              <Focusable key={i} onActivate={() => undefined}>
                <pre style={{ margin: 0, fontSize: 11, lineHeight: 1.35, whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{lines.join("\n")}</pre>
              </Focusable>
            ))}
          </>
        )}
      </div>
    </ConfirmModal>
  );
}

let open: (() => void) | null = null;

export function openDiagnostic(state: State, begin: View = "invite") {
  open?.();
  const modal: { Close: () => void } = showModal(<DiagnosticWindow first={state} begin={begin} close={() => modal.Close()} />, window, { strTitle: X.title });
  open = () => modal.Close();
}

export const closeDiagnostic = () => open?.();

/** The backend needs the window for a test that draws something, and somebody has hidden it. */
export const showDiagnostic = () => {
  if (!open) void api.getState(null).then((s) => s && !open && openDiagnostic(s, "running"), () => undefined);
};

/** The run is over. */
export function diagnosticNews(news: string, tell: (text: string) => void) {
  void syncAwake();
  if (!open) tell(news === "finished" ? X.toastDone : X.toastStopped);
}

/** While it runs, at the top of the panel, and otherwise under Help. */
export function DiagnosticRow({ state }: { state: State }) {
  const { running, left_s, sent } = state.diagnostic;
  const minutes = Math.ceil(left_s / 60);
  if (!running) {
    return (
      <Row>
        <ButtonItem layout="below" description={sent ? X.openDone : X.openHelp(me(state))} onClick={() => openDiagnostic(state)}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <FaHeartbeat size={13} />
            {X.open}
          </span>
        </ButtonItem>
      </Row>
    );
  }
  const show = () => openDiagnostic(state, "running");
  return (
    <Row>
      <Focusable className="sl-sec-head sl-sec" onActivate={show} onClick={show}>
        <span className="sl-sec-title">
          <span style={{ color: ACCENT, display: "inline-flex" }}><FaHeartbeat /></span>
          <span>
            {X.title}
            <small className="sl-sister">{minutes > 1 ? X.minutesLeft(minutes) : X.lastMinute}</small>
          </span>
        </span>
        <FaChevronRight size={11} />
      </Focusable>
    </Row>
  );
}
