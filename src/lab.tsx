// The whole page of a test version: buttons that run tests, Send report, and the way back.
// Only in English, like the developer page.
import { ButtonItem, ConfirmModal, Focusable, Navigation, PanelSection, QuickAccessTab, showModal, SliderField } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { staysOn } from "./awake";
import { api, type Cleaned, type Lab, type LabAnswers, type LabNumbers, type State } from "./api";
import { Guard, LOCKED, Report, why } from "./developer";
import { KidBanner } from "./kid";
import { T } from "./strings";
import { Styles } from "./styles";
import { deg, Note, Press, Row, VerdictBox, watts, type Act } from "./ui";
import { installVersion, SendOnly } from "./update";

const BUTTONS: [id: string, name: string, does: string][] = [
  ["profile", "New fan profile", "Only the new fan curve test."],
  ["rest", "Power at rest", "Finds out where the watts come from when nothing runs."],
  ["heat", "Heat and power", "How warm it gets with little and much to do."],
  ["fan", "Fan", "Every fan speed, up and down, and what the handheld does by itself. It gets loud for a moment."],
  ["graphics", "Graphics", "Draws something heavy on this page."],
];
const NAMES: Record<string, string> = {
  limits: "Power limits",
  rest: "Power at rest", profile: "New fan profile", heat: "Heat", fan: "Fan speeds", graphics: "Graphics", load: "Steady load",
  device: "Its own fan", power: "Power choices", closed: "Page closed", break: "Break",
};

/** The buttons whose run can show what cleaning the fan did. */
const COMPARED = ["all", "left", "heat"];

const CANT: Record<string, string> = {
  battery: "The battery needs at least 20%, or plug in the charger.",
  battery_all: "All tests together need at least 40% battery, or the charger plugged in.",
  game: "Close the game first.",
  busy: "Another test is still finishing. Wait a few seconds and press again.",
};
const ENDED: Record<string, string> = {
  finished: "done",
  cancelled: "stopped",
  hot: "ended, it got too hot",
  game: "ended, a game was started",
  charger: "the charger was plugged in or pulled out",
  interrupted: "ended, Steam or the handheld stopped",
  running: "running",
  not_ready: "skipped, it was too warm",
  error: "skipped, something went wrong",
  stalled: "skipped, the handheld was too busy",
  unreadable: "skipped, a sensor gave nothing",
  slept: "ended, it went to sleep",
  changed: "ended, a setting was changed",
  background: "ended, something else was using power",
  load: "ended, the loads came out too much alike",
  fan: "ended, the fan did not listen",
};

/** GitHub can show the test version before this one for a few minutes. */
const NO_INSTALL = "Decky did not start the installation. Nothing was changed. Press it again.";
const isNewer = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true }) > 0;

const time = (s: number) => (s < 60 ? "less than a minute" : `about ${Math.round(s / 60)} min`);

const SHADER = `precision highp float;
uniform float t; uniform int n;
void main() {
  vec2 p = gl_FragCoord.xy / 256.0 - 1.0; float a = t;
  for (int i = 0; i < 4000; i++) { if (i >= n) break; p = abs(fract(p * 1.3 + sin(a + p.yx)) - 0.5); a += p.x * 0.01; }
  gl_FragColor = vec4(p.x + 0.4, p.y, 0.6 - p.x, 1.0);
}`;
/** Milliseconds a picture may take: the rest of the screen, and Stop, have to go on working. */
const LIGHT_MS = 5, HEAVY_MS = 24;

