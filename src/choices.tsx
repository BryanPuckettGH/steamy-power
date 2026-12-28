// The upper half of the panel: when settings change, and what they are.
import { ButtonItem, DropdownItem, Focusable } from "@decky/ui";
import { useState } from "react";
import {
  FaBatteryFull,
  FaBatteryHalf,
  FaBatteryQuarter,
  FaBatteryThreeQuarters,
  FaCheck,
  FaChevronRight,
  FaEquals,
  FaLifeRing,
  FaPlug,
} from "react-icons/fa";
import { api, type Source, type State } from "./api";
import { CurveChart } from "./charts";
import { openCurve } from "./curve";
import { FanTestButton } from "./fantest";
import { TuneButton } from "./fantune";
import { openKid } from "./kid";
import { controls, easedSays, fanMissing, fanOnTop, fans as fansFor, gameModes, pair, powerProblem, powers as powersFor, sourceAbout, sourceName, streamSwitch, timeLeft, weakCharger } from "./say";
import { T } from "./strings";
import { ACCENT } from "./styles";
import { openSwitch } from "./switch";
import { Note, Row, runsDown, Slide, VerdictBox, type Act } from "./ui";

/** When the settings change by themselves. Picked once, so it comes after what one picks every day. */
export function SwitchChoice({ state, act }: { state: State; act: Act }) {
  const S = T.source;
  const { by } = state.source;
  const change = () => {
    const done = () => void act(Promise.resolve());
    if (state.kid.locked) openKid("unlock", state, done);
    else openSwitch(state, done);
  };
  return (
    <Row>
      <div className="sl-metric-label" style={{ padding: "12px 0 6px" }}>{S.when}</div>
      <Focusable className="sl-sec-head" onActivate={change} onClick={change}>
        <span className="sl-sec-title">
          <span style={{ color: ACCENT, display: "inline-flex" }}>{by === "same" ? <FaEquals /> : by === "charger" ? <FaPlug /> : <FaBatteryHalf />}</span>
          {S.by[by]}
        </span>
        <span className="sl-sec-hint">
          {state.settings.save_game && <FaLifeRing />}
          {S.change}
          <FaChevronRight size={11} />
        </span>
      </Focusable>
      <div className="sl-line" />
    </Row>
  );
}

/** Before anything else: when the settings change, and then which of them are shown below. */
export function SourceChoice({ state, show, act }: { state: State; show: (source: Source) => void; act: Act }) {
  const S = T.source;
  const { in_use, shown, by } = state.source;
  const { saving } = state;
  const icons = by === "level" ? [<FaBatteryQuarter />, <FaBatteryFull />] : [<FaBatteryThreeQuarters />, <FaPlug />];
  return (
    <>
      {saving.on && (
        <Row>
          <div style={{ marginTop: 10 }}>
            <VerdictBox v={{ tone: "wait", text: S.saving, detail: S.savingHelp }} />
          </div>
          <ButtonItem layout="below" onClick={() => act(api.stopSaving())}>
            {S.stopSaving}
          </ButtonItem>
        </Row>
      )}
      {state.eased && !saving.on && (
        <Row>
          <div style={{ margin: "10px 0 8px" }}>
            <VerdictBox v={{ tone: "wait", ...easedSays(state.eased, state.eased_for) }} />
          </div>
          <ButtonItem layout="below" onClick={() => act(api.stopEasing())}>
            {T.battery.easeBack}
          </ButtonItem>
        </Row>
      )}
      {state.stream.offer && (
        <Row>
          <div style={{ margin: "10px 0 8px" }}>
            <VerdictBox v={{ tone: "idle", text: T.stream.title, detail: T.stream.text }} />
          </div>
          <ButtonItem layout="below" onClick={() => act(api.easeStream())}>
            {streamSwitch(state.stream.offer)}
          </ButtonItem>
        </Row>
      )}
      {saving.stopped && <Note>{S.stopped}</Note>}
      <Row>
        {by !== "same" && (
          <>
            <div className="sl-metric-label" style={{ paddingTop: 14 }}>{S.title}</div>
            <Focusable className="sl-tabs sl-two" flow-children="row">
              {(["battery", "charger"] as const).map((id, i) => (
                <Focusable key={id} className={`sl-tab${shown === id ? " on" : ""}`} onActivate={() => show(id)} onClick={() => show(id)}>
                  <span className="sl-tab-name">
                    {icons[i]} {sourceName(state, id)}
                  </span>
                  <small>{id === in_use && !saving.on ? S.inUse : "\u00a0"}</small>
                </Focusable>
              ))}
            </Focusable>
            <div className="sl-note" style={{ marginTop: 6 }}>{sourceAbout(state)}</div>
            {/* Next to the choices, because they make it last longer or shorter. */}
            {state.source.live && runsDown(state.sensors) && (
              <div className="sl-note">{pair(T.battery.left, timeLeft(state.battery.minutes_left))}</div>
            )}
            {state.battery.weak_charger && <div className="sl-note" style={{ marginTop: 6, color: "#ffa64d" }}>{weakCharger(state)}</div>}
          </>
        )}
        <div className="sl-line" />
      </Row>
    </>
  );
}

