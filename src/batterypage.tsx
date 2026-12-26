// The Battery page: how charging goes, health and the battery test. One window for all three, so
// that the panel itself only needs a button.
import { ButtonItem, ConfirmModal, Focusable, showModal } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { api, type State } from "./api";
import { syncAwake } from "./awake";
import { Checks, inShort, Progress, Result } from "./batterytest";
import { batteryFlow, chargerSays, chargeVerdict, list, pair, timeLeft } from "./say";
import { T } from "./strings";
import { Styles } from "./styles";
import { Press, Row, runsDown, VerdictBox } from "./ui";

const B = T.battery;
const X = T.batteryTest;
type View = "overview" | "test" | "checks";
const wh = (v: number) => v.toLocaleString(T.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function Overview({ state, test }: { state: State; test: () => void }) {
  const { sensors: x, charging, health, battery_test: t } = state;
  const verdict = chargeVerdict(charging);
  const found = t.last && inShort(t.last);
  return (
    <>
      <div className="sl-picks">
        <div className="sl-card sl-kv" style={{ alignContent: "start" }}>
          <span>{B.level}</span>
          <span>{list(`${x.battery_pct ?? "–"}%`, batteryFlow(x))}</span>
          {runsDown(x) && (
            <>
              <span>{B.left}</span>
              <span>{timeLeft(state.battery.minutes_left)}</span>
            </>
          )}
          <span>{B.charger}</span>
          <span>{chargerSays(charging)}</span>
        </div>
        <div className="sl-card sl-kv" style={{ alignContent: "start" }}>
          <span>{B.health}</span>
          <span>{health.percent == null ? B.notSaid : `${health.percent}%`}</span>
          {health.full_wh != null && health.new_wh != null && (
            <>
              <span>{B.holds}</span>
              <span>{B.holdsNow(wh(health.full_wh), wh(health.new_wh))}</span>
            </>
          )}
          <span>{B.cycles}</span>
          <span>{health.cycles ?? B.notSaid}</span>
        </div>
      </div>
      {verdict && (
        <div style={{ marginTop: 8 }}>
          <VerdictBox v={verdict} />
        </div>
      )}
      {health.percent != null && health.percent < 80 && <div className="sl-note" style={{ marginTop: 8, color: "#ffa64d" }}>{B.worn}</div>}
      <div className="sl-group">{X.title}</div>
      <div className="sl-note" style={{ marginTop: 6, fontSize: 13 }}>{found ?? X.openHelp}</div>
      <Focusable className="sl-buttons" flow-children="row">
        <Press on onPress={test}>{t.last ? X.see : X.open}</Press>
      </Focusable>
      <div className="sl-note">{B.readings}</div>
    </>
  );
}

/** Steam hands `closeModal` to whatever is shown in a pop-up; `close` is ours, in case it does not. */
function BatteryWindow({ first, start, closeModal, close }: { first: State; start: View; closeModal?: () => void; close: () => void }) {
  const [state, setState] = useState(first);
  const [view, setView] = useState<View>(start);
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
  const t = state.battery_test;
  const counting = t.off_s != null && !!t.last;
  const shown = counting ? "result" : view === "overview" ? view : t.state === "ready" || t.state === "running" ? "progress" : view === "test" && t.last && !t.state ? "result" : "checks";
  const ask = async (call: () => Promise<string | false>) => {
    const answer = await call().catch(() => "error");
    if (alive.current) setNote(answer === "started" ? null : (X.blocked[answer === false ? "locked" : answer] ?? T.fanTest.notStarted));
    await look();
  };
  // Charging to 100% takes the longest, so it begins as soon as somebody opens the checklist.
  const prepare = () => {
    setView("checks");
    if (!t.state) void ask(api.prepareBatteryTest);
  };
  const begin = () => ask(async () => {
    const answer = await api.startBatteryTest();
    return answer === "notFull" || answer === "game" ? "started" : answer;     // the checklist shows it
  });
  const stop = () => {
    setView("overview");
    void api.stopBatteryTest().then(look, () => undefined);
  };
  const leave = closeModal ?? close;
  const keepOn = () => {
    setView("test");
    void api.keepOn().then(look, () => undefined);
  };
  const seen = shown === "result" && !counting && t.unseen;
  useEffect(() => {
    if (seen) void api.batteryTestSeen().catch(() => undefined);
  }, [seen]);
  const back = () => {
    setNote(null);
    setView("overview");
  };
  const buttons = {
    overview: { ok: T.done, go: leave, no: undefined, out: leave },
    checks: { ok: X.start, go: () => void begin(), no: t.state ? X.hide : X.later, out: t.state ? leave : back },
    // Leaving never stops the test: that has its own button, so that B cannot do it by accident.
    progress: { ok: X.hide, go: leave, no: undefined, out: leave },
    result: counting ? { ok: X.keepOn, go: keepOn, no: undefined, out: keepOn } : { ok: X.done, go: back, no: undefined, out: back },
  }[shown];
  return (
    <ConfirmModal
      strTitle={shown === "overview" ? B.level : X.title}
      bAlertDialog={!buttons.no}
      bOKDisabled={shown === "checks" && !(t.state === "waiting" && t.full && state.game.appid == null)}
      strOKButtonText={buttons.ok}
      strCancelButtonText={buttons.no}
      onOK={buttons.go}
      onCancel={buttons.out}
      closeModal={() => undefined}
    >
      <div className="sl sl-scroll">
        <Styles />
        {shown === "overview" && <Overview state={state} test={() => (t.last || t.state ? setView("test") : prepare())} />}
        {shown === "checks" && <Checks state={state} note={note} stop={stop} />}
        {shown === "progress" && <Progress state={state} stop={stop} />}
        {shown === "result" && <Result state={state} again={prepare} />}
      </div>
    </ConfirmModal>
  );
}

let open: (() => void) | null = null;

export function openBattery(state: State, view: View = "overview") {
  open?.();
  const modal: { Close: () => void } = showModal(<BatteryWindow first={state} start={view} close={() => modal.Close()} />, window, { strTitle: B.level });
  open = () => modal.Close();
}

export const closeBattery = () => open?.();

/** News of the test from the backend. */
export async function testNews(news: string, tell: (text: string) => void) {
  void syncAwake();
  if (news !== "running") tell(news === "full" ? X.toastFull : news === "finished" ? X.toastDone : (X.reasons[news] ?? X.toastEnded));
  if (open || !["full", "running", "finished"].includes(news)) return;
  const state = await api.getState(null);
  if (state.game.appid == null) openBattery(state, "test");
}

/** All that the panel shows of it. */
export function BatteryButton({ state }: { state: State }) {
  const { battery_test: t, health, sensors } = state;
  const now = t.state
    ? pair(X.title, t.state === "running" ? X.running : t.state === "ready" ? X.unplug : t.full ? X.start : X.full)
    : list(health.percent == null ? "" : pair(B.health, `${health.percent}%`), batteryFlow(sensors));
  return (
    <Row>
      <ButtonItem layout="below" description={now} onClick={() => openBattery(state, t.state ? "test" : "overview")}>
        {B.page}
      </ButtonItem>
    </Row>
  );
}
