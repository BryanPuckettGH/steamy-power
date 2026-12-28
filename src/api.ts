import { callable } from "@decky/api";
import type { Maker } from "./pickwindow";
import type { Found } from "./updatewindow";

export type Num = number | null;

export type Profile = {
  tdp: number;
  gpuMode: string;
  minGpuFrequency: number;
  maxGpuFrequency: number;
  cpuMode: string;
  cpuBoost: boolean;
  powerGovernor: string | null;
  epp: string | null;
  fan: string | null;
  power: string | null;
};

export type Settings = {
  fan_enabled: boolean;
  preset: string;
  steps: number[];
  power_owner: "steamos" | "app";
  sync_fan: boolean;
  gpu_enabled: boolean;
  cpu_enabled: boolean;
  charge_limit: boolean;
  charge_once: boolean;    // up to 100 % this one time, with the limit on
  charge_full: boolean;
  per_game: boolean;
  heat_cap_enabled: boolean;
  keep_override_off: boolean;
  fan_needs_custom: boolean;
  heat_cap_temp: number;
  heat_cap_minutes: number;
  alert_enabled: boolean;
  alert_temp: number;
  switch_level: number;
  save_game: boolean;
  save_game_level: number;
  battery_warning: boolean;
  battery_warning_level: number;
  battery_warning_pause: boolean;
  charger_notice: boolean;
  stream_notice: boolean;
  tuned_on: boolean;       // see fantune.py
  developer: boolean;      // see developer.tsx
  save_dim: boolean;
  save_wifi: boolean;
  save_bluetooth: boolean;
};

export type Finding =
  | { code: "ec_version"; bios: string; ec: string }
  | { code: "other_tool"; name: string }
  | { code: "sensor_hot"; name: string; temp: number; cpu: number };

export type Diagnosis = {
  conclusion: string;
  why?: string;
  findings: Finding[];
  override?: boolean | null;
  firmware_rpm?: Num;
  override_cleared_rpm?: Num;
  override_on_rpm?: Num;
  after_override_rpm?: Num;
  table_1_rpm?: Num;
  table_2_rpm?: Num;
  step?: Num;
  quiet_modes?: string[];
  modes?: Record<string, { rpm?: Num; refused?: boolean; reverted_after?: number; reverted_to?: string }>;
};

export type Fan = {
  status: string;
  driving: boolean;
  requested: Num;
  requested_rpm: Num;
  step: Num;
  gave_up: string | null;
  attempts: number;
  max_attempts: number;
  reasserts: number;
  foreign_table: boolean;
  least?: number[];        // percent for each step, no slower is possible here
  never_slower?: boolean;  // the maker's own speed counts whenever it is faster
  least_hot?: number;      // percent at 80 °C and above, where the maker's own speed is the least
  auto_quieter: boolean;   // measured, compared with the speeds in use
  choice: string;
  guard_temp: number;
  step_temps: number[];
  presets: Record<string, number[]>;
};

export type UpdateFile = { error: string } | { error?: undefined; name: string; path: string; version: string; hash: string };

/** Choices are kept for each of these. */
export type Source = "battery" | "charger" | "always";
export type SwitchBy = "same" | "charger" | "level";

