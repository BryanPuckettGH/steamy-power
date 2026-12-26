// The warning in the middle of the screen when the battery is about to run out. While it is open
// it tells the backend so every two seconds: only that keeps the game waiting and the lights red.
import { ConfirmModal, findModuleChild, showModal } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { FaBolt } from "react-icons/fa";
import { api } from "./api";
import { T } from "./strings";

const L = T.lowBattery;
const BEAT_MS = 2000;
const WAIT_S = 3; // somebody hammering a button in a game must not close this without seeing it

/** Steam's own way to lay its screen over a running game, as for the keyboard. 3: nothing of the
 * game shows through. Other apps for alarms find it in the same way. */
export const OPAQUE = 3;
type Lay = (how: number) => void;
const layOverGame: Lay | undefined = findModuleChild((m: Record<string, unknown>) => {
  if (typeof m !== "object") return undefined;
  for (const name in m) {
    const text = typeof m[name] === "function" ? String(m[name]) : "";
    if (
      ["Add", "Change", "Remove"].every((what) => text.includes(`${what}MinimumCompositionStateRequest`)) &&
      !text.includes("m_mapCompositionStateRequests")
    )
      return m[name];
  }
  return undefined;
});
/** Without it the window could lie behind the game, where nobody sees it. So then no game is stopped. */
export const useOverGame: Lay = layOverGame ?? (() => undefined);
export const canCover = !!layOverGame;

const CSS = `
@keyframes lb-pulse { 0%, 100% { opacity: 1; } 50% { opacity: .45; } }
.lb { color: #fff; text-align: center; padding: 4px 0 8px; }
.lb-percent { display: inline-flex; align-items: center; gap: 14px; font-size: 72px; font-weight: 800; line-height: 1.1; font-variant-numeric: tabular-nums; color: #ff4d4d; animation: lb-pulse 1.6s ease-in-out infinite; }
.lb-percent.ok { color: #59d98c; animation: none; }
.lb-battery { position: relative; width: 74px; height: 38px; border: 4px solid currentColor; border-radius: 9px; padding: 4px; box-sizing: border-box; }
.lb-battery::after { content: ""; position: absolute; right: -11px; top: 8px; width: 6px; height: 14px; border-radius: 0 4px 4px 0; background: currentColor; }
.lb-battery > div { height: 100%; min-width: 6px; border-radius: 2px; background: currentColor; }
.lb-head { font-size: 26px; font-weight: 700; margin: 8px 0 6px; }
.lb-text { font-size: 18px; line-height: 1.4; }
.lb-dim { font-size: 15px; margin-top: 8px; color: rgba(255,255,255,.7); }
`;

let open: { number: number; close: () => void } | null = null;

function Warning({ first, closeModal, close }: { first: number | null; closeModal?: () => void; close: () => void }) {
  useOverGame(OPAQUE);
  const [now, setNow] = useState<{ percent: number | null; plugged: boolean; weak?: boolean; paused: boolean }>({ percent: first, plugged: false, paused: false });
  const [wait, setWait] = useState(WAIT_S);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    const beat = async () => {
      if (!open) return;
      try {
        const said = await api.warningBeat(open.number, canCover);
        if (said && alive.current) setNow(said);
      } catch (e) {
        console.error("Steamy Power: the battery warning is not heard", e);
      }
    };
    void beat();
    const beats = setInterval(beat, BEAT_MS);
    const seconds = setInterval(() => setWait((s) => Math.max(0, s - 1)), 1000);
    return () => {
      alive.current = false;
      clearInterval(beats);
      clearInterval(seconds);
      // However it was closed, the game goes on.
      const number = open?.number;
      open = null;
      if (number !== undefined) api.warningRead(number).catch((e) => console.error("Steamy Power: warning not closed", e));
    };
  }, []);
  const leave = () => {
    if (!wait) (closeModal ?? close)();
  };
  const { percent, plugged, weak, paused } = now;
  return (
    <ConfirmModal
      strTitle=""
      bAlertDialog
      bDisableBackgroundDismiss
      bHideCloseIcon
      strOKButtonText={wait ? L.wait(wait) : paused ? L.goOn : L.ok}
      onOK={leave}
      onCancel={leave}
      closeModal={() => undefined}
    >
      <div className="lb">
        <style>{CSS}</style>
        <div className={plugged ? "lb-percent ok" : "lb-percent"}>
          {plugged ? <FaBolt size={44} /> : <div className="lb-battery"><div style={{ width: `${Math.min(100, percent ?? 0)}%` }} /></div>}
          {percent ?? "?"}%
        </div>
        <div className="lb-head">{plugged ? L.charging : L.title}</div>
        <div className="lb-text">{plugged ? L.chargingText : weak ? L.weakText : L.text}</div>
        {paused && <div className="lb-dim">{L.paused}</div>}
      </div>
    </ConfirmModal>
  );
}

/** The backend asks for it, and again every ten seconds until it hears that it is open. */
export function openWarning(percent: number | null, number: number) {
  if (open) {
    open.number = number;
    return;
  }
  const mine: { number: number; close: () => void } = { number, close: () => modal.Close() };
  open = mine;
  const modal = showModal(<Warning first={percent} close={mine.close} />, undefined, { strTitle: L.title });
}

export const closeWarning = () => open?.close();
