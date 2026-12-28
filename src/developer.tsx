// The developer page: get a version that is still being tried out, and go back to the normal one.
// Five presses on the version under "About this app" open it. Only in English, because nobody
// comes here by accident.
import { ConfirmModal, Focusable, showModal } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { FaChevronRight, FaFlask } from "react-icons/fa";
import { api, type State } from "./api";
import { T } from "./strings";
import { Styles } from "./styles";
import { Press, Row, VerdictBox } from "./ui";
import { explain, installVersion } from "./update";

type Test = Awaited<ReturnType<typeof api.checkTestVersion>>;

const LOCKED = "Kid Mode is on. Enter the PIN at the top first.";
const why = (error: string) => (error === "not_found" ? "There is no test version right now." : error === "locked" ? LOCKED : explain(error));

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
  const install = async (which: "test" | "stable") => {
    if (busy) return;
    setBusy(true);
    setNote("Downloading and checking...");
    const problem = await installVersion(which).catch(() => T.update.failed);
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
            state.is_test
              ? { tone: "wait", text: `You are on test version ${state.version}`, detail: "It is unfinished and may do strange things. Go back to the normal version before somebody else uses this handheld." }
              : { tone: "good", text: `You are on the normal version, ${state.version}`, detail: "Test versions are unfinished. Your settings are kept, and come back when you go back." }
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
          {fresh ? <Press onPress={() => void install("test")}>Install the test version</Press> : <Press onPress={look}>Look again</Press>}
          {state.is_test && <Press onPress={() => void install("stable")}>Back to the normal version</Press>}
        </Focusable>
        {!state.is_test && (
          <Focusable className="sl-buttons" flow-children="row">
            <Press onPress={off}>Turn developer mode off</Press>
          </Focusable>
        )}
      </div>
    </ConfirmModal>
  );
}

export function openDeveloper(state: State) {
  const modal: { Close: () => void } = showModal(<DeveloperWindow state={state} close={() => modal.Close()} />, window, { strTitle: "Developer mode" });
}

/** At the top of the panel. A test version always says that it is one. */
export function DeveloperRow({ state }: { state: State }) {
  if (!state.developer && !state.is_test) return null;
  const open = () => openDeveloper(state);
  return (
    <Row>
      <Focusable
        className={`sl-sec-head sl-sec${state.kid.locked ? " sl-locked" : ""}`}
        style={state.is_test ? { background: "rgba(255,166,77,.18)", borderColor: "#ffa64d" } : undefined}
        onActivate={open}
        onClick={open}
      >
        <span className="sl-sec-title">
          <FaFlask color={state.is_test ? "#ffa64d" : undefined} />
          <span>
            {state.is_test ? "Test version" : "Developer mode"}
            <small className="sl-sister">{state.is_test ? `${state.version}. Press to go back` : "Try unfinished versions"}</small>
          </span>
        </span>
        <FaChevronRight size={11} />
      </Focusable>
    </Row>
  );
}
