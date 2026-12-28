import { Focusable, PanelSection, Router, staticClasses } from "@decky/ui";
import { addEventListener, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useCallback, useEffect, useRef, useState } from "react";
import { FaBatteryThreeQuarters, FaChartArea, FaChevronRight, FaFan, FaSlidersH, FaStethoscope } from "react-icons/fa";
import { version as BUILT } from "../package.json";
import { openAbout, openWeb, OtherApps } from "./about";
import { api, type ChargerNotice, type HistoryPoint, type Source, type State, type StreamOffer } from "./api";
import { letGo, syncAwake } from "./awake";
import { closeBattery, openBattery, testNews } from "./batterypage";
import { MainChoice, SourceChoice, SwitchChoice } from "./choices";
import { closeCooling, coolingNews } from "./coolingtest";
import { closeTune, tuneNews } from "./fantune";
import { CoffeeCard } from "./coffee";
import { DeveloperRow } from "./developer";
import { closeDiagnostic, diagnosticNews, DiagnosticRow, openDiagnostic, showDiagnostic } from "./diagnostic";
import { Hero } from "./hero";
import { KidBanner, openKid } from "./kid";
import { showPage, TestPage } from "./lab";
import { SteamyLogo } from "./logo";
import { Newcomer } from "./newcomer";
import { closeCharger, openCharger } from "./weakcharger";
import { canCover, closeWarning, openWarning } from "./lowbattery";
import { closeStream, openStream } from "./stream";
import { engineChanged } from "./power";
import { oneName, running, useSituation } from "./rename";
import { AdvancedSection, BatterySection, HelpSection, HistorySection } from "./sections";
import { chargeVerdict, conflict, helpHint, noPower, num, slowVerdict, stoppedToast } from "./say";
import { T } from "./strings";
import { ACCENT, Styles } from "./styles";
import { isOldPage, justUpdated, replaceOldPage, RestartPage, SafePage, useUpdate } from "./update";
import { Note, Row, Section, VerdictBox, type Act } from "./ui";
import { openWelcome } from "./welcome";

const OLD_NAME = "Steamy Legion";
let greeted = false;   // once per start of Steam, also when somebody left the window without an answer

