// Derived from Legion of Fans, Copyright (c) 2026 marcodifatta, BSD-3-Clause.
// The Quick Access Menu is its own window/document, so a <style> injected into the
// main Steam document never reaches it. Render the stylesheet inside our content
// instead: it then lives in whichever document the panel is shown in.

export const ACCENT = "#5ec8ff"; // ice blue
export const ACCENT_SOFT = "rgba(94, 200, 255, 0.16)";
export const TEXT_DIM = "rgba(255, 255, 255, 0.62)";
export const TEXT_FAINT = "rgba(255, 255, 255, 0.42)";
export const CARD_BG = "rgba(255, 255, 255, 0.045)";
export const CARD_BORDER = "rgba(255, 255, 255, 0.08)";

const CSS = `
.sl { --accent: ${ACCENT}; --accent-soft: ${ACCENT_SOFT}; color: #fff; }
@keyframes sl-spin { to { transform: rotate(360deg); } }
.sl-spin { display: inline-flex; animation: sl-spin linear infinite; }

.sl-card { background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; border-radius: 10px; padding: 10px 12px; box-sizing: border-box; width: 100%; }
.sl-hero { display: flex; flex-direction: column; gap: 10px; }
.sl-hero-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.sl-status { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; padding: 3px 10px; border-radius: 999px; }
.sl-chip { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--accent); background: var(--accent-soft); padding: 3px 10px; border-radius: 999px; font-weight: 600; }

.sl-temps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.sl-metric { display: flex; flex-direction: column; gap: 2px; }
.sl-metric-label { display: flex; align-items: center; gap: 6px; font-size: 11px; letter-spacing: 0.06em; text-transform: uppercase; color: ${TEXT_DIM}; }
.sl-metric-value { font-size: 30px; font-weight: 700; line-height: 1.05; font-variant-numeric: tabular-nums; }
.sl-metric-unit { font-size: 15px; font-weight: 600; color: ${TEXT_DIM}; margin-left: 2px; }
.sl-bar { height: 5px; width: 100%; background: rgba(255,255,255,0.09); border-radius: 3px; overflow: hidden; margin-top: 4px; }
.sl-bar > div { height: 100%; border-radius: 3px; transition: width .6s ease; }

.sl-tiles { display: grid; gap: 6px; }
.sl-mini { background: rgba(255,255,255,0.035); border-radius: 8px; padding: 6px 7px; }
.sl-mini-label { display: flex; align-items: center; gap: 5px; font-size: 10px; text-transform: uppercase; letter-spacing: .03em; color: ${TEXT_DIM}; }
.sl-mini-value { font-size: 15px; font-weight: 700; font-variant-numeric: tabular-nums; margin-top: 2px; white-space: nowrap; }
.sl-mini-sub { font-size: 10px; color: ${TEXT_FAINT}; }

.sl-sec { margin-top: 8px; }
.sl-sec-head { display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; border-radius: 10px; background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; font-size: 14px; font-weight: 600; }
.sl-sec-head.gpfocus, .sl-sec-head:hover { background: var(--accent-soft); border-color: var(--accent); }
.sl-sec-title { display: flex; align-items: center; gap: 8px; }
.sl-sec-hint { font-size: 12px; color: ${TEXT_DIM}; font-weight: 500; display: flex; align-items: center; gap: 6px; }
.sl-sec-body { padding: 6px 2px 2px; }

.sl-tabs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; padding: 4px; margin: 6px 0; border-radius: 10px; background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; }
.sl-tab { padding: 8px 2px; border-radius: 7px; text-align: center; font-size: 13px; font-weight: 600; color: ${TEXT_DIM}; }
.sl-tab.on { background: var(--accent); color: #0b1a24; }
.sl-tab.gpfocus, .sl-tab:hover { outline: 2px solid #fff; }

.sl-two { grid-template-columns: 1fr 1fr; }
.sl-tab-name { display: flex; align-items: center; justify-content: center; gap: 6px; }
.sl-tab small { display: block; margin-top: 2px; font-size: 11px; font-weight: 600; }

.sl-credit { margin-top: 10px; padding: 10px; border-radius: 10px; text-align: center; font-size: 13px; font-weight: 600; border-top: 1px solid ${CARD_BORDER}; }
.sl-credit small { display: block; margin-top: 2px; font-size: 11px; font-weight: 400; color: var(--accent); }
.sl-credit.gpfocus, .sl-credit:hover { outline: 2px solid #fff; }

.sl-credit-card { display: flex; align-items: center; justify-content: center; gap: 12px; text-align: left; background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; }

/* A pop-up must fit the screen of a handheld: long ones scroll inside. */
.sl-scroll { max-height: max(150px, min(62vh, calc(100vh - 230px))); overflow-y: auto; padding: 3px; }
/* While there is more to scroll to, the bottom fades out. Without scrolling there is no animation, so no fade. */
@property --sl-more { syntax: "<length>"; inherits: false; initial-value: 0px; }
@keyframes sl-more { from { --sl-more: 40px; } to { --sl-more: 0px; } }
.sl-scroll { mask-image: linear-gradient(#000 calc(100% - var(--sl-more)), #0002); animation: sl-more linear both; animation-timeline: scroll(self); animation-range: calc(100% - 40px) 100%; }
.sl-picks { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px; }
.sl-pick { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 10px; background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; font-size: 14px; font-weight: 600; }
.sl-pick small { display: block; margin-top: 2px; font-size: 12px; font-weight: 400; line-height: 1.35; color: ${TEXT_DIM}; }
.sl-pick-icon { display: inline-flex; color: ${TEXT_DIM}; font-size: 17px; flex: none; }
.sl-pick-text { flex: 1; min-width: 0; }
.sl-pick-check { width: 12px; flex: none; }
.sl-pick.on { background: var(--accent-soft); border-color: var(--accent); }
.sl-pick.on .sl-pick-icon { color: var(--accent); }
.sl-pick.gpfocus, .sl-pick:hover { outline: 2px solid #fff; }

/* Kid Mode. Locked controls only look locked here: the backend refuses the change. */
.sl-kid { display: flex; align-items: center; gap: 12px; margin: 4px 0 10px; padding: 11px 13px; border-radius: 10px; font-size: 15px; font-weight: 700; background: rgba(255,200,87,.14); border: 1px solid rgba(255,200,87,.6); color: #ffd98a; }
.sl-kid small { display: block; margin-top: 1px; font-size: 12px; font-weight: 400; color: rgba(255,255,255,.78); }
.sl-kid.open { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
.sl-kid.gpfocus, .sl-kid:hover { outline: 2px solid #fff; }
.sl-locked { opacity: .42; filter: grayscale(1); }
.sl-dots { display: flex; justify-content: center; gap: 10px; margin: 14px 0; }
.sl-dots span { width: 26px; height: 30px; display: flex; align-items: center; justify-content: center; border-bottom: 3px solid rgba(255,255,255,.3); font-size: 22px; font-weight: 700; }
.sl-dots span.on { border-color: var(--accent); background: var(--accent-soft); border-radius: 6px 6px 0 0; }
.sl-pad { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; max-width: 300px; margin: 0 auto 10px; }
.sl-pad .sl-press { padding: 11px 6px; font-size: 18px; }
.sl-code { text-align: center; font-size: 18px; font-weight: 700; margin: 18px 0; color: var(--accent); }

/* The code for GitHub, next to what to do with it. */
.sl-tell { display: flex; align-items: center; gap: 18px; font-size: 14px; line-height: 1.4; }
.sl-tell > div { flex: 1; min-width: 0; }
.sl-tell small { display: block; margin-top: 8px; font-size: 12px; color: ${TEXT_DIM}; overflow-wrap: anywhere; }
.sl-qr { flex: none; width: min(190px, 40vh); border-radius: 10px; background: #fff; }

.sl-sister { display: block; font-size: 12px; font-weight: 400; color: ${TEXT_DIM}; }
.sl-about-top { display: flex; align-items: center; gap: 16px; }
.sl-about-name { font-size: 24px; font-weight: 700; line-height: 1.2; margin-bottom: 4px; }
.sl-about-list { display: flex; flex-direction: column; gap: 10px; margin: 18px 0 14px; }
.sl-about-point { display: flex; align-items: flex-start; gap: 12px; font-size: 14px; font-weight: 600; }
.sl-about-point > span { display: inline-flex; padding: 8px; border-radius: 9px; background: var(--accent-soft); color: var(--accent); font-size: 15px; flex: none; }
.sl-about-point small { display: block; margin-top: 1px; font-size: 12px; font-weight: 400; line-height: 1.35; color: ${TEXT_DIM}; }

.sl-group { margin-top: 14px; padding: 4px 2px; font-size: 12px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; color: var(--accent); border-bottom: 1px solid var(--accent-soft); }

.sl-points { display: grid; grid-template-columns: repeat(6, 1fr); gap: 6px; margin: 8px 0; }
.sl-point { padding: 6px 2px; border-radius: 8px; text-align: center; font-size: 15px; font-weight: 700; background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; font-variant-numeric: tabular-nums; }
.sl-point small { display: block; font-size: 11px; font-weight: 400; color: ${TEXT_DIM}; }
.sl-point.on { background: var(--accent-soft); border-color: var(--accent); }
.sl-point.gpfocus { outline: 2px solid #fff; }
.sl-point.locked { opacity: .55; }
.sl-buttons { display: flex; align-items: stretch; gap: 8px; margin: 10px 0; }
.sl-press { flex: 1; display: flex; align-items: center; justify-content: center; padding: 9px 6px; border-radius: 8px; text-align: center; font-size: 14px; font-weight: 600; background: rgba(255,255,255,.1); }
.sl-press.on { background: var(--accent); color: #0b1a24; }
.sl-press.gpfocus, .sl-press:hover { outline: 2px solid #fff; }
.sl-reading { flex: 2; align-self: center; text-align: center; font-size: 14px; font-weight: 600; }

.sl-steps { display: flex; flex-direction: column; gap: 10px; }
.sl-step { display: flex; align-items: flex-start; gap: 10px; font-size: 15px; font-weight: 600; }
.sl-step > span { display: inline-flex; margin-top: 1px; font-size: 18px; flex: none; color: ${TEXT_FAINT}; }
.sl-step.done > span { color: #6ee7a0; }
.sl-step.busy > span { color: var(--accent); animation-duration: 1.2s; }
.sl-step small { display: block; margin-top: 1px; font-size: 12px; font-weight: 400; line-height: 1.35; color: ${TEXT_DIM}; }

.sl-line { height: 1px; background: rgba(255,255,255,.22); margin: 16px 0 10px; }

.sl-modes { display: flex; flex-direction: column; gap: 6px; padding: 6px 0; width: 100%; }
.sl-mode { display: flex; align-items: center; gap: 4px; padding: 8px 12px; border-radius: 10px; background: ${CARD_BG}; border: 1px solid ${CARD_BORDER}; font-size: 14px; font-weight: 600; }
.sl-mode small { display: block; font-size: 11px; font-weight: 400; color: ${TEXT_DIM}; }
.sl-mode.on { background: var(--accent-soft); border-color: var(--accent); }
.sl-mode.gpfocus, .sl-mode:hover { outline: 2px solid #fff; }
.sl-kv { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; font-size: 13px; width: 100%; }
.sl-kv > :nth-child(odd) { color: ${TEXT_DIM}; }
.sl-kv > :nth-child(even) { text-align: right; white-space: nowrap; font-weight: 600; font-variant-numeric: tabular-nums; }
.sl-note { font-size: 12px; color: ${TEXT_DIM}; line-height: 1.4; }
.sl-label { display: inline-flex; align-items: center; gap: 8px; }
.sl-active { color: var(--accent); font-weight: 700; }
.sl-verdict { font-size: 14px; font-weight: 600; line-height: 1.35; border-radius: 8px; padding: 9px 11px; }
.sl-verdict small { display: block; margin-top: 4px; font-size: 12px; font-weight: 400; color: rgba(255,255,255,0.78); }
.sl-dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 7px; border: 1px solid rgba(255,255,255,.35); }
.sl-legend { display: flex; gap: 12px; font-size: 11px; color: ${TEXT_DIM}; margin-top: 4px; }
.sl-legend i { display: inline-block; width: 14px; height: 0; border-top: 2px dashed; vertical-align: middle; margin-right: 4px; }
`;

export function Styles() {
  return <style>{CSS}</style>;
}
