import { ButtonItem, PanelSection } from "@decky/ui";
import { Component, useEffect, useState, type ReactNode } from "react";
import { api, type Other, type State } from "./api";
import { tellJokes, type DeckyEvents } from "./funny";
import { SteamyLogo } from "./logo";
import { running } from "./rename";
import { T } from "./strings";
import { ACCENT, ACCENT_SOFT } from "./styles";
import { version as BUILT } from "../package.json";
import CHANGES from "../changes.json";
import { Note, Row } from "./ui";
import { isSkipped, offerUpdate, openUpdateWindow, type UpdateApp } from "./updatewindow";

const INSTALL = 0; // Decky's numbers for its install window
const UPDATE = 2;

/** Decky's own installer, the one behind its store. It asks for confirmation, swaps
 * the files and restarts only this plugin. It is not an official plugin API. */
type DeckyBackend = DeckyEvents & { call: (route: string, ...args: unknown[]) => Promise<unknown> };

async function install(other?: Other, which?: "test" | "stable"): Promise<string | null> {
  const file = await (other ? api.downloadOther(other) : which ? api.downloadVersion(which) : api.downloadUpdate());
  if (file.error !== undefined) return explain(file.error);
  const decky = (window as unknown as { DeckyBackend?: DeckyBackend }).DeckyBackend;
  if (!decky?.call) return T.update.failed;
  const hush = tellJokes(decky, file.name, () => deckyState()?.publicState().plugins.some((p) => p.name === file.name && p.version === file.version) ?? true);
  try {
    await decky.call("utilities/install_plugin", `file://${file.path}`, file.name, file.version, file.hash, other ? INSTALL : UPDATE);
  } catch (e) {
    hush();
    throw e;
  }
  return null;
}

/** For the developer page: a test version, or back to the normal one. */
export const installVersion = (which: "test" | "stable") => install(undefined, which);

type Loaded = { name: string; version?: string };
type DeckyState = {
  publicState: () => { activePlugin: Loaded | null; plugins: Loaded[] };
  setActivePlugin: (name: string) => void;
  closeActivePlugin: () => void;
};

const deckyState = () => (window as unknown as { DeckyPluginLoader?: { deckyState?: DeckyState } }).DeckyPluginLoader?.deckyState;

/** The names our other apps had before. A copy can have its old one until Decky starts again. */
const BEFORE: Partial<Record<Other, string>> = { glowy: "Glowy Legion" };
/** The ones that are installed or can be. */
export const others = (state: State) =>
  (Object.keys(T.others.names) as Other[]).filter((o) => state.out.includes(o) || state.others[o] !== null);

/** Shows another app's page in Decky. False: it is not running. */
function openOther(other: Other): boolean {
  try {
    const state = deckyState();
    const name = [T.others.names[other], BEFORE[other]].find((n) => state?.publicState().plugins.some((p) => p.name === n));
    if (!state || !name) return false;
    state.setActivePlugin(name);
    return true;
  } catch (e) {
    console.warn("Steamy Power: could not open the other app", e);
    return false;
  }
}

/** "Get it" or "Open" for another app. `before` makes room for what opens. */
export function useOther(other: Other, installed: boolean | null, before?: () => void) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const S = T.others;
  const press = async () => {
    if (busy || installed === false) return;
    if (installed) {
      before?.();
      if (!openOther(other)) setNote(S.notOpen);
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      const problem = await install(other);
      if (problem) setNote(problem);
      else before?.();      // Decky's own window takes over
    } catch (e) {
      console.error("Steamy Power: install failed", e);
      setNote(T.update.failed);
    }
    setBusy(false);
  };
  return { press: () => void press(), note, label: busy ? S.busy : installed === null ? S.get : installed ? S.open : S.off };
}

/** Decky keeps showing the old page after an update, even when the menu is closed and
 * opened again. The new version calls this when it loads: if the old page is open, it is
 * closed first, which also clears an error it may show, and the new one is opened. */
export function replaceOldPage(done: (replaced: boolean) => void, tries = 20) {
  let again: ReturnType<typeof setTimeout> | undefined;
  const timer = setInterval(() => {
    let replaced = false;
    try {
      const state = deckyState();
      const { activePlugin, plugins } = state?.publicState() ?? { activePlugin: null, plugins: [] };
      const mine = plugins.find((p) => p.name === running);
      const old = activePlugin?.name === running;
      if (state && old && mine && mine !== activePlugin) {
        state.closeActivePlugin();
        replaced = true;
        again = setTimeout(() => state.setActivePlugin(running), 200);
      } else if (old && --tries > 0) return;   // the new page is not in Decky's list yet
    } catch (e) {
      console.warn("Steamy Power: could not replace the old page", e);
    }
    clearInterval(timer);
    done(replaced);
  }, 500);
  return () => {
    clearInterval(timer);
    clearTimeout(again);
  };
}

/** True once after each update, on the first start of the new version. */
export function justUpdated(): boolean {
  const key = "steamy-legion-version";     // the first name of the app, so that no update is missed
  try {
    const before = localStorage.getItem(key);
    localStorage.setItem(key, BUILT);
    return before !== null && before !== BUILT;
  } catch {
    return false;
  }
}