/** Work for the graphics. It gets harder until a picture takes long enough, and never harder than that. */
function Heavy({ level, drawn }: { level: number; drawn: { current: boolean } }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [no, setNo] = useState(false);
  // The same picture goes on when it gets heavier. A canvas gives its drawing context only once: after it was
  // given back, everything asked of it is null, and that took the whole page down on a real Legion Go.
  const wanted = useRef(level);
  wanted.current = level;
  useEffect(() => {
    try {
      return start();
    } catch (e) {
      console.error("Steamy Power: the graphics test could not draw", e);
      setNo(true);
    }
  }, []);
  const start = () => {
    const gl = canvas.current?.getContext("webgl", { powerPreference: "high-performance" });
    const program = gl?.createProgram();
    if (!gl || !program) return setNo(true);
    for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 a; void main() { gl_Position = vec4(a, 0.0, 1.0); }"], [gl.FRAGMENT_SHADER, SHADER]] as const) {
      const shader = gl.createShader(kind);
      if (!shader) return setNo(true);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return setNo(true);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(program, "a");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    const pixel = new Uint8Array(4);
    let work = 20, frame = 0;
    const draw = (now: number) => {
      if (gl.isContextLost()) {
        drawn.current = false;
        return setNo(true);
      }
      const began = performance.now();
      gl.uniform1f(gl.getUniformLocation(program, "t"), now / 1000);
      gl.uniform1i(gl.getUniformLocation(program, "n"), Math.round(work));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);      // waits until it is really drawn
      const took = performance.now() - began, goal = wanted.current > 1 ? HEAVY_MS : LIGHT_MS;
      work = Math.max(5, Math.min(4000, work * Math.max(0.5, Math.min(1.2, goal / Math.max(1, took)))));
      drawn.current = true;
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      drawn.current = false;
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    };
  };
  return no ? <div className="sl-note">This page can't draw it.</div> : <canvas ref={canvas} width={512} height={512} style={{ width: "100%", height: 120, marginTop: 10, borderRadius: 8 }} />;
}

/** The page closes for one test and comes back after it. */
export function showPage(open: boolean) {
  try {
    if (open) Navigation.OpenQuickAccessMenu(QuickAccessTab.Decky);
    else Navigation.CloseSideMenus();
  } catch (e) {
    console.warn("Steamy Power: the page could not be opened or closed", e);
  }
}

function Running({ lab, drawn }: { lab: Lab; drawn: { current: boolean } }) {
  return (
    <div className="sl-card">
      <div style={{ fontSize: 15, fontWeight: 700 }}>{lab.test ? NAMES[lab.test] : "Cooling down before the next test"}</div>
      <div className="sl-note" style={{ marginTop: 6 }}>
        {lab.part && <div>{`Now: ${lab.part}`}</div>}
        <div>{`${watts(lab.watts)}, ${deg(lab.temp)}C, fan ${lab.rpm ?? "–"} RPM`}</div>
        <div>{`Still ${time(lab.left_s)}. Leave this page open and leave the handheld alone. If the charger is in, leave it in. If it is out, leave it out. Near the end this page closes and opens by itself.`}</div>
        {staysOn() === false && <div style={{ color: "#ffa64d", marginTop: 6 }}>{T.batteryTest.asleep}</div>}
      </div>
      {/* Nothing else here moves: drawing it again and again uses power, and this measures how much. */}
      {lab.moving && (
        <>
          <style>{"@keyframes sl-lab { to { transform: rotate(360deg); } }"}</style>
          <div style={{ width: 40, height: 40, margin: "12px auto 0", borderRadius: "50%", border: "5px solid #ffa64d", borderTopColor: "transparent", animation: "sl-lab 1s linear infinite" }} />
        </>
      )}
      {lab.draw > 0 && (
        <Guard>
          <Heavy level={lab.draw} drawn={drawn} />
        </Guard>
      )}
    </div>
  );
}

const ASKED: [id: "place" | "fan" | "cover", asks: string, choices: [value: string, label: string][]][] = [
  ["place", "Where is it? Best is upright, with nothing in front of the vents.", [["upright", "Upright, vents free"], ["hands", "In my hands"], ["flat", "Lying flat"]]],
  ["fan", "How is the fan?", [["clean", "Recently cleaned"], ["dusty", "Dusty"], ["unknown", "I don't know"]]],
  ["cover", "Is there a case or cover on it?", [["none", "No"], ["case", "Yes"]]],
];

const day = (at: number) => new Date(at * 1000).toLocaleDateString(T.locale, { month: "long", day: "numeric" });

/** What makes the same handheld warmer or cooler. Asked before each run, with the last answers filled in.
    `earlier`: when the last run was that this one can be compared with. `cleaned`: they pressed "I cleaned the fan". */