/** An update would end a test, and its result opens a window of its own. */
const testing = ({ battery_test: b, cooling_test: c, fan_tune: f, diagnostic: d }: State) => d.running || b.unseen || b.state !== null || b.off_s != null || !!c?.part || !!f?.part;

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const tick = useRef(0);
  const view = useRef<Source | null>(null);   // null: the choices in use, also when the charger goes in or out
  const situation = useSituation();
  // One window at a time, and none for somebody who can't use it because of Kid Mode.
  const update = useUpdate(!!state && !state.welcome && !greeted && !state.kid.locked && !testing(state) && !isOldPage(state.version) && situation === "one");
  const refresh = useCallback(async () => {
    try {
      const asked = view.current;
      const next = await api.getState(asked);
      if (asked === view.current) setState(next);
      if (tick.current++ % 2 === 0) setHistory(await api.getHistory());
      return next;
    } catch (e) {
      console.error("Steamy Power: refresh failed", e);
      return null;
    }
  }, []);
  const greet = !!state?.welcome && !state.kid.locked && !isOldPage(state.version);
  useEffect(() => {
    if (!greet || !state || greeted) return;
    greeted = true;
    openWelcome(state, refresh);
  }, [greet]);
  // Once per handheld, and never on top of another window. An update comes first: the newest version asks better.
  const invite = !!state && state.diagnostic.invite && !state.is_test && !state.welcome && !state.kid.locked && !testing(state) && !isOldPage(state.version) && situation === "one";
  useEffect(() => {
    if (!invite || !state) return;
    const timer = setTimeout(() => {
      if (greeted) return;
      greeted = true;
      openDiagnostic(state);
      void api.invited();
    }, 1500);
    return () => clearTimeout(timer);
  }, [invite]);
  // A battery test that ended with nobody there.
  const found = !!state && !state.welcome && !isOldPage(state.version) && state.battery_test.unseen && state.battery_test.off_s == null;
  useEffect(() => {
    if (found && state) openBattery(state, "test");
  }, [found]);
  useEffect(() => {
    void refresh();
    const timer = setInterval(refresh, 1000);
    return () => clearInterval(timer);
  }, [refresh]);
  const show = (source: Source) => {
    view.current = source === state?.source.in_use ? null : source;
    void refresh();
  };
  const act: Act = async (p) => {
    try {
      // Locked by Kid Mode: the backend said no, so ask for the PIN.
      if ((await p) === false && state?.kid.locked) openKid("unlock", state, () => void refresh());
    } catch (e) {
      console.error("Steamy Power: action failed", e);
    }
    await refresh();
  };

  if (situation !== "one") {
    return (
      <div className="sl">
        <Styles />
        <PanelSection>
          <Note warn={situation === "stuck"}>{T.renamed[situation]}</Note>
        </PanelSection>
      </div>
    );
  }
  if (!state || isOldPage(state.version)) {
    return (
      <div className="sl">
        <Styles />
        <PanelSection>
          {state ? <RestartPage text={T.update.reopen(state.version)} /> : <Note>{T.loading}</Note>}
        </PanelSection>
      </div>
    );
  }
  if (state.is_test) return <TestPage state={state} act={act} />;
  const percent = state.sensors.battery_pct;
  const locked = state.kid.locked ? "sl-locked" : undefined;
  const about = () => openAbout(state);
  const visit = () => openWeb(T.credit.link);
  return (
    <div className="sl">
      <Styles />
      <PanelSection>
        <KidBanner state={state} act={act} />
        {state.diagnostic.running && <DiagnosticRow state={state} />}
        <DeveloperRow state={state} />
        {update.available && update.ui}
        <Hero state={state} act={act} />
        {state.conflicts.map((c) => (
          <Note key={c.name} warn>
            {conflict(c.name, c.controls)}
          </Note>
        ))}
        {state.fan.foreign_table && <Note warn>{T.foreignTable}</Note>}
        <Newcomer state={state} act={act} />
        {state.supported && !state.can.power && !state.handheld.unfit && (
          <Row>
            <div style={{ marginTop: 10 }}>
              <VerdictBox v={noPower(state)} />
            </div>
          </Row>
        )}

        {(state.can.power || state.can.fan) && (
          <div className={locked}>
            <SourceChoice state={state} show={show} act={act} />
            {/* The key: a slider that still has to save does so before the other choices are shown. */}
            <MainChoice key={state.source.shown} state={state} act={act} refresh={refresh} />
            <SwitchChoice state={state} act={act} />
          </div>
        )}

        <Section id="battery" icon={<FaBatteryThreeQuarters />} title={T.battery.title} hint={percent != null ? `${percent}%` : undefined}>
          <div className={locked}>
            <BatterySection state={state} act={act} />
          </div>
        </Section>
        <Section id="stats" icon={<FaChartArea />} title={T.stats.title}>
          <HistorySection state={state} history={history} act={act} />
        </Section>
        <Section id="help" icon={<FaStethoscope />} title={T.help.title} hint={helpHint(state)}>
          <HelpSection state={state} act={act} refresh={refresh} />
        </Section>
        <Section
          id="advanced"
          icon={<FaSlidersH />}
          title={T.advanced.title}
          hint={state.control === "separate" && engineChanged(state) ? T.advanced.changed : undefined}
        >
          <div className={locked}>
            <AdvancedSection key={state.source.shown} state={state} act={act} />
          </div>
        </Section>
        {!update.available && update.ui}
        <Row>
          <OtherApps state={state} />
        </Row>
        <Row>
          <Focusable className="sl-sec-head sl-sec" onActivate={about} onClick={about}>
            <span className="sl-sec-title">
              <SteamyLogo size={24} />
              {T.about.title}
            </span>
            <span className="sl-sec-hint">
              {state.version}
              <FaChevronRight size={11} />
            </span>
          </Focusable>
        </Row>
        <Row>
          <Focusable className="sl-credit" onActivate={visit} onClick={visit}>
            {T.credit.by}
            <small>{T.credit.link}</small>
          </Focusable>
        </Row>
        {running === OLD_NAME && (
          <Row>
            <div className="sl-note" style={{ textAlign: "center" }}>{T.renamed.list}</div>
          </Row>
        )}
        <Row>
          <CoffeeCard />
        </Row>
      </PanelSection>
    </div>
  );
}

