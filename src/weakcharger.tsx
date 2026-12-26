// The window that comes when a charger gives too little to play and charge. It stops no game.
import { ConfirmModal, showModal } from "@decky/ui";
import { useEffect, useState } from "react";
import { FaPlug } from "react-icons/fa";
import { api, type ChargerNotice } from "./api";
import { OPAQUE, useOverGame } from "./lowbattery";
import { chargerSays, chargeVerdict, exactly } from "./say";
import { T } from "./strings";

const B = T.battery;
const WAIT_MS = 1500; // a button pressed for the game must not answer this

const CSS = `
.wc { color: #fff; text-align: center; }
.wc-icon { color: #ffa64d; font-size: 34px; }
.wc-head { font-size: 26px; font-weight: 700; margin: 4px 0 6px; }
.wc-text { font-size: 17px; line-height: 1.4; }
.wc-facts { display: grid; grid-template-columns: auto auto; justify-content: center; gap: 6px 24px; margin: 14px 0; font-size: 17px; }
.wc-facts > :nth-child(odd) { text-align: left; color: rgba(255,255,255,.7); }
.wc-facts > :nth-child(even) { text-align: right; font-weight: 700; font-variant-numeric: tabular-nums; }
.wc-dim { font-size: 15px; margin-top: 10px; color: rgba(255,255,255,.7); }
`;

let open: (() => void) | null = null;

function Window({ notice, closeModal }: { notice: ChargerNotice; closeModal?: () => void }) {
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
  const { offer, watts: flow } = notice;
  const v = chargeVerdict(notice);
  const ease = () => {
    if (!ready) return;
    api.ease().catch((e) => console.error("Steamy Power: fewer watts did not work", e));
    close();
  };
  const leave = () => ready && close();
  return (
    <ConfirmModal
      strTitle=""
      bAlertDialog={!offer}
      bDisableBackgroundDismiss
      strOKButtonText={offer ? B.ease(T.modes.names[offer.name], `${offer.watts}\u00a0W`) : B.easeOk}
      strCancelButtonText={B.easeKeep}
      onOK={offer ? ease : leave}
      onCancel={leave}
      closeModal={() => undefined}
    >
      <div className="wc">
        <style>{CSS}</style>
        <div className="wc-icon"><FaPlug /></div>
        <div className="wc-head">{v?.text}</div>
        <div className="wc-text">{v?.detail}</div>
        <div className="wc-facts">
          <span>{B.charger}</span>
          <span>{chargerSays(notice)}</span>
          {flow != null && (
            <>
              <span>{flow < 0 ? B.comesOut : B.goesIn}</span>
              <span>{exactly(Math.abs(flow))}</span>
            </>
          )}
          <span>{B.level}</span>
          <span>{notice.percent ?? "?"}%</span>
        </div>
        {offer && <div className="wc-dim">{offer.charges ? B.easeCharges : B.easeLasts}</div>}
      </div>
    </ConfirmModal>
  );
}

export function openCharger(notice: ChargerNotice) {
  open?.();
  const modal = showModal(<Window notice={notice} />, undefined, { strTitle: B.charger });
  open = () => modal.Close();
}

export const closeCharger = () => open?.();