function Questions({ before, earlier, cleaned, start, back }: { before: LabAnswers | null; earlier: number | null; cleaned: boolean; start: (a: LabAnswers) => void; back: () => void }) {
  const [a, setA] = useState<Partial<LabAnswers> & { room_f: number }>({ room_f: 70, ...before, cleaned: cleaned || undefined });
  const asked = ASKED.filter(([id]) => id !== "fan" || !a.cleaned);
  const all = asked.every(([id]) => a[id]) && (earlier === null || a.cleaned !== undefined);
  const go = () => {
    const { cleaned: yes, ...rest } = a;
    start({ ...rest, ...(yes && { fan: "clean" }), ...(earlier !== null && { cleaned: yes }) } as LabAnswers);
  };
  return (
    <>
      {earlier !== null && (
        <Row>
          <div style={{ fontSize: 14, fontWeight: 600, margin: "10px 0 6px" }}>{`Did you clean the fan since the test on ${day(earlier)}?`}</div>
          <Focusable className="sl-buttons" flow-children="row">
            <Press on={a.cleaned === true} onPress={() => setA((v) => ({ ...v, cleaned: true }))}>Yes</Press>
            <Press on={a.cleaned === false} onPress={() => setA((v) => ({ ...v, cleaned: false }))}>No</Press>
          </Focusable>
          {a.cleaned && <div className="sl-note" style={{ marginTop: 6 }}>For a fair comparison, put it in the same place as last time, in a room about as warm, and with or without the charger like last time.</div>}
        </Row>
      )}
      <Row>
        <SliderField
          label={`Room: ${a.room_f}°F (${Math.round((a.room_f - 32) / 1.8)}°C)`}
          description="The temperature around the handheld."
          value={a.room_f}
          min={50}
          max={100}
          step={1}
          onChange={(room_f) => setA((v) => ({ ...v, room_f }))}
        />
      </Row>
      {asked.map(([id, asks, choices]) => (
        <Row key={id}>
          <div style={{ fontSize: 14, fontWeight: 600, margin: "10px 0 6px" }}>{asks}</div>
          <Focusable className="sl-buttons" flow-children="row">
            {choices.map(([value, label]) => (
              <Press key={value} on={a[id] === value} onPress={() => setA((v) => ({ ...v, [id]: value }))}>{label}</Press>
            ))}
          </Focusable>
        </Row>
      ))}
      <Row>
        <ButtonItem layout="below" disabled={!all} description={all ? "The answers are saved with the results." : "Answer all of them first."} onClick={() => all && go()}>
          Start
        </ButtonItem>
      </Row>
      <Row>
        <ButtonItem layout="below" onClick={back}>Back</ButtonItem>
      </Row>
    </>
  );
}

const cf = (c: number) => `${Math.round(c)}°C (${Math.round(c * 1.8 + 32)}°F)`;
const more = (c: number) => `${Math.round(Math.abs(c))}°C (${Math.round(Math.abs(c) * 1.8)}°F)`;
const rpm = (v: number) => (Math.round(v / 50) * 50).toLocaleString(T.locale);

const UNFAIR: Record<string, string> = {
  room: "The room was much warmer or cooler than the first time.",
  place: "It was held or placed differently.",
  cover: "It had a case on in only one of the two tests.",
  charger: "The charger was plugged in for only one of the two tests.",
  few: "Too few parts of the two tests match.",
};