/** Which handheld this is, and what the app can do on it. The panel shows nothing else. */
export type Handheld = {
  id: string | null;
  name: string | null;
  family: string | null;
  code: string | null;
  tested: boolean;
  maker: string;
  works: boolean | null;   // the owner's own answer
  by_hand?: boolean;       // the owner picked it,
  found?: string | null;   // and this is what the app would say
  unfit?: boolean;         // but nothing of it is here
};
/** Null where the app knows how to steer the fan, or that it cannot. */
export type FanTest = {
  locked: string | null;    // why it has to be passed (again). Null: it was
  blocked: string | null;   // why it cannot start right now
  seen: boolean;            // somebody else has steered the fan of such a one
  last: null | {
    running: boolean;
    step: string | null;
    done: number;
    of: number;
    asked: Num;
    passed: boolean;
    why: string | null;     // what ended it early
    restart: boolean;       // something could not be put back
    tried: { way: string; why: string | null; quiet: Num; speeds: number[] }[];
  };
} | null;
export type Can = {
  power: boolean;
  power_missing: boolean;   // this handheld can do it, this version of Linux cannot
  own: boolean;
  watts_missing: boolean;
  full: boolean;
  lights: boolean;
  modes: boolean;
  asked_only: boolean;
  exact: boolean;
  short: Num;
  fan: "chip" | "curve" | null;
  fan_missing: boolean;
  fan_slowest: number;
  fan_program: boolean;
  charge_full: boolean;
  heat_floor: number;
  gpu: boolean;
  cpu: boolean;
};
export type Preset = "indie" | "middle" | "aaa" | "full";

export type Place = { id: string; name: string };
export type Backup = { place: string; name: string; saved_at: number; fits: boolean };

export type State = {
  version: string;
  supported: boolean;
  welcome?: boolean;       // nobody has seen the welcome window on this handheld yet
  asked?: boolean;         // but the other app has asked which one it is
  info: { model: string | null; bios: string | null; os: string | null; kernel: string };
  handheld: Handheld;
  can: Can;
  watts: Partial<Record<Preset, Num>>;   // what each choice stands for, null when nobody knows
  limit: Num;
  limit_ignored: boolean;
  fan_stopped: "broken" | "hot" | null;
  fan_test?: FanTest;
  old_bios?: boolean;
  stays_slow?: "plug" | "nap" | null;    // since it slept, and what frees it
  ec_ok: boolean;
  ec_error: string | null;
  settings: Settings;
  battery: { minutes_left: Num; weak_charger: boolean };
  /** `watts`: measured, into the battery. `deal`: what the charger promised, not what flows. */
  eased: Preset | null;     // fewer watts for a while
  eased_for: "charger" | "stream" | null;
  stream: { on: boolean; offer: StreamOffer | null };
  charging: { plugged: boolean; watts: Num; deal: { kind: "pd" | "usb"; watts: Num } | null; why: string | null; needs: number };
  health: { percent: Num; full_wh: Num; new_wh: Num; cycles: Num };
  battery_test: BatteryTest;
  fan_tune: FanTune | null;      // null: not on this handheld
  cooling_test: CoolingTest | null;      // null: not on this handheld
  sensors: {
    cpu_c?: Num;
    gpu_c?: Num;
    nvme_c?: Num;
    board_c?: Num;
    apu_w?: Num;
    cpu_mhz?: Num;
    control_temp?: Num;
    battery_pct?: Num;
    battery_w?: Num;
    battery_wh?: Num;
    battery_status?: string | null;
    ac_online?: boolean;
  };
  rpm: Num;
  mode: string | null;
  fan: Fan;
  power: {
    status: "ok" | "contested" | "failed" | "low_battery" | "yielded";
    ready: boolean;
    key: string;
    profile: Profile;
    has_game_profile: boolean;
    rails: Record<string, Num>;
    tdp_range: [number, number];
    gpu_range: [number, number];
    full: Record<string, Num>;
    cpu: { governors: string[]; epps: string[]; boost_supported: boolean };
    cap: Num;
    charge_supported: boolean;
    charge_limited: boolean;
  };
  game: { appid: Num; name: string | null };
  stats: { seconds: number; temp_max: Num; temp_avg: Num; above_85_s: number; rpm_max: Num; watts_max: Num };
  conflicts: { name: string; controls: string }[];
  full_speed: boolean | null;
  chip_temps: Record<string, Num> | null;
  report_path: string | null;
  developer: boolean;      // the page with test versions is open to the owner
  is_test: boolean;      // this copy is one
  /** The one long run whose results are sent. `measured`: this model needs none any more. */
  diagnostic: { invite: boolean; measured: boolean; running: boolean; left_s: number; sent: boolean };
  diag: { running: boolean; stage: string | null; done: number; result: Diagnosis | null };
  steamos_mode: string | null;
  mode_change: { was: string | null; by_plugin: boolean; ago: number } | null;
  override_contested: boolean;
  game_mode: "off" | "indie" | "middle" | "aaa" | "full" | "own" | null;
  control: "together" | "separate" | "off";
  legion_button: "left" | "right" | null;
  chip_states: { loud?: string; quiet?: string };
  source: { in_use: Source; shown: Source; follows: boolean; split: boolean; live: boolean; by: SwitchBy };
  /** null: not installed. false: off in Decky. */
  others: Record<Other, boolean | null>;
  out: Other[];            // the ones that are on GitHub already
  kid: { on: boolean; locked: boolean; open_s: number; wait_s: number; forgot: boolean };
  saving: { on: boolean; stopped: boolean; waiting: string[] };
};

