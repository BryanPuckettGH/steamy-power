// The developer page: get a version that is still being tried out, and go back to the normal one.
// Five presses on the version under "About this app" open it. Only in English, because nobody
// comes here by accident.
import { ConfirmModal, Focusable, showModal, TextField } from "@decky/ui";
import { Component, useEffect, useRef, useState, type ReactNode } from "react";
import { FaChevronRight, FaFlask } from "react-icons/fa";
import { api, type Results, type State } from "./api";
import { T } from "./strings";
import { Styles } from "./styles";
import { Press, Row, VerdictBox } from "./ui";
import { explain, installVersion } from "./update";

type Test = Awaited<ReturnType<typeof api.checkTestVersion>>;

export const LOCKED = "Kid Mode is on. Enter the PIN at the top first.";
export const why = (error: string) => (error === "not_found" ? "There is no test version right now." : error === "locked" ? LOCKED : explain(error));

const NOT_SENT: Record<string, string> = {
  not_set_up: "Sending is not set up yet in this test version.",
  offline: "GitHub could not be reached. Check the Wi-Fi and press Send report again.",
  no_code: "GitHub gave no code. Press Send report again.",
  too_late: "The code was not typed in time. Press Send report for a new one.",
  refused: "It was refused on GitHub's page.",
  sign_in: "GitHub asks who you are again. Press Send report for a new code.",
  slow_down: "The mailbox is busy. Wait a minute and press Send report again.",
  full: "The mailbox is full right now. Your report stays here, please try again another day.",
  no_access: "This account may not write to the private results. Is it the right one?",
};

/** A mistake in one part of the page must not take the rest with it, above all not Send report and Stop. */
export class Guard extends Component<{ children: ReactNode; instead?: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError() {
    return { broken: true };
  }
  componentDidCatch(e: unknown) {
    console.error("Steamy Power: a part of the test page could not be shown", e);
  }
  render() {
    return this.state.broken ? this.props.instead ?? null : this.props.children;
  }
}