/** What cleaning changed, in one line, and what that rests on. */
function verdict(c: Cleaned): { tone: "good" | "wait" | "idle"; text: string; detail: string } {
  if (!c.verdict) return { tone: "wait", text: "These two tests can't be compared", detail: `${c.why.map((w) => UNFAIR[w]).join(" ")} Run it again the way you did the first time.` };
  const heat = c.warmer!, fan = c.faster ?? null, h = c.same_heat;
  const quieter = h
    ? ` At ${h.watts} watts it now stays as cool with the fan at ${h.less ? "" : "about "}${rpm(h.now)} RPM${h.less ? " or less" : ""} as it did at ${rpm(h.before)} RPM before.`
    : "";
  const speed = fan === null ? " This handheld does not tell its fan speed, so a faster or slower fan could be part of it."
    : Math.abs(fan) >= 5 ? ` The fan turned about ${Math.abs(fan)}% ${fan < 0 ? "slower" : "faster"}.` : " The fan turned about as fast as before.";
  const cut = c.rows.some((r) => r.cut[0] && !r.cut[1]) ? " Before, it got too hot to finish one of the parts. Now it finished it." : "";
  if (c.verdict === "better") return heat <= -3 || (fan ?? 0) > -10
    ? { tone: "good", text: `Cleaning helped: about ${more(heat)} cooler`, detail: `That is with the same work.${speed}${quieter}${cut}` }
    : { tone: "good", text: `Cleaning helped: the fan runs about ${Math.abs(fan!)}% slower`, detail: "It does the same work and stays at least about as cool as before." };
  if (c.verdict === "worse") return heat >= 3 || (fan ?? 0) < 10
    ? { tone: "wait", text: `It is about ${more(heat)} warmer than before`, detail: `That is with the same work.${speed} Check that nothing covers the vents, and run it again.` }
    : { tone: "wait", text: `The fan runs about ${fan}% faster than before`, detail: "It does the same work and is about as warm. Check that nothing covers the vents, and run it again." };
  if (c.verdict === "same") return { tone: "idle", text: "No clear difference", detail: `The two tests are so close that it could be chance. If the cleaning did something, it is too little to see here.${fan === null ? speed : ""}` };
  return { tone: "idle", text: "Not clear", detail: `It is about ${more(heat)} ${heat < 0 ? "cooler" : "warmer"}, but the fan turned ${Math.abs(fan ?? 0)}% ${(fan ?? 0) < 0 ? "slower" : "faster"}. That alone could explain it.` };
}

/** For somebody with a dusty fan: test, clean, test again, and see what it did. */
function Cleaning({ lab, again, mark }: { lab: Lab; again: () => void; mark: (yes: boolean) => void }) {
  const { earlier, marked, result: c } = lab.cleaned;
  if (earlier === null) return null;
  const warmer = c ? c.room_f[1] - c.room_f[0] : 0;
  return (
    <div className="sl-card" style={{ marginTop: 12 }}>
      <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 6 }}>{c ? "Before and after cleaning" : "Is your fan dusty?"}</div>
      {!c && <div className="sl-note">{`Your test from ${day(earlier)} is saved. If you clean the fan, run everything again afterwards. Then you see here whether the cleaning helped, and by how much.`}</div>}
      {c && (
        <>
          <VerdictBox v={verdict(c)} />
          {c.rows.length > 0 && (
            <div style={{ display: "grid", gridTemplateColumns: "auto auto auto", gap: "4px 10px", fontSize: 12.5, lineHeight: 1.35, marginTop: 10 }}>
              <b />
              <b>{day(c.before)}</b>
              <b>{day(c.after)}</b>
              {c.rows.flatMap((r, i) => [
                <span key={`${i}w`}>{`${r.watts} W${r.fan === null ? "" : `, fan ${r.fan}%`}`}</span>,
                ...([0, 1] as const).map((n) => (
                  <span key={`${i}${n}`}>
                    {r.cut[n] ? "too hot, stopped" : cf(r.temp[n])}
                    {r.rpm[n] !== null && <div style={{ opacity: 0.7 }}>{`${rpm(r.rpm[n]!)} RPM`}</div>}
                  </span>
                )),
              ])}
            </div>
          )}
          {c.verdict && warmer !== 0 && <div className="sl-note" style={{ marginTop: 8 }}>{`The room was ${Math.abs(warmer)}°F ${warmer > 0 ? "warmer" : "cooler"} the second time. The result takes that into account.`}</div>}
          {c.bios && <div className="sl-note" style={{ marginTop: 8 }}>The BIOS was updated in between. That can change the fan too.</div>}
        </>
      )}
      <Focusable className="sl-buttons" flow-children="row">
        <Press onPress={again}>{c ? "I cleaned it again" : "I cleaned it, test again"}</Press>
        {marked !== null && <Press onPress={() => mark(!marked)}>{marked ? "I did not clean it" : "It was already cleaned in the last test"}</Press>}
      </Focusable>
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