/** For the window about a weak charger. `offer.charges`: the battery should fill with those watts. */
export type StreamOffer = { name: Preset; watts: Num };
export type ChargerNotice = State["charging"] & { percent: Num; offer: { name: Preset; watts: number; charges: boolean } | null };

/** One finished battery test, see batterytest.py. `whole`, `lost` and `new_wh` in watt-hours. */
export type BatteryResult = {
  at: number; reason: string; start: number; end: number; used: number; seconds: number; watts: number; slept_s: number; wh: number; volts: [Num, Num];
  fell: [number, number] | null; whole: Num; new_wh: Num; lost: Num; mah: { whole: Num; new: Num; lost: Num }; new_lasts_s: Num;
  percent: Num; steady: boolean | null; rows?: [seconds: number, percent: number, volts: Num, watts: number][];
};
export type BatteryTest = {
  state: "waiting" | "ready" | "running" | null;
  full: boolean;
  unseen: boolean;
  /** Seconds until it switches off, because the test is over and nobody is there. */
  off_s: Num;
  blocked: string | null;
  run: { start: number; end: number; seconds: number; wh: number; left_s: Num; aim_w: number; bright: number;
    /** What is settled. null: this handheld does not have it. */
    set: { screen: boolean | null; fan: boolean | null; power: boolean | null; load: boolean };
  } | null;
  last: BatteryResult | null;
  older: BatteryResult[];
};
export type Timers = Record<string, number>;

/** One finished test of the cooling, see coolingtest.py. `change`: percent worse (or better, below 0) than an earlier one. */
export type CoolingResult = {
  at: number; reason: string; per_watt: number; cleaned: boolean; grade: "good" | "unsure" | "worse" | "bad"; paste: boolean; warm_place: boolean;
  high: { temp: number; watts: number; rpm: Num }; change: Num; than: "clean" | "before" | null; differs: boolean;
};
export type CoolingTest = {
  part: "low" | "high" | null;
  done: number | false;
  ready: Record<string, boolean>;      // the checklist before it starts
  busy: boolean;
  last: { reason: string; result: boolean } | null;      // how the newest one ended, since the app started
  result: CoolingResult | null;
};

/** Fan speeds made for this handheld, see fantune.py. `fan` in percent. */
export type TunedFan = { steps: number[]; points: { watts: number; temp: number; fan: number }[]; hot: boolean; at: number };
export type FanTune = {
  part: "rest" | "light" | "medium" | "heavy" | null;
  last: string | null;      // how the newest one ended, since the app started
  points: TunedFan["points"];      // while it runs: what is known so far
  done: number;
  fan: Num;
  goal: Num;      // the warmest it should get
  watts: Num;      // the average of the last seconds
  idle_w: Num;      // the same while no test runs, for the checklist
  ready: Record<string, boolean>;
  busy: boolean;
  result: TunedFan | null;
  used: boolean;
};