async function openReport() {
  const text = await api.labReport();
  const modal: { Close: () => void } = showModal(
    <ConfirmModal bAlertDialog strTitle="Not sent yet: this is what Send report would send" strOKButtonText={T.close} onOK={() => modal.Close()} onCancel={() => modal.Close()}>
      <div className="sl sl-scroll">
        <Styles />
        <div className="sl-note">Looking at it sends nothing. To send it, close this and press Send report. Of the long lists, only the beginning is shown.</div>
        {/* In pieces, so that the stick can scroll through it. */}
        {text.split("\n").reduce<string[][]>((all, line, i) => (i % 12 ? all[all.length - 1].push(line) : all.push([line]), all), []).map((lines, i) => (
          <Focusable key={i} onActivate={() => undefined}>
            <pre style={{ margin: 0, fontSize: 11, lineHeight: 1.35, whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{lines.join("\n")}</pre>
          </Focusable>
        ))}
      </div>
    </ConfirmModal>,
    window,
    { strTitle: "Report" },
  );
}

/** The tests that wait, and the two ways to send them. */
export function Report() {
  const [r, setR] = useState<Results | null>(null);
  const [noWifi, setNoWifi] = useState(false);
  const [note, setNote] = useState("");
  useEffect(() => {
    let here = true;
    const look = () => void api.resultsState().then((v) => here && setR(v), () => undefined);
    look();
    const timer = setInterval(look, 1000);
    return () => {
      here = false;
      clearInterval(timer);
    };
  }, []);
  if (!r) return null;
  const { run } = r;
  return (
    <div className="sl-card" style={{ marginTop: 12 }}>
      <div style={{ fontSize: 15, fontWeight: 700 }}>
        {r.recording ? "Recording the test" : !run ? "No test to send yet" : !r.unsent ? "Sent. Your report has arrived, thank you!" : r.unsent === 1 ? "1 report is ready to send" : `${r.unsent} reports are ready to send`}
      </div>
      {run && !r.recording && <div className="sl-note" style={{ marginTop: 6 }}>{`Last test: ${new Date(run.at * 1000).toLocaleString(T.locale, { month: "long", day: "numeric", hour: "numeric", minute: "2-digit" })}.`}</div>}
      {r.code ? (
        <div style={{ marginTop: 10, fontSize: 14, lineHeight: 1.5 }}>
          On your phone, open <b>github.com/login/device</b> and type this code:
          <div style={{ fontSize: 30, fontWeight: 800, letterSpacing: ".08em", margin: "6px 0" }}>{r.code}</div>
          The report goes out by itself after that. You only do this once.
        </div>
      ) : (
        <div className="sl-note" style={{ marginTop: 6 }}>
          It holds the watts, heat, fan, load and battery for each second, the busiest programs, and details about the device: model, BIOS, power limits, fan chip, battery health and Steamy's settings. No serial numbers, no account and no games. After a cleaning it also holds the comparison with the test before. It goes to a private mailbox that only I can read, and only when you press the button. - Bryan
        </div>
      )}
      {r.error && <div className="sl-note" style={{ marginTop: 8, color: "#ffa64d" }}>{NOT_SENT[r.error] ?? "It could not be sent. Press Send report again."}</div>}
      {noWifi && !r.phone && <div className="sl-note" style={{ marginTop: 8, color: "#ffa64d" }}>That did not work. Check the Wi-Fi.</div>}
      {r.phone && (
        <div style={{ marginTop: 10, fontSize: 14, lineHeight: 1.5 }}>
          If sending does not work: on a phone in the same Wi-Fi, open this address in the browser and keep the file. Then mail it to <b>{T.credit.mail}</b>.
          <div style={{ fontSize: 20, fontWeight: 800, margin: "6px 0", wordBreak: "break-all" }}>{`http://${r.phone}`}</div>
          {r.fetched ? "The phone has it." : "It works for 15 minutes."}
        </div>
      )}
      {r.unsent > 0 && !r.recording && !r.code && !r.busy && (
        <div style={{ marginTop: 10 }}>
          {/* Decky looks for it in Steam's own code, and a new Steam can hide it. */}
          {TextField && <TextField label="What does not work well, or why did you want to help? (optional)" value={note} onChange={(e) => setNote(e.target.value.slice(0, 1000))} />}
          <div className="sl-note">Please leave out names and other personal details.</div>
        </div>
      )}
      <Focusable className="sl-buttons" flow-children="row">
        {r.unsent > 0 && !r.recording && !r.code && <Press onPress={() => void api.sendResults(note).then((ok) => ok && setNote(""))}>{r.busy ? "Sending..." : "Send report"}</Press>}
        {r.unsent > 0 && !r.recording && !r.code && <Press onPress={() => void openReport()}>See what is sent</Press>}
        {run && !r.recording && !r.code && <Press on={!!r.phone} onPress={() => void api.handOut(!r.phone).then((ok) => setNoWifi(ok === false), () => setNoWifi(true))}>{r.phone ? "Stop sharing" : "Get it on my phone"}</Press>}
        {(r.signed_in || r.code) && <Press onPress={() => void api.forgetSender()}>{r.code ? "Cancel" : "Sign out of GitHub"}</Press>}
      </Focusable>
    </div>
  );
}

/** Steam hands `closeModal` to whatever is shown in a pop-up; `close` is ours, in case it does not. */
function DeveloperWindow({ state, closeModal, close }: { state: State; closeModal?: () => void; close: () => void }) {
  const [test, setTest] = useState<Test | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const here = useRef(true);
  const leave = closeModal ?? close;
  const look = () => {
    setTest(null);
    void api.checkTestVersion().catch((): Test => ({ error: "offline" })).then((t) => here.current && setTest(t));
  };
  useEffect(() => {
    look();
    return () => void (here.current = false);
  }, []);
  const install = async () => {
    if (busy) return;
    setBusy(true);
    setNote("Downloading and checking...");
    const problem = await installVersion("test").catch(() => T.update.failed);
    if (!here.current) return;
    setBusy(false);
    setNote(problem === null ? null : why(problem));
    if (problem === null) leave();      // Decky's own window takes over
  };
  const off = () => void api.setSetting("developer", false, state.source.shown).then(leave, leave);
  const found = test && test.error === undefined ? test : null;
  const fresh = found && found.version !== state.version;
  return (
    <ConfirmModal bAlertDialog strTitle="Developer mode" strOKButtonText={T.close} onOK={leave} onCancel={leave} closeModal={() => undefined}>
      <div className="sl sl-scroll">
        <Styles />
        <VerdictBox
          v={
            { tone: "good", text: `You are on the normal version, ${state.version}`, detail: "Test versions are unfinished. Your settings are kept, and come back when you go back." }
          }
        />
        <div className="sl-card" style={{ marginTop: 12 }}>
          <div style={{ fontSize: 15, fontWeight: 700 }}>
            {!test ? "Looking for a test version..." : !found ? why(test.error!) : fresh ? `Test version ${found.version} is ready` : "You have the newest test version"}
          </div>
          {found?.about.map((line) => (
            <div key={line} className="sl-note" style={{ marginTop: 6 }}>{line}</div>
          ))}
        </div>
        {note && <div className="sl-note" style={{ marginTop: 10, color: "#ffa64d" }}>{note}</div>}
        <Focusable className="sl-buttons" flow-children="row">
          {fresh ? <Press onPress={() => void install()}>Install the test version</Press> : <Press onPress={look}>Look again</Press>}
        </Focusable>
        <Focusable className="sl-buttons" flow-children="row">
          <Press onPress={off}>Turn developer mode off</Press>
        </Focusable>
      </div>
    </ConfirmModal>
  );
}

export function openDeveloper(state: State) {
  const modal: { Close: () => void } = showModal(<DeveloperWindow state={state} close={() => modal.Close()} />, window, { strTitle: "Developer mode" });
}

/** At the top of the panel. A test version has a page of its own instead, see lab.tsx. */
export function DeveloperRow({ state }: { state: State }) {
  if (!state.developer) return null;
  const open = () => openDeveloper(state);
  return (
    <Row>
      <Focusable className={`sl-sec-head sl-sec${state.kid.locked ? " sl-locked" : ""}`} onActivate={open} onClick={open}>
        <span className="sl-sec-title">
          <FaFlask />
          <span>
            Developer mode
            <small className="sl-sister">Try unfinished versions</small>
          </span>
        </span>
        <FaChevronRight size={11} />
      </Focusable>
    </Row>
  );
}