const short = (v: number | null, unit = "") => (v == null ? "–" : `${v}${unit}`);

/** All of the last run on one screen. If nothing else works, a photo of it is enough to go on with. */
function Numbers({ n, close }: { n: LabNumbers; close: () => void }) {
  let test = "";
  return (
    <ConfirmModal bAlertDialog strTitle={`${n.version ?? ""}, ${n.at ? new Date(n.at * 1000).toLocaleString(T.locale) : ""}`} strOKButtonText={T.close} onOK={close} onCancel={close}>
      <div style={{ columnCount: 3, columnGap: 16, fontSize: 10.5, lineHeight: 1.25, whiteSpace: "nowrap" }}>
        <div>part: chip W, °C, RPM, battery W</div>
        {n.rows.map(([t, part, w, c, rpm, b], i) => {
          const head = t !== test;
          test = t;
          return (
            <div key={i}>
              {head && <b>{NAMES[t] ?? t}</b>}
              <div>{`${part}: ${short(w)}, ${short(c, "°")}, ${short(rpm)}, ${short(b)}`}</div>
            </div>
          );
        })}
        {n.profile.length > 0 && <b>Fan profile found</b>}
        {n.profile.map((p, i) => (
          <div key={i}>{`${p.watts} W, ${p.temp}°, ${p.fan}%`}</div>
        ))}
      </div>
    </ConfirmModal>
  );
}

const THANKED = "steamy-test-thanks";

/** Once, when somebody opens a test version for the first time. */
function Thanks({ close }: { close: () => void }) {
  return (
    <ConfirmModal bAlertDialog strTitle="Thank you for helping!" strOKButtonText="Let's go" onOK={close} onCancel={close}>
      <div className="sl sl-scroll" style={{ fontSize: 15, lineHeight: 1.5 }}>
        <Styles />
        <p style={{ marginTop: 0 }}>I started this for my kids, and it has turned into something much bigger. I love how much support this project is getting. I only own a Legion Go, but I want Steamy to work just as well on your handheld. That is where you come in.</p>
        <p><b>Please press Run everything.</b> That helps the most. It takes 20 to 35 minutes, and you leave the handheld alone while it runs. Then press Send report.</p>
        <p>When you are done, press <b>Back to the normal version</b>. Your own settings come back too.</p>
        <p><b>Is your fan dusty?</b> Then this is for you too. Run everything once, clean the fan, and run everything again. Steamy shows you what the cleaning changed: how much cooler it stays, or how much slower the fan can run.</p>
        <p style={{ marginBottom: 0 }}>Bryan</p>
      </div>
    </ConfirmModal>
  );
}

export function openThanks() {
  const modal: { Close: () => void } = showModal(<Thanks close={() => modal.Close()} />, window, { strTitle: "Thank you" });
}

async function openNumbers() {
  const n = await api.labNumbers();
  const modal: { Close: () => void } = showModal(<Numbers n={n} close={() => modal.Close()} />, window, { strTitle: "Numbers" });
}