function restartSteam() {
  type User = { StartRestart?: (force: boolean) => void };
  (window as unknown as { SteamClient?: { User?: User } }).SteamClient?.User?.StartRestart?.(false);
}

/** Instead of the panel, when only a restart helps. */
export const RestartPage = ({ text }: { text: string }) => (
  <>
    <Note warn>{text}</Note>
    <Row>
      <ButtonItem layout="below" description={T.update.restartHelp} onClick={restartSteam}>
        {T.update.restart}
      </ButtonItem>
    </Row>
  </>
);

/** A test version can be broken in any way, so the way out does not need the rest of the page. */
export function BackToStable() {
  const [note, setNote] = useState<string | null>(null);
  const go = () => {
    setNote("Getting the normal version...");
    installVersion("stable").then(setNote, () => setNote(T.update.failed));
  };
  return (
    <Row>
      <ButtonItem layout="below" description={note ?? "Your settings come back as they were before the tests."} onClick={go}>
        Back to the normal version
      </ButtonItem>
    </Row>
  );
}

/** Send report with nothing around it that could break. */
export function SendOnly() {
  const [note, setNote] = useState<string | null>(null);
  const [left, setLeft] = useState(0);
  const [testing, setTesting] = useState(false);
  useEffect(() => {
    let here = true;
    const look = async () => {
      const r = await api.resultsState().catch(() => null);
      if (!here || !r) return;
      setLeft(r.unsent);
      setTesting(r.recording);
      if (r.busy) setNote("Sending...");
      else if (r.error) setNote("It could not be sent. Check the Wi-Fi and press it again.");
      else if (r.unsent === 0) setNote((v) => (v === null ? null : "It is sent. Thank you!"));
    };
    void look();
    const timer = setInterval(() => void look(), 1000);
    return () => {
      here = false;
      clearInterval(timer);
    };
  }, []);
  if (testing) return <Note>The test is still running, also without this page. Leave the handheld alone. When it is done, Send report appears here.</Note>;
  if (!left && note === null) return null;
  return (
    <Row>
      <ButtonItem layout="below" disabled={!left} description={note ?? "The results are saved on this handheld."} onClick={() => void api.sendResults("")}>
        Send report
      </ButtonItem>
    </Row>
  );
}

/** Keeps a mistake in our own screens away from Decky's error page, whose buttons
 * include removing the plugin. */
export class SafePage extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError() {
    return { broken: true };
  }
  componentDidCatch(e: unknown) {
    console.error("Steamy Power: the page could not be shown", e);
  }
  render() {
    return this.state.broken ? (
      <PanelSection>
        {BUILT.includes("-") && (
          <>
            <SendOnly />
            <Row>
              <ButtonItem layout="below" description="Nothing is lost by that." onClick={() => this.setState({ broken: false })}>
                Show the page again
              </ButtonItem>
            </Row>
          </>
        )}
        <RestartPage text={T.update.broken} />
        {BUILT.includes("-") && <BackToStable />}
      </PanelSection>
    ) : (
      this.props.children
    );
  }
}

/** The backend is newer than these screens: the page above was not replaced. */
export const isOldPage = (running: string) => /^\d+\.\d+\.\d+(-alpha\.\d+)?$/.test(running) && running !== BUILT;

export const explain = (error: string) => T.update.errors[error] ?? T.update.failed;

const UPDATES: UpdateApp = {
  name: T.name,
  version: BUILT,
  logo: <SteamyLogo size={52} />,
  accent: ACCENT,
  accentSoft: ACCENT_SOFT,
  history: CHANGES,
  check: () => api.checkUpdate(true),
  install: () => install(),
  explain,
};

/** At the top when there is a new version, otherwise a quiet button at the bottom. Both
 * open the same window, and with `offer` it also comes by itself. */
export function useUpdate(offer: boolean) {
  const [latest, setLatest] = useState<string | null>(null);
  const onSkip = () => setLatest(null);
  useEffect(() => {
    let here = true;
    let again: ReturnType<typeof setTimeout> | undefined;
    // Right after sleep there is often no Wi-Fi yet, so one try is not enough. Not for longer than
    // a minute: later, a window that comes by itself would only be in the way.
    const look = async (tries: number) => {
      const r = await api.checkUpdate(false).catch(() => null);
      if (!here) return;
      if (r) setLatest(r.available && !isSkipped(T.name, r.latest) ? r.latest : null);
      if ((!r || r.error) && tries > 1) again = setTimeout(() => void look(tries - 1), 10_000);
    };
    void look(6);
    return () => {
      here = false;
      clearTimeout(again);
    };
  }, []);
  useEffect(() => {
    if (!offer || latest === null) return;
    let here = true;
    void offerUpdate({ ...UPDATES, onSkip }, latest, () => here);
    return () => void (here = false);
  }, [offer, latest]);
  return {
    available: latest !== null,
    ui: (
      <Row>
        <ButtonItem layout="below" onClick={() => openUpdateWindow({ ...UPDATES, onSkip })}>
          {latest === null ? T.update.check : T.update.install(latest)}
        </ButtonItem>
      </Row>
    ),
  };
}