function runningGame(): { appid: number | null; name: string | null } {
  try {
    const app = Router.MainRunningApp;
    return app ? { appid: Number(app.appid), name: app.display_name ?? null } : { appid: null, name: null };
  } catch {
    return { appid: null, name: null };
  }
}

export default definePlugin(() => {
  const icon = <FaFan />;
  const onHot = addEventListener<[temp: number]>("temp_alert", (t) => {
    toaster.toast({ title: T.name, body: T.toast.hot(Math.round(t)), icon });
  });
  const onStopped = addEventListener<[temp: number | null, why?: string]>("fan_stopped_hot", (t, why) => {
    toaster.toast({ title: T.name, body: stoppedToast(t, why), icon, duration: 10000 });
  });
  const onRunsAgain = addEventListener<[]>("fan_runs_again", () => {
    toaster.toast({ title: T.name, body: T.toast.runsAgain, icon });
  });
  const onWeak = addEventListener<[notice: ChargerNotice]>("charger_notice", (notice) => {
    if (canCover || runningGame().appid == null) return openCharger(notice);
    const v = chargeVerdict(notice);      // a window could lie behind the game
    if (v) toaster.toast({ title: v.text, body: v.detail, icon, duration: 15000 });
  });
  const onStream = addEventListener<[offer: StreamOffer]>("stream_notice", (offer) => {
    if (canCover) return openStream(offer);
    toaster.toast({ title: T.stream.title, body: T.stream.toast, icon, duration: 15000 });
  });
  const onSlow = addEventListener<[cure: string]>("slow_after_sleep", (cure) => {
    const { text, detail } = slowVerdict(cure);
    toaster.toast({ title: text, body: detail, icon, duration: 12000 });
  });
  const onCalmed = addEventListener<[worked: boolean, before: number, now: number]>("fan_calmed", (worked, before, now) => {
    toaster.toast({ title: T.name, body: worked ? T.toast.calmed(num(before), num(now)) : T.toast.notCalmed(num(now)), icon, duration: 10000 });
  });
  const onCharged = addEventListener<[]>("charged_once", () => {
    toaster.toast({ title: T.name, body: T.toast.chargedOnce, icon });
  });
  const onDiagnosis = addEventListener<[conclusion: string]>("diagnosis_done", () => {
    toaster.toast({ title: T.name, body: T.toast.diagnosis, icon });
  });
  const onFanTest = addEventListener<[passed: boolean, restart: boolean]>("fan_test_done", (passed, restart) => {
    const F = T.fanTest;
    toaster.toast({ title: F.title, body: restart ? F.restart : passed ? F.toastPassed : F.toastFailed, icon, duration: restart ? 20000 : 5000 });
  });
  const onFollowed = addEventListener<[choice: string]>("mode_followed", (c) => {
    toaster.toast({ title: T.name, body: T.modes.followed(T.modes.names[c] ?? c), icon });
  });
  const onEmpty = addEventListener<[percent: number | null, number: number]>("battery_empty", openWarning);
  const onTest = addEventListener<[news: string]>("battery_test", (news) => {
    testNews(news, (body) => toaster.toast({ title: T.batteryTest.title, body, icon, duration: 15000 })).catch((e) => console.error("Steamy Power: battery test", e));
  });
  const onCooling = addEventListener<[news: string]>("cooling_test", (news) => {
    coolingNews(news, (body) => toaster.toast({ title: T.coolingTest.title, body, icon, duration: 15000 }));
  });
  const onTune = addEventListener<[news: string]>("fan_tune", (news) => {
    tuneNews(news, (body) => toaster.toast({ title: T.fanTune.title, body, icon, duration: 15000 }));
  });
  const onLab = addEventListener<[news: string]>("lab", () => void syncAwake());
  const onLabPage = addEventListener<[open: boolean]>("lab_page", (wanted) => {
    if (BUILT.includes("-")) showPage(wanted);
    else if (wanted) showDiagnostic();
  });
  const onDiagnostic = addEventListener<[news: string]>("diagnostic", (news) => {
    if (!BUILT.includes("-")) diagnosticNews(news, (body) => toaster.toast({ title: T.name, body, icon, duration: 15000 }));
  });
  const awakeTimer = setTimeout(syncAwake, 5000);      // a test may have ended while Steam was closed
  const onSaving = addEventListener<[percent: number]>("saving_started", (percent) => {
    toaster.toast({ title: T.toast.savingTitle(percent), body: T.toast.saving, icon, duration: 10000 });
  });
  const onGaveUp = addEventListener<[reason: string]>("fan_gave_up", () => {
    toaster.toast({ title: T.toast.gaveUpTitle, body: T.toast.gaveUp, icon });
  });

  // Follow the running game while the menu is closed. Steam sometimes reports "no
  // game" for a few seconds, so a game counts as closed after 10 seconds without it.
  let last: number | null | undefined;
  let missing = 0;
  const gameTimer = setInterval(() => {
    const g = runningGame();
    if (g.appid == null && last != null && ++missing < 5) return;
    missing = 0;
    if (g.appid === last) return;
    api.setRunningGame(g.appid, g.name).then(
      () => (last = g.appid),
      (e) => console.error("Steamy Power: game change failed", e),
    );
  }, 2000);

  const updated = justUpdated();
  const stopReplacing = replaceOldPage((replaced) => {
    if (updated || replaced) toaster.toast({ title: T.name, body: T.update.done(BUILT), icon });
  });

  const stopTidying = oneName(T.name, OLD_NAME);
  const hooks: { unregister: () => void }[] = [];
  try {
    type Register = (cb: () => void) => { unregister: () => void };
    const sys = (window as unknown as { SteamClient?: { System?: Record<string, Register | undefined> } }).SteamClient?.System;
    const a = sys?.RegisterForOnSuspendRequest?.(() => void api.onSuspend());
    const b = sys?.RegisterForOnResumeFromSuspend?.(() => void api.onResume());
    for (const h of [a, b]) if (h) hooks.push(h);
  } catch (e) {
    console.warn("Steamy Power: no sleep hooks, the backend detects waking up by itself", e);
  }

  return {
    name: T.name,
    titleView: (
      <div className={staticClasses.Title} style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <span style={{ color: ACCENT, display: "inline-flex" }}>{icon}</span>
        {T.name}
      </div>
    ),
    content: (
      <SafePage>
        <Content />
      </SafePage>
    ),
    icon,
    onDismount() {
      removeEventListener("temp_alert", onHot);
      removeEventListener("fan_gave_up", onGaveUp);
      removeEventListener("diagnosis_done", onDiagnosis);
      removeEventListener("fan_test_done", onFanTest);
      removeEventListener("mode_followed", onFollowed);
      removeEventListener("saving_started", onSaving);
      removeEventListener("battery_empty", onEmpty);
      closeWarning();
      removeEventListener("battery_test", onTest);
      clearTimeout(awakeTimer);
      closeBattery();
      removeEventListener("cooling_test", onCooling);
      closeCooling();
      removeEventListener("fan_tune", onTune);
      removeEventListener("lab", onLab);
      removeEventListener("lab_page", onLabPage);
      removeEventListener("diagnostic", onDiagnostic);
      closeDiagnostic();
      closeTune();
      letGo();
      removeEventListener("fan_stopped_hot", onStopped);
      removeEventListener("fan_runs_again", onRunsAgain);
      removeEventListener("charger_notice", onWeak);
      closeCharger();
      removeEventListener("stream_notice", onStream);
      closeStream();
      removeEventListener("charged_once", onCharged);
      removeEventListener("fan_calmed", onCalmed);
      removeEventListener("slow_after_sleep", onSlow);
      clearInterval(gameTimer);
      stopReplacing();
      stopTidying();
      hooks.forEach((h) => h.unregister());
    },
  };
});