/** Only in test versions, see results.py. */
export type Results = {
  /** `agreed`: they were told that it is sent by itself. `ended`: "finished", or why it stopped. */
  run: { at: number; sent: boolean; agreed: boolean; complete: boolean; ended: string } | null;
  unsent: number;
  recording: boolean;
  busy: boolean;
  error: string | null;
  phone: string | null;      // the address for a phone in the same Wi-Fi
  fetched: boolean;
};

/** What is asked before a test, see QUESTIONS in lab.py. The room in °F. */
export type LabAnswers = { room_f: number; place: string; fan: string; cover: string; cleaned?: boolean };

/** The tests of a test version, see lab.py. */
export type Lab = {
  testing: boolean;
  finishing: boolean;           // the last seconds are still being written down
  test: string | null;          // null while testing: the break before the next one
  part: string | null;
  moving: boolean;              // the page has to show something that moves
  draw: number;                 // or something heavy for the graphics: 0 no, 1 light, 2 heavy
  left_s: number;
  minutes: Record<string, number>;
  done: { test: string; ended: string; points?: TunedFan["points"] }[];
  left: number;                 // tests that did not get their turn in the last run
  numbers: number;
  charger: boolean;
  answers: LabAnswers | null;   // of the last run
  cleaned: { earlier: number | null; marked: boolean | null; result: Cleaned | null };
  watts: Num;
  temp: Num;
  rpm: Num;
};

/** What cleaning the fan changed, see cleaned.py. Pairs are [before, after]. */
export type Cleaned = {
  before: number;
  after: number;
  room_f: [number, number];
  why: string[];                // what makes the two impossible to compare. Then there is no verdict
  verdict: "better" | "worse" | "same" | "unclear" | null;
  bios: boolean;                // it changed in between
  rows: { watts: number; fan: number | null; temp: [number, number]; rpm: [Num, Num]; cut: [boolean, boolean] }[];
  warmer?: number;              // °C, without what the room did
  faster?: number | null;       // percent, the fan
  same_heat?: { watts: number; before: number; now: number; less: boolean } | null;
};

/** The last run on one screen, for a photo. */
export type LabNumbers = {
  at?: number;
  version?: string;
  rows: [test: string, part: string, watts: Num, temp: Num, rpm: Num, battery: Num][];
  profile: TunedFan["points"];
};

/** Our other apps. */
export type Other = "glowy" | "remappy";

export type HistoryPoint = [number, Num, Num, Num];

