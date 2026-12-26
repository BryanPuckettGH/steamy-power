// The lower half of the panel: what opens when somebody presses its title.
import { ButtonItem } from "@decky/ui";
import { useState } from "react";
import { api, type HistoryPoint, type State } from "./api";
import { openBackups } from "./backup";
import { HistoryChart } from "./charts";
import { FanTestButton } from "./fantest";
import { KidGroup } from "./kid";
import { openTell } from "./newcomer";
import { HandheldGroup } from "./pick";
import { canCover } from "./lowbattery";
import { AdvancedPower, HeatGroup } from "./power";
import {
  batteryFlow, biosNote, chargerSays, chargeVerdict, diagnosisLines, diagnosisVerdict, list, me, modeChanged, modeNow, num, pair, powerLights, progress, railNames, recorded, sourceName, timeLeft,
} from "./say";
import { T } from "./strings";
import { openWelcome } from "./welcome";
import { deg, Group, Note, Row, runsDown, Slide, Toggle, VerdictBox, watts, type Act } from "./ui";

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function BatterySection({ state, act }: { state: State; act: Act }) {
  const B = T.battery;
  const { settings: s, sensors: x, power, charging, health } = state;
  const verdict = chargeVerdict(charging);
  const wh = (v: number) => v.toLocaleString(T.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return (
    <>
      <Row>
        <div className="sl-card sl-kv">
          <span>{B.level}</span>
          <span>
            {list(`${x.battery_pct ?? "–"}%`, batteryFlow(x))}
          </span>
          {runsDown(x) && (
            <>
              <span>{B.left}</span>
              <span>{timeLeft(state.battery.minutes_left)}</span>
            </>
          )}
          <span>{B.charger}</span>
          <span>{chargerSays(charging)}</span>
          <span>{B.health}</span>
          <span>{health.percent == null ? B.notSaid : `${health.percent}%`}</span>
          {health.full_wh != null && health.new_wh != null && (
            <>
              <span>{B.holds}</span>
              <span>{B.holdsNow(wh(health.full_wh), wh(health.new_wh))}</span>
            </>
          )}
          <span>{B.cycles}</span>
          <span>{health.cycles ?? B.notSaid}</span>
        </div>
        {verdict && (
          <div style={{ marginTop: 8 }}>
            <VerdictBox v={verdict} />
          </div>
        )}
      </Row>
      {health.percent != null && health.percent < 80 && <Note warn>{B.worn}</Note>}
      <Note>{B.readings}</Note>
      <Toggle label={B.tellWeak} help={B.tellWeakHelp} on={s.charger_notice} set={(v) => act(api.setSetting("charger_notice", v, state.source.shown))} />
      <Toggle label={B.empty} help={B.emptyHelp} on={s.battery_warning} set={(v) => act(api.setSetting("battery_warning", v, state.source.shown))} />
      {s.battery_warning && (
        <>
          <Slide label={B.emptyAt} value={s.battery_warning_level} min={3} max={15} save={(v) => act(api.setSetting("battery_warning_level", v, state.source.shown))} />
          {canCover && (
            <Toggle label={B.pause} help={B.pauseHelp} on={s.battery_warning_pause} set={(v) => act(api.setSetting("battery_warning_pause", v, state.source.shown))} />
          )}
          <Row>
            <ButtonItem layout="below" description={state.others.glowy ? B.tryHelpGlowy : B.tryHelp} onClick={() => act(api.tryWarning())}>
              {B.try}
            </ButtonItem>
          </Row>
        </>
      )}
      {power.charge_supported && state.supported && (
        <Toggle
          label={B.limit}
          help={!s.charge_limit && power.charge_limited ? B.limitAlready : B.limitHelp}
          on={s.charge_limit}
          set={(v) => act(api.setSetting("charge_limit", v, state.source.shown))}
        />
      )}
      {power.charge_supported && state.supported && s.charge_limit && (
        <Toggle label={B.once} help={s.charge_once ? B.onceOn : B.onceHelp} on={s.charge_once} set={(v) => act(api.setSetting("charge_once", v, state.source.shown))} />
      )}
      {state.can.charge_full && (
        <Toggle label={B.full} help={B.fullHelp} on={s.charge_full} set={(v) => act(api.setSetting("charge_full", v, state.source.shown))} />
      )}
      <Toggle label={B.alert} help={B.alertHelp} on={s.alert_enabled} set={(v) => act(api.setSetting("alert_enabled", v, state.source.shown))} />
      {s.alert_enabled && (
        <Slide label={B.alertTemp} value={s.alert_temp} min={70} max={95} save={(v) => act(api.setSetting("alert_temp", v, state.source.shown))} />
      )}
    </>
  );
}

export function HistorySection({ state, history, act }: { state: State; history: HistoryPoint[]; act: Act }) {
  const { stats: st, settings: s, fan } = state;
  return (
    <>
      <Row>
        <div className="sl-card">
          <div className="sl-metric-label" style={{ marginBottom: 6 }}>{T.chart.title}</div>
          <HistoryChart points={history} alertTemp={s.alert_temp} guardTemp={fan.guard_temp} />
          <div className="sl-kv" style={{ marginTop: 10 }}>
            <span>{T.stats.time}</span>
            <span>{mmss(st.seconds)}</span>
            <span>{T.stats.tempMax}</span>
            <span>{deg(st.temp_max)}</span>
            <span>{T.stats.tempAvg}</span>
            <span>{deg(st.temp_avg)}</span>
            <span>{T.stats.hot}</span>
            <span>{mmss(st.above_85_s)}</span>
            {st.rpm_max != null && (
              <>
                <span>{T.stats.rpm}</span>
                <span>{num(st.rpm_max)} RPM</span>
              </>
            )}
            {st.watts_max != null && (
              <>
                <span>{T.stats.watts}</span>
                <span>{watts(st.watts_max)}</span>
              </>
            )}
          </div>
        </div>
      </Row>
      <Row>
        <ButtonItem layout="below" onClick={() => act(api.resetStats())}>
          {T.stats.reset}
        </ButtonItem>
      </Row>
    </>
  );
}

export function HelpSection({ state, act, refresh }: { state: State; act: Act; refresh: () => Promise<State | null> }) {
  const H = T.help;
  const [note, setNote] = useState<string | null>(null);
  const { diag, can } = state;
  const bios = biosNote(state);
  const heard = recorded(state.chip_states);
  const say = (p: Promise<string | null>) => act(p.then(setNote, () => setNote(H.reportFailed)));
  return (
    <>
      {diag.result && !diag.running && (
        <Row>
          <VerdictBox v={diagnosisVerdict(diag.result)} />
          <div className="sl-note" style={{ padding: "6px 0" }}>
            {diagnosisLines(diag.result).map((l) => (
              <div key={l}>{l}</div>
            ))}
          </div>
        </Row>
      )}
      {state.handheld.id === "go1" && (
        <Row>
          <ButtonItem
            layout="below"
            description={diag.running ? progress(diag.stage, diag.done) : H.checkHelp}
            disabled={!state.ec_ok}
            onClick={() =>
              diag.running ? act(api.stopDiagnosis()) : say(api.startDiagnosis().then((r) => H.checkStart[r] ?? null))
            }
          >
            {diag.running ? H.checkStop : H.check}
          </ButtonItem>
        </Row>
      )}
      <FanTestButton state={state} refresh={refresh} />
      <Row>
        <ButtonItem layout="below" description={state.handheld.tested ? H.reportHelp : H.reportHelpNew} onClick={() => say(api.saveReport().then(H.reportSaved))}>
          {H.report}
        </ButtonItem>
      </Row>
      {note && <Note>{note}</Note>}
      {!state.handheld.tested && (
        <Row>
          <ButtonItem layout="below" description={T.newcomer.tellHelp(me(state))} onClick={openTell}>
            {T.newcomer.tell}
          </ButtonItem>
        </Row>
      )}
      {bios && <Note warn={bios.warn}>{bios.text}</Note>}
      {can.lights && (
        <Row>
          <div className="sl-card" style={{ marginTop: 8 }}>
            <div className="sl-metric-label" style={{ marginBottom: 6 }}>{H.lightTitle}</div>
            {powerLights().map(([color, text]) => (
              <div key={text} className="sl-note">
                <span className="sl-dot" style={{ background: color }} />
                {text}
              </div>
            ))}
            {state.mode_change && (
              <div className="sl-note" style={{ marginTop: 6 }}>
                {modeChanged(state.mode_change)}
              </div>
            )}
            {state.steamos_mode === "custom" && (
              <div className="sl-note" style={{ marginTop: 6 }}>{H.steamosMode}</div>
            )}
          </div>
        </Row>
      )}
      {heard && <Note>{heard}</Note>}
      {!state.kid.locked && (
        <Row>
          <ButtonItem layout="below" onClick={() => openWelcome(state, refresh)}>
            {T.welcome.again}
          </ButtonItem>
        </Row>
      )}
    </>
  );
}

export function AdvancedSection({ state, act }: { state: State; act: Act }) {
  const { settings: s, fan, info, control, source, can } = state;
  const A = T.advanced;
  const H = T.help;
  const rails = Object.keys(T.power.rails).filter((file) => file in state.power.rails);
  return (
    <>
      <Note>{A.intro}</Note>
      <KidGroup state={state} act={act} />
      <Group title={A.groups.backup}>
        <Row>
          <ButtonItem
            layout="below"
            description={T.backup.openHelp}
            onClick={() => openBackups(state, () => void act(Promise.resolve()))}
          >
            {T.backup.open}
          </ButtonItem>
        </Row>
      </Group>
      {source.split && (
        <Group title={A.groups.source}>
          <Row>
            <ButtonItem layout="below" description={A.followHelp(sourceName(state, source.shown))} onClick={() => act(api.followOther(source.shown))}>
              {A.follow(sourceName(state, source.shown === "battery" ? "charger" : "battery"))}
            </ButtonItem>
          </Row>
        </Group>
      )}
      {control !== "off" && (
        <Group title={A.groups.games}>
          <Toggle label={A.perGame} help={A.perGameHelp} on={s.per_game} set={(v) => act(api.setSetting("per_game", v, state.source.shown))} />
          {state.power.has_game_profile && (
            <Row>
              <ButtonItem layout="below" onClick={() => act(api.resetGameProfile(source.shown))}>
                {A.resetGame(state.game.name ?? T.power.thisGame)}
              </ButtonItem>
            </Row>
          )}
        </Group>
      )}
      {control !== "off" && can.own && <HeatGroup state={state} act={act} />}
      {(can.gpu || can.cpu) &&
        state.supported &&
        (control === "separate" || !can.power ? <AdvancedPower state={state} act={act} /> : <Note>{can.fan ? A.pickSeparately : A.pickYourself}</Note>)}
      {state.full_speed != null && (
        <Group title={A.groups.fan}>
          <Toggle label={H.override} help={H.overrideHelp} on={state.full_speed} set={(v) => act(api.setFullSpeed(v))} />
          <Toggle
            label={H.keepOff}
            help={H.keepOffHelp}
            on={s.keep_override_off}
            disabled={!state.supported}
            set={(v) => act(api.setSetting("keep_override_off", v, state.source.shown))}
          />
          {state.override_contested && <Note warn>{H.keepOffLost}</Note>}
        </Group>
      )}
      <HandheldGroup state={state} act={act} />
      <Group title={A.groups.info}>
        <Row>
          <div className="sl-card sl-kv" style={{ marginTop: 8 }}>
            <span>{H.info.model}</span>
            <span>{state.handheld.code ?? info.model ?? "–"}</span>
            <span>{H.info.bios}</span>
            <span>{info.bios ?? "–"}</span>
            {can.modes && (
              <>
                <span>{H.info.mode}</span>
                <span>{modeNow(state)}</span>
              </>
            )}
            {rails.length > 0 && (
              <>
                <span>{railNames(state, rails)}</span>
                <span>{rails.map((file) => state.power.rails[file] ?? "?").join(" / ")} W</span>
              </>
            )}
            {can.fan && (
              <>
                <span>{H.info.lost}</span>
                <span>{fan.reasserts}</span>
              </>
            )}
          </div>
        </Row>
        {state.chip_temps && (
          <Note>
            {pair(H.info.chip, list(...Object.entries(state.chip_temps).map(([k, v]) => `${k} ${v ?? "?"}`)))}
          </Note>
        )}
        <Note>
          {pair(H.info.os, info.os ?? "–")}
          <br />
          {pair(H.info.kernel, info.kernel ?? "–")}
        </Note>
      </Group>
    </>
  );
}