export function TestPage({ state, act }: { state: State; act: Act }) {
  const [lab, setLab] = useState<Lab | null>(null);
  const [newer, setNewer] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [moving, setMoving] = useState<["test" | "stable", string] | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [cleaned, setCleaned] = useState(false);
  const here = useRef(true);
  const drawn = useRef(false);
  const look = () => api.labState(drawn.current).then((v) => here.current && setLab(v), () => undefined);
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
  // Not on top of the welcome window, and not for somebody who can't use the page because of Kid Mode.
  const thank = !state.welcome && !state.kid.locked;
  useEffect(() => {
    if (!thank || localStorage.getItem(THANKED)) return;
    localStorage.setItem(THANKED, "1");
    openThanks();
  }, [thank]);
  const run = async (which: string, answers: LabAnswers) => {
    setNote(null);
    setAsking(null);
    const said = await api.runTests(which, answers).catch(() => "failed");
    if (said !== "started") setNote(said === false ? LOCKED : CANT[said] ?? "It could not start. Press again.");
    await look();
  };
  const ask = (which: string, after = false) => {
    setNote(null);
    setCleaned(after);
    setAsking(which);
  };
  // Said right under the button, because the top of the page can be out of sight.
  const install = async (which: "test" | "stable") => {
    if (busy) return;
    setBusy(true);
    setMoving([which, "Downloading and checking..."]);
    const problem = await installVersion(which).catch(() => NO_INSTALL);
    if (!here.current) return;
    setBusy(false);
    setMoving(problem === null ? null : [which, problem]);
  };
  // Asks GitHub at every press, so it never gets an older one than there is.
  const check = async () => {
    if (busy) return;
    setBusy(true);
    setMoving(["test", "Looking for a newer test version..."]);
    const t: Awaited<ReturnType<typeof api.checkTestVersion>> = await api.checkTestVersion().catch(() => ({ error: "offline" }));
    if (!here.current) return;
    setBusy(false);
    if (t.error !== undefined) return setMoving(["test", why(t.error)]);
    if (!isNewer(t.version, state.version)) {
      setNewer(null);
      return setMoving(["test", `You have the newest one, ${state.version}.`]);
    }
    setNewer(t.version);
    await install("test");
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
              <Running lab={lab} drawn={drawn} />
            </Row>
            {button("stop", "Stop", () => void api.stopTests().then(look, look))}
            <Row>
              <Guard>
                <Done lab={lab} />
              </Guard>
            </Row>
          </>
        ) : asking ? (
          <>
          {asking === "short" && lab.charger && <Note warn>The charger is in. Pull it out before you press Start.</Note>}
          <Questions before={lab.answers} earlier={COMPARED.includes(asking) ? lab.cleaned.earlier : null} cleaned={cleaned} start={(answers) => void run(asking, answers)} back={() => setAsking(null)} />
          </>
        ) : (
          <>
            {note && <Note warn>{note}</Note>}
            {button("newer", "Check for updates", () => void check(), moving?.[0] === "test" ? moving[1] : newer ? `Test version ${newer} is out. Press to get it.` : "Gets the newest test version, if there is a newer one.")}
            {/* Somebody who comes back after half an hour should not have to look for it. */}
            {lab.numbers > 0 && (
              <Row>
                <Guard instead={<SendOnly />}>
                  <Report />
                </Guard>
              </Row>
            )}
            {lab.left > 0 && button("left", `Go on where it stopped (${lab.left} left)`, () => ask("left"), "Everything before that is saved.")}
            {lab.minutes.short && lab.numbers > 0 && button("short", "Short extra run", () => ask("short"), `About ${lab.minutes.short} minutes, after Run everything. Pull the charger out first. It checks whether the power choices really hold their watts, and does the graphics again.`)}
            {button("all", "Run everything", () => ask("all"), `About ${lab.minutes.all} minutes. This is the one that helps the most. Close your game first. The battery should be at 40% or more.`)}
            {lab.charger && <Note>Best is without the charger, because then the battery measures the power too. If the battery is low, leave it in.</Note>}
            {BUTTONS.filter(([id]) => lab.minutes[id]).map(([id, name, does]) => button(id, name, () => ask(id), `${does} About ${lab.minutes[id]} min.`))}
            <Row>
              <Guard>
                <Done lab={lab} />
              </Guard>
            </Row>
            <Row>
              <Guard>
                <Cleaning lab={lab} again={() => ask("all", true)} mark={(yes) => void api.markCleaned(yes).then(look, look)} />
              </Guard>
            </Row>
            {lab.numbers === 0 && (
              <Row>
                <Guard instead={<SendOnly />}>
                  <Report />
                </Guard>
              </Row>
            )}
            {button("thanks", "What is this?", () => openThanks())}
            {lab.numbers > 0 && button("numbers", "Show the numbers", () => void openNumbers(), "All on one screen, for a photo.")}
            {button("back", "Back to the normal version", () => void install("stable"), moving?.[0] === "stable" ? moving[1] : "Your own settings come back too. Send the report first.")}
          </>
        )}
      </PanelSection>
    </div>
  );
}
