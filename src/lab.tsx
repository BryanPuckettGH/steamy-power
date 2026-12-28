// The whole page of a test version: buttons that run tests, Send report, and the way back.
// Only in English, like the developer page.
import { ButtonItem, PanelSection } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { api, type Lab, type State } from "./api";
import { LOCKED, Report, why } from "./developer";
import { KidBanner } from "./kid";
import { T } from "./strings";
import { Styles } from "./styles";
import { deg, Note, Row, watts, type Act } from "./ui";
import { installVersion } from "./update";

const TESTS: [id: string, name: string, does: string][] = [
  ["rest", "Power at rest", "Finds out where the watts come from when nothing runs."],
  ["fan", "Fan speeds", "Tries ten fan speeds. It gets loud for a moment."],
  ["load", "Steady load", "Holds 9, 12, 15 and 18 watts, and checks how steady they are."],
  ["cooling", "Cooling", "The same load with four fan speeds. It gets warm."],
  ["profile", "New fan profile", "Only the new fan curve test."],
];
const NAMES: Record<string, string> = { ...Object.fromEntries(TESTS), break: "Break" };

const CANT: Record<string, string> = {
  battery: "The battery needs at least 20%, or plug in the charger.",
  battery_all: "All tests together need at least 45% battery, or the charger plugged in.",
  game: "Close the game first.",
  cool: "It is too warm right now. Wait a minute and press again.",
  busy: "Another test is still finishing. Wait a few seconds and press again.",
};
const ENDED: Record<string, string> = {
  finished: "done",
  cancelled: "stopped",
  hot: "ended, it got too hot",
  game: "ended, a game was started",
  charger: "ended, the charger was plugged in or pulled out",
  slept: "ended, it went to sleep",
  changed: "ended, a setting was changed",
  background: "ended, something else was using power",
  load: "ended, the loads came out too much alike",
  fan: "ended, the fan did not listen",
};

/** GitHub can show the test version before this one for a few minutes. */
const isNewer = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true }) > 0;

const time = (s: number) => (s < 60 ? "less than a minute" : `about ${Math.round(s / 60)} min`);

function Running({ lab }: { lab: Lab }) {
  return (
    <div className="sl-card">
      <div style={{ fontSize: 15, fontWeight: 700 }}>{lab.test ? NAMES[lab.test] : "Cooling down before the next test"}</div>
      <div className="sl-note" style={{ marginTop: 6 }}>
        {lab.part && <div>{`Now: ${lab.part}`}</div>}
        <div>{`${watts(lab.watts)}, ${deg(lab.temp)}C, fan ${lab.rpm ?? "–"} RPM`}</div>
        <div>{`Still ${time(lab.left_s)}. Keep this page open and don't press anything.`}</div>
      </div>
      {/* Nothing else here moves: drawing it again and again uses power, and this measures how much. */}
      {lab.moving && (
        <>
          <style>{"@keyframes sl-lab { to { transform: rotate(360deg); } }"}</style>
          <div style={{ width: 40, height: 40, margin: "12px auto 0", borderRadius: "50%", border: "5px solid #ffa64d", borderTopColor: "transparent", animation: "sl-lab 1s linear infinite" }} />
        </>
      )}
    </div>
  );
}

function Done({ lab }: { lab: Lab }) {
  if (!lab.done.length) return null;
  return (
    <div className="sl-card" style={{ marginTop: 12 }}>
      {lab.done.map((d, i) => (
        <div key={i} style={{ fontSize: 14, lineHeight: 1.5 }}>
          <b>{NAMES[d.test] ?? d.test}</b>
          {`: ${ENDED[d.ended] ?? `ended (${d.ended})`}`}
          {d.points?.map((p, n) => (
            <div key={n} className="sl-note">{`${watts(p.watts)}, ${deg(p.temp)}C, fan ${p.fan}%`}</div>
          ))}
        </div>
      ))}
    </div>
  );
}

export function TestPage({ state, act }: { state: State; act: Act }) {
  const [lab, setLab] = useState<Lab | null>(null);
  const [newer, setNewer] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const here = useRef(true);
  const look = () => api.labState().then((v) => here.current && setLab(v), () => undefined);
  useEffect(() => {
    here.current = true;
    void look();
    void api.checkTestVersion().then((t) => here.current && t.error === undefined && isNewer(t.version, state.version) && setNewer(t.version), () => undefined);
    const timer = setInterval(look, 1000);
    return () => {
      here.current = false;
      clearInterval(timer);
    };
  }, []);
  const run = async (which: string) => {
    setNote(null);
    const said = await api.runTests(which).catch(() => "failed");
    if (said !== "started") setNote(said === false ? LOCKED : CANT[said] ?? "It could not start. Press again.");
    await look();
  };
  const install = async (which: "test" | "stable") => {
    if (busy) return;
    setBusy(true);
    setNote("Downloading and checking...");
    const problem = await installVersion(which).catch(() => T.update.failed);
    if (!here.current) return;
    setBusy(false);
    setNote(problem === null ? null : why(problem));
  };
  const button = (key: string, label: string, press: () => void, does?: string) => (
    <Row key={key}>
      <ButtonItem layout="below" description={does} onClick={press}>
        {label}
      </ButtonItem>
    </Row>
  );
  return (
    <div className="sl">
      <Styles />
      <PanelSection title={`Test version ${state.version}`}>
        <KidBanner state={state} act={act} />
        {!lab ? (
          <Note>{T.loading}</Note>
        ) : lab.testing ? (
          <>
            <Row>
              <Running lab={lab} />
            </Row>
            {button("stop", "Stop", () => void api.stopTests().then(look, look))}
            <Row>
              <Done lab={lab} />
            </Row>
          </>
        ) : (
          <>
            {note && <Note warn>{note}</Note>}
            {button("all", "Run everything", () => void run("all"), `All five tests, one after the other, about ${lab.minutes.all} minutes.`)}
            {TESTS.map(([id, name, does]) => button(id, name, () => void run(id), `${does} About ${lab.minutes[id]} min.`))}
            <Row>
              <Done lab={lab} />
            </Row>
            <Row>
              <Report />
            </Row>
            {newer && button("newer", `Get test version ${newer}`, () => void install("test"))}
            {button("back", "Back to the normal version", () => void install("stable"), "Your own settings come back too.")}
          </>
        )}
      </PanelSection>
    </div>
  );
}
