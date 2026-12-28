import { ConfirmModal, Focusable, Navigation, showModal } from "@decky/ui";
import { useRef, type ReactNode } from "react";
import { FaBolt, FaFan, FaGithub, FaLifeRing } from "react-icons/fa";
import { GlowyLogo, RemappyLogo, SteamyLogo } from "./logo";
import { CoffeeCard } from "./coffee";
import { api, type Other, type State } from "./api";
import { openDeveloper } from "./developer";
import { aboutDevice, aboutPoints, otherDoes } from "./say";
import { T } from "./strings";
import { Styles } from "./styles";
import { others, useOther } from "./update";

const A = T.about;
const PRESSES = 5;      // on the version, to open the developer page
const LOGOS: Record<Other, ReactNode> = { glowy: <GlowyLogo size={36} />, remappy: <RemappyLogo size={36} /> };
const ICONS: ReactNode[] = [<FaFan />, <FaBolt />, <FaLifeRing />];

/** Closes whatever is open and shows the page in Steam's browser. */
export function openWeb(address: string) {
  Navigation.CloseSideMenus?.();
  Navigation.NavigateToExternalWeb(`https://${address}`);
}

/** Our other apps: get them, or open them. */
export const OtherApps = ({ state, before }: { state: State; before?: () => void }) => (
  <>
    {others(state).map((o) => (
      <OtherApp key={o} which={o} state={state} before={before} />
    ))}
  </>
);

function OtherApp({ which, state, before }: { which: Other; state: State; before?: () => void }) {
  const { press, label, note } = useOther(which, state.others[which], before);
  return (
    <>
      <Focusable className="sl-sec-head sl-sec" onActivate={press} onClick={press}>
        <span className="sl-sec-title">
          {LOGOS[which]}
          <span>
            {T.others.names[which]}
            <small className="sl-sister">{otherDoes(state, which)}</small>
          </span>
        </span>
        <span className="sl-chip" style={{ flex: "none" }}>{label}</span>
      </Focusable>
      {note && <div className="sl-note" style={{ padding: "6px 0" }}>{note}</div>}
    </>
  );
}

/** Steam hands `closeModal` to whatever is shown in a pop-up; `close` is ours, in case it does not. */
function AboutModal({ state, closeModal, close }: { state: State; closeModal?: () => void; close: () => void }) {
  const leave = closeModal ?? close;
  // Not a secret, only out of the way: the page behind it is for trying unfinished versions.
  const pressed = useRef(0);
  const press = () => {
    if (++pressed.current < PRESSES || state.kid.locked) return;
    pressed.current = 0;
    void api.setSetting("developer", true, state.source.shown).then((ok) => {
      if (ok === false) return;
      leave();
      openDeveloper({ ...state, developer: true });
    }, () => undefined);
  };
  const visit = () => {
    leave();
    openWeb(T.credit.link);
  };
  return (
    <ConfirmModal bAlertDialog strTitle="" strOKButtonText={T.close} onOK={leave} onCancel={leave} closeModal={() => undefined}>
      <div className="sl sl-scroll">
        <Styles />
        <div className="sl-about-top">
          <SteamyLogo size={84} />
          <div>
            <div className="sl-about-name">{T.name}</div>
            <Focusable className="sl-chip" style={{ display: "inline-block" }} noFocusRing={false} onActivate={press} onClick={press}>{A.version(state.version)}</Focusable>{" "}<span className="sl-chip">{aboutDevice(state)}</span>
            <div className="sl-note" style={{ marginTop: 6 }}>{A.what}</div>
          </div>
        </div>
        <div className="sl-about-list">
          {aboutPoints(state).map(([title, text], i) => (
            <div key={title} className="sl-about-point">
              <span>{ICONS[i]}</span>
              <div>
                {title}
                <small>{text}</small>
              </div>
            </div>
          ))}
        </div>
        <div className="sl-metric-label">{A.sister}</div>
        <OtherApps state={state} before={leave} />
        <div className="sl-note" style={{ margin: "10px 0" }}>
          <div>{A.contact} <b style={{ color: "#fff" }}>{T.credit.mail}</b></div>
          <div style={{ marginTop: 8 }}>{A.count}</div>
          <div style={{ marginTop: 8 }}>{A.diagnostic}</div>
          {state.is_test && <div style={{ marginTop: 8 }}>This is a test version. When you press Send report, and only then, it also sends the recording of your tests, your answers and what you wrote, to a private mailbox that only I can read.</div>}
        </div>
        <CoffeeCard wide before={leave} />
        <Focusable className="sl-credit sl-credit-card" onActivate={visit} onClick={visit}>
          <FaGithub size={22} />
          <div>
            {T.credit.by}
            <small>{T.credit.link}</small>
          </div>
        </Focusable>
        <div className="sl-note" style={{ textAlign: "center", marginTop: 10 }}>
          {A.translated && <div style={{ marginBottom: 6 }}>{A.translated}</div>}
          {A.thanks}
        </div>
      </div>
    </ConfirmModal>
  );
}

export function openAbout(state: State) {
  const modal: { Close: () => void } = showModal(<AboutModal state={state} close={() => modal.Close()} />, window, {
    strTitle: A.title,
  });
}