/** One question first. Only what its answer needs is shown below it. */
export function MainChoice({ state, act, refresh }: { state: State; act: Act; refresh: () => Promise<State | null> }) {
  const C = T.control;
  const M = T.modes;
  const { settings: s, power, source } = state;
  const list = controls(state);
  // Without power "together" is no answer any more, except where the fan follows it.
  const control = list.some(([id]) => id === state.control) ? state.control : "off";
  const app = source.live && s.power_owner === "app";   // the notes below are about the choices in use
  const problem = fanOnTop(state) && powerProblem(state);
  return (
    <>
      <Row>
        <div className="sl-metric-label" style={{ paddingTop: 8 }}>{C.title}</div>
        <Focusable className={`sl-tabs${list.length === 2 ? " sl-two" : ""}`} flow-children="row">
          {list.map(([id, name]) => {
            const pick = () => state.supported && void act(api.setControl(id, source.shown));
            return (
              <Focusable key={id} className={`sl-tab${control === id ? " on" : ""}`} onActivate={pick} onClick={pick}>
                {name}
              </Focusable>
            );
          })}
        </Focusable>
        <div className="sl-note">{list.find(([id]) => id === control)?.[2]}</div>
        {control !== "off" && <div className="sl-line" />}
      </Row>
      {control === "together" && <GameChoice state={state} act={act} />}
      {control === "separate" && <SeparateChoices state={state} act={act} refresh={refresh} />}
      {control !== "off" && <TuneButton state={state} />}
      {problem && (
        <Note warn>
          {problem.text} {problem.detail}
        </Note>
      )}
      {app && state.can.watts_missing && control === "separate" && <Note>{T.noWatts}</Note>}
      {source.live && power.cap != null && <Note warn>{T.power.capped(power.cap)}</Note>}
      {app && s.fan_needs_custom && <Note>{M.needsCustom}</Note>}
      {state.fan.gave_up && source.live && s.fan_enabled && (
        <Row>
          <ButtonItem layout="below" onClick={() => act(api.retryFan())}>
            {T.fan.retry}
          </ButtonItem>
        </Row>
      )}
      {app && !state.kid.locked && state.legion_button && <Note>{M.button[state.legion_button]}</Note>}
    </>
  );
}

function GameChoice({ state, act }: { state: State; act: Act }) {
  const M = T.modes;
  const game = state.settings.per_game && state.game.appid ? (state.game.name ?? T.power.thisGame) : null;
  return (
    <Row>
      <div className="sl-metric-label">{M.title}</div>
      <Focusable className="sl-modes">
        {gameModes(state).map(([id, color, text]) => {
          const on = state.game_mode === id;
          const pick = () => void act(api.setGameMode(id, state.source.shown));
          return (
            <Focusable key={id} className={`sl-mode${on ? " on" : ""}`} onActivate={pick} onClick={pick}>
              <span className="sl-dot" style={{ background: color }} />
              <span style={{ flex: 1 }}>
                {M.rows[id] ?? M.names[id]}
                <small>
                  {text}
                  {on && game ? `. ${M.savedFor(game)}` : ""}
                </small>
              </span>
              {on && <FaCheck size={12} />}
            </Focusable>
          );
        })}
      </Focusable>
    </Row>
  );
}

function SeparateChoices({ state, act, refresh }: { state: State; act: Act; refresh: () => Promise<State | null> }) {
  const F = T.fan;
  const P = T.power;
  const { settings: s, fan, power, source } = state;
  const game = s.per_game && state.game.appid ? (state.game.name ?? P.thisGame) : null;
  const fanNow = s.fan_enabled ? fan.choice : "device";
  const powerNow = s.power_owner === "app" ? (state.game_mode ?? "middle") : "steamos";
  const powers = powersFor(state);
  const fans = fansFor(state);
  const options = (list: Record<string, [string, string]>) => Object.entries(list).map(([data, [label]]) => ({ data, label }));
  const [opened, setOpened] = useState(0);
  const edit = () => {
    const done = () => {
      setOpened((n) => n + 1);   // cancelled: the list shows the choice in use again
      void act(Promise.resolve());
    };
    if (state.kid.locked) openKid("unlock", state, done);
    else openCurve(state, done);
  };
  return (
    <>
      {state.can.fan_missing && <Note>{fanMissing(state)}</Note>}
      {state.can.fan && (
        <Row>
          <DropdownItem
            key={opened}
            label={F.speed}
            layout="below"
            description={fans[fanNow]?.[1]}
            rgOptions={options(fans)}
            selectedOption={fanNow}
            onChange={(o) => (o.data === "custom" ? edit() : act(api.setFanPreset(o.data, source.shown)))}
          />
        </Row>
      )}
      {state.can.fan && state.fan_test && fanNow !== "device" && (
        <Note>
          {fan.never_slower && `${T.fanTest.neverSlower(state.handheld.maker)} `}
          {T.fanTest.experimental}
        </Note>
      )}
      {source.live && fanNow === "custom" && fan.auto_quieter && <Note warn>{F.autoQuieter}</Note>}
      {state.can.fan && fanNow === "custom" && (
        <Row>
          <div className="sl-card" style={{ marginTop: 6 }}>
            <CurveChart stepTemps={fan.step_temps} steps={s.steps} temp={state.sensors.control_temp} duty={source.live ? fan.requested : null} />
          </div>
          <ButtonItem layout="below" onClick={edit}>
            {F.change}
          </ButtonItem>
        </Row>
      )}
      {!state.can.fan && <FanTestButton state={state} refresh={refresh} />}
      {state.can.power && (
        <Row>
          <DropdownItem
            label={P.choice}
            layout="below"
            description={powers[powerNow]?.[1]}
            rgOptions={options(powers)}
            selectedOption={powerNow}
            onChange={(o) => act(api.setPower(o.data, source.shown))}
          />
        </Row>
      )}
      {powerNow === "own" && (
        <Slide
          label={P.tdp}
          value={power.profile.tdp}
          min={power.tdp_range[0]}
          max={power.tdp_range[1]}
          save={(v) => act(api.setProfileValue("tdp", v, source.shown))}
        />
      )}
      {game && <Note>{P.savedFor(game)}</Note>}
    </>
  );
}