export const api = {
  getState: callable<[source: Source | null], State>("get_state"),
  getHistory: callable<[], HistoryPoint[]>("get_history"),
  setSetting: callable<[name: keyof Settings, value: unknown, source: Source], boolean>("set_setting"),
  setFanPreset: callable<[name: string, source: Source], boolean>("set_fan_preset"),
  setSteps: callable<[steps: number[], source: Source], boolean>("set_steps"),
  getMakers: callable<[], Maker[]>("get_makers"),
  invited: callable<[], boolean>("invited"),
  welcomed: callable<[], boolean>("welcomed"),
  pickHandheld: callable<[id: string | null], boolean>("pick_handheld"),
  tellWorks: callable<[works: boolean | null], boolean>("tell_works"),
  restartFanProgram: callable<[], boolean>("restart_fan_program"),
  retryFan: callable<[], boolean>("retry_fan"),
  /** "started", why not, or false while Kid Mode is locked. */
  startFanTest: callable<[], string | boolean>("start_fan_test"),
  stopFanTest: callable<[], boolean>("stop_fan_test"),
  setGameMode: callable<[name: string, source: Source], boolean>("set_game_mode"),
  setControl: callable<[how: string, source: Source], boolean>("set_control"),
  setPower: callable<[name: string, source: Source], boolean>("set_power"),
  setEngine: callable<[part: "gpu" | "cpu", value: string, source: Source], boolean>("set_engine"),
  checkUpdate: callable<[now: boolean], Found>("check_update"),
  downloadUpdate: callable<[], UpdateFile>("download_update"),
  labState: callable<[drawing: boolean], Lab>("lab_state"),
  labReport: callable<[], string>("lab_report"),
  markCleaned: callable<[yes: boolean], boolean>("mark_cleaned"),
  labNumbers: callable<[], LabNumbers>("lab_numbers"),
  handOut: callable<[on: boolean], boolean>("hand_out"),
  runTests: callable<[which: string, answers: LabAnswers, agreed: boolean], string | false>("run_tests"),
  stopTests: callable<[], boolean>("stop_tests"),
  resultsState: callable<[], Results>("results_state"),
  sendResults: callable<[note: string], boolean>("send_results"),
  checkTestVersion: callable<[], { version: string; about: string[]; error?: undefined } | { error: string }>("check_test_version"),
  downloadVersion: callable<[which: "test" | "stable"], UpdateFile>("download_version"),
  downloadOther: callable<[which: Other], UpdateFile>("download_sister"),
  startDiagnosis: callable<[], string>("start_diagnosis"),
  stopDiagnosis: callable<[], boolean>("stop_diagnosis"),
  setFullSpeed: callable<[on: boolean], boolean>("set_full_speed"),
  setProfileValue: callable<[field: keyof Profile, value: unknown, source: Source], boolean>("set_profile_value"),
  resetGameProfile: callable<[source: Source], boolean>("reset_game_profile"),
  setRunningGame: callable<[appid: Num, name: string | null], boolean>("set_running_game"),
  resetStats: callable<[], boolean>("reset_stats"),
  setSwitch: callable<[by: SwitchBy], boolean>("set_switch"),
  stopSaving: callable<[], boolean>("stop_saving"),
  kidSetup: callable<[pin: string], boolean>("kid_setup"),
  kidUnlock: callable<[secret: string], { how: "open" | "wrong" | "wait"; wait_s: number; forgot: boolean }>("kid_unlock"),
  kidLock: callable<[], boolean>("kid_lock"),
  kidOff: callable<[], boolean>("kid_off"),
  getBackups: callable<[], { places: Place[]; backups: Backup[] }>("get_backups"),
  saveBackup: callable<[place: string, name: string], string | null>("save_backup"),
  restoreBackup: callable<[place: string, name: string], boolean>("restore_backup"),
  deleteBackup: callable<[place: string, name: string], boolean>("delete_backup"),
  followOther: callable<[source: Source], boolean>("follow_other"),
  saveReport: callable<[], string>("save_report"),
  warningBeat: callable<[number: number, covers: boolean], { percent: Num; plugged: boolean; weak?: boolean; paused: boolean } | null>("warning_beat"),
  warningRead: callable<[number: number], boolean>("warning_read"),
  prepareBatteryTest: callable<[], string | false>("prepare_battery_test"),
  startBatteryTest: callable<[], string | false>("start_battery_test"),
  keepOn: callable<[], boolean>("keep_on"),
  batteryTestSeen: callable<[], boolean>("battery_test_seen"),
  stopBatteryTest: callable<[], boolean>("stop_battery_test"),
  batteryTestTimers: callable<[timers: Timers | null, keep: boolean], { awake: boolean; timers: Timers | null }>("battery_test_timers"),
  startFanTune: callable<[], string | false>("start_fan_tune"),
  stopFanTune: callable<[], boolean>("stop_fan_tune"),
  useTuned: callable<[yes: boolean, source: Source], boolean>("use_tuned"),
  startCoolingTest: callable<[], string | false>("start_cooling_test"),
  stopCoolingTest: callable<[], boolean>("stop_cooling_test"),
  coolingCleaned: callable<[yes: boolean], boolean>("cooling_cleaned"),
  ease: callable<[], boolean>("ease"),
  easeStream: callable<[], boolean>("ease_stream"),
  stopEasing: callable<[], boolean>("stop_easing"),
  tryWarning: callable<[], boolean>("try_warning"),
  onSuspend: callable<[], boolean>("on_suspend"),
  onResume: callable<[], boolean>("on_resume"),
};
