// UI configuration and frozen request-contract values, never simulated results.
export const ZERO = 0,
  ONE = 1,
  PERCENT = 100;
export const POLL_MS = 1000,
  RECONNECT_MS = 1000,
  INVALIDATE_MS = 250;
export const SPEEDS = [1, 2, 5, 10, 20] as const;
export const MULTIPLIERS = [1, 1.25, 1.5, 2] as const;
export const DEFAULT_MULTIPLIER = 2;
export const SUPPORTED_ALLOCATION = 50000;
export const PRESETS = [
  "calm_to_spike",
  "long_run",
  "volmageddon_2018",
  "covid_march_2020",
] as const;
export const CHART = { width: 800, height: 190, marketHeight: 350, padding: 24 };
export const CHART_COLORS = {
  background: "#fdfefc",
  text: "#4e5d63",
  grid: "#d7dfdc",
  border: "#d7dfdc",
  primary: "#23596c",
  secondary: "#24566a",
  marker: "#1f2b32",
};

export const MAX_NOTE_LENGTH = 500;

export const CACHE_STALE_MS = 10000;

export const TIME_UNITS = { millisecondsPerSecond: 1000 };
export const DEFAULT_PAPER_SIZE = "0.001";

export const FIT_SAME_BET = 0.6;
