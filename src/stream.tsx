// The window that comes when a stream starts. It stops nothing, and "no" changes nothing.
import { ConfirmModal, showModal } from "@decky/ui";
import { useEffect, useState } from "react";
import { FaWifi } from "react-icons/fa";
import { api, type StreamOffer } from "./api";
import { OPAQUE, useOverGame } from "./lowbattery";
import { streamSwitch } from "./say";
import { T } from "./strings";

const WAIT_MS = 1500; // a button pressed for the game must not answer this

const CSS = `
.st { color: #fff; text-align: center; }
.st-icon { color: #4c8dff; font-size: 34px; }
.st-head { font-size: 26px; font-weight: 700; margin: 4px 0 6px; }
.st-text { font-size: 17px; line-height: 1.4; }
.st-dim { font-size: 15px; margin-top: 10px; color: rgba(255,255,255,.7); }
`;

let open: (() => void) | null = null;

function Window({ offer, closeModal }: { offer: StreamOffer; closeModal?: () => void }) {
  useOverGame(OPAQUE);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setReady(true), WAIT_MS);
    return () => {
      clearTimeout(t);
      open = null;
    };
  }, []);
  const close = closeModal ?? (() => open?.());
  const ease = () => {
    if (!ready) return;
    api.easeStream().catch((e) => console.error("Steamy Power: fewer watts did not work", e));
    close();
  };
  const leave = () => ready && close();
  return (
    <ConfirmModal
      strTitle=""
      bDisableBackgroundDismiss
      strOKButtonText={streamSwitch(offer)}
      strCancelButtonText={T.battery.easeKeep}
      onOK={ease}
      onCancel={leave}
      closeModal={() => undefined}
    >
      <div className="st">
        <style>{CSS}</style>
        <div className="st-icon"><FaWifi /></div>
        <div className="st-head">{T.stream.title}</div>
        <div className="st-text">{T.stream.text}</div>
        <div className="st-dim">{T.stream.back}</div>
      </div>
    </ConfirmModal>
  );
}

export function openStream(offer: StreamOffer) {
  open?.();
  const modal = showModal(<Window offer={offer} />, undefined, { strTitle: T.stream.title });
  open = () => modal.Close();
}

export const closeStream = () => open?.();
