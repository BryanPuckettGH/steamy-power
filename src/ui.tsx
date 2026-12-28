// Small shared pieces. Section and the metric tiles are derived from Legion of
// Fans, Copyright (c) 2026 marcodifatta, BSD-3-Clause.
import { Focusable, PanelSectionRow, SliderField, ToggleField } from "@decky/ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { FaCheck, FaCheckCircle, FaChevronDown, FaChevronRight, FaCircleNotch, FaFan, FaRegCircle } from "react-icons/fa";
import { HOT, OK, WARM } from "./charts";
import type { State } from "./api";
import { exactly, type Verdict } from "./say";
import { ACCENT, TEXT_DIM } from "./styles";

export const deg = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v)}°`);
export const watts = (v: number | null | undefined) => (v == null ? "–" : exactly(v));

/** Whether the time until it is empty can be worked out: right after a change it takes some seconds. */
export const runsDown = ({ battery_w: w, battery_wh: held }: State["sensors"]) => held != null && w != null && w < 0;

export type Act = (p: Promise<unknown>) => Promise<void>;

const TONES = { good: OK, wait: WARM, bad: HOT, idle: TEXT_DIM };

export function VerdictBox({ v }: { v: Verdict }) {
  const color = TONES[v.tone];
  const tint = v.tone === "idle" ? "rgba(255,255,255,0.05)" : `${color}22`;
  return (
    <div className="sl-verdict" style={{ background: tint, borderLeft: `3px solid ${color}` }}>
      {v.text}
      {v.detail && <small>{v.detail}</small>}
    </div>
  );
}

export function Row({ children }: { children: ReactNode }) {
  return <PanelSectionRow>{children}</PanelSectionRow>;
}

export function Note({ children, warn }: { children: ReactNode; warn?: boolean }) {
  return (
    <Row>
      <div className="sl-note" style={{ padding: "4px 0", color: warn ? WARM : undefined }}>
        {children}
      </div>
    </Row>
  );
}

const OPEN_KEY = "steamy-legion:open";
const openSections: Record<string, boolean> = (() => {
  try {
    return JSON.parse(localStorage.getItem(OPEN_KEY) ?? "{}");
  } catch {
    return {};
  }
})();

/** A titled part of a section. */
export function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <>
      <Row>
        <div className="sl-group">{title}</div>
      </Row>
      {children}
    </>
  );
}

export function Section(props: { id: string; icon: ReactNode; title: string; hint?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(!!openSections[props.id]);
  const toggle = () => {
    openSections[props.id] = !open;
    try {
      localStorage.setItem(OPEN_KEY, JSON.stringify(openSections));
    } catch {
      /* only a convenience */
    }
    setOpen(!open);
  };
  return (
    <>
      <Row>
        <Focusable className="sl-sec-head sl-sec" onActivate={toggle} onClick={toggle}>
          <span className="sl-sec-title">
            <span style={{ color: ACCENT, display: "inline-flex" }}>{props.icon}</span>
            {props.title}
          </span>
          <span className="sl-sec-hint">
            {props.hint}
            {open ? <FaChevronDown size={11} /> : <FaChevronRight size={11} />}
          </span>
        </Focusable>
      </Row>
      {open && <div className="sl-sec-body">{props.children}</div>}
    </>
  );
}

export function FanIcon({ rpm, size = 14 }: { rpm?: number | null; size?: number }) {
  const spin = rpm ? `${Math.max(0.3, Math.min(2, 2250 / rpm)).toFixed(2)}s` : undefined;
  return (
    <span className={spin ? "sl-spin" : undefined} style={spin ? { animationDuration: spin } : { display: "inline-flex" }}>
      <FaFan size={size} />
    </span>
  );
}

export function Mini(props: { label: string; value: ReactNode; sub?: ReactNode; color?: string }) {
  return (
    <div className="sl-mini">
      <div className="sl-mini-label">{props.label}</div>
      <div className="sl-mini-value" style={{ color: props.color }}>
        {props.value}
      </div>
      {props.sub && <div className="sl-mini-sub">{props.sub}</div>}
    </div>
  );
}

export function Toggle(props: { label: ReactNode; help?: ReactNode; on: boolean; disabled?: boolean; set: (v: boolean) => void }) {
  return (
    <Row>
      <ToggleField label={props.label} description={props.help} checked={props.on} disabled={props.disabled} onChange={props.set} />
    </Row>
  );
}

/** Follows the thumb at once and saves when it rests, so polling cannot make it jump back. */
export function Slide(props: {
  label: (v: number) => ReactNode;
  help?: ReactNode;
  value: number;
  min: number;
  max: number;
  step?: number;
  disabled?: boolean;
  save: (v: number) => Promise<unknown>;
}) {
  const [draft, setDraft] = useState<number | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef(props.save);
  latest.current = props.save;
  const unsaved = useRef<number | null>(null);
  const flush = async () => {
    const v = unsaved.current;
    unsaved.current = null;
    if (v !== null) await latest.current(v);
  };
  // Closing the menu right after moving a slider must not lose the change.
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
      void flush();
    },
    [],
  );
  const value = draft ?? props.value;
  return (
    <Row>
      <SliderField
        label={props.label(value)}
        description={props.help}
        value={value}
        min={props.min}
        max={props.max}
        step={props.step ?? 1}
        disabled={props.disabled}
        onChange={(v) => {
          setDraft(v);
          unsaved.current = v;
          if (timer.current) clearTimeout(timer.current);
          timer.current = setTimeout(async () => {
            await flush();
            if (unsaved.current === null) setDraft(null);
          }, 400);
        }}
      />
    </Row>
  );
}

/** Drawn by us: Steam's own slider and buttons overlapped each other in a pop-up. */
export const Press = ({ on, onPress, children }: { on?: boolean; onPress: () => void; children: ReactNode }) => (
  <Focusable className={`sl-press${on ? " on" : ""}`} onActivate={onPress} onClick={onPress}>
    {children}
  </Focusable>
);

export type Step = { state: "done" | "busy" | "todo"; text: string; detail?: string };

/** What has to be right, or what is being done, with a check mark for each part that is. Nothing in it
 * moves: a turning circle has the graphics draw the whole screen again all the time, and that is work and
 * heat in the middle of a test that measures them. */
export function Steps({ steps }: { steps: Step[] }) {
  return (
    <div className="sl-steps">
      {steps.map(({ state, text, detail }) => (
        <div key={text} className={`sl-step ${state}`}>
          <span>
            {state === "done" ? <FaCheckCircle /> : state === "busy" ? <FaCircleNotch /> : <FaRegCircle />}
          </span>
          <div>
            {text}
            {detail && <small>{detail}</small>}
          </div>
        </div>
      ))}
    </div>
  );
}

/** One of several choices in a pop-up. */
export function Card(props: { on: boolean; icon: ReactNode; title: string; text: string; pick: () => void }) {
  return (
    <Focusable className={`sl-pick${props.on ? " on" : ""}`} onActivate={props.pick} onClick={props.pick}>
      <span className="sl-pick-icon">{props.icon}</span>
      <span className="sl-pick-text">
        {props.title}
        <small>{props.text}</small>
      </span>
      <span className="sl-pick-check">{props.on && <FaCheck size={12} />}</span>
    </Focusable>
  );
}
