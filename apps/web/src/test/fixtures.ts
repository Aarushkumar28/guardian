import type {
  Budget,
  Collisions,
  Intervention,
  Portfolio,
  Rank,
  Settings,
} from "../api/types";
export function fixtures() {
  const settings: Settings = {
    simulated: true,
    kill_switch: false,
    enforcement_mode: "suggest",
    preauth_max_reduction_pct: 20,
    paused_entries: [],
  };
  const portfolio: Portfolio = {
    simulated: true,
    run_id: "test-run",
    tick_index: 100,
    ts: "2026-01-30T06:00:00+00:00",
    ladder_level: "red",
    book: {
      es95: 4331,
      var95: 3000,
      ci_low: 4000,
      ci_high: 4700,
      confidence: "HIGH",
      coverage_valid: true,
      coverage_note: "grid included",
      k: 6007,
      warnings: [],
    },
    strategies: [
      {
        id: "A",
        label: "A",
        budget: 1066,
        used: 2008,
        utilisation: 1.88,
        level: "red",
        is_manual: false,
        allocation: null,
        allocation_note: "unspecified",
        position_count: 2,
        gross_notional: 95000,
      },
      {
        id: "MANUAL",
        label: "MANUAL",
        budget: 1066,
        used: 1100,
        utilisation: 1.03,
        level: "red",
        is_manual: true,
        allocation: null,
        allocation_note: "unspecified",
        position_count: 1,
        gross_notional: 9500,
      },
    ],
  };
  const pair = {
    a: "A",
    b: "C",
    rho_calm: 0.99,
    rho_stress: 0.96,
    jump: -0.03,
    rho_calm_ci: [0.98, 0.998] as [number, number],
    rho_stress_ci: [0.94, 0.98] as [number, number],
    jump_ci: [-0.05, -0.01] as [number, number],
    n_calm: 54,
    n_normal: 35,
    n_stress: 60,
    low_confidence: false,
    headline_eligible: true,
    score: 0.97,
    reason: "Computed test fixture",
  };
  const collisions: Collisions = {
    simulated: true,
    empirical: [
      { ...pair, method: "empirical" },
      {
        ...pair,
        a: "B",
        b: "C",
        n_calm: 5,
        n_stress: 9,
        low_confidence: true,
        headline_eligible: false,
      },
    ],
    structural: [
      {
        ...pair,
        method: "structural",
        n_calm: null,
        n_normal: null,
        n_stress: null,
        low_confidence: null,
        headline_eligible: false,
      },
    ],
    structural_as_of: portfolio.ts,
    source_history_days: { calm: 30, normal: 20, stress: 10 },
  };
  const rank: Rank = {
    simulated: true,
    items: ["E", "D", "C"].map((id, i) => ({
      simulated: true,
      candidate_id: id,
      rank: i + 1,
      allocation: 50000,
      es_before: 206,
      es_after: 300 + i,
      delta_usd: 94 + i,
      delta_pct: null,
      pct_suppressed: true,
      collisions: [{ ...pair, method: "structural" }],
      model_limitation: id === "D",
      model_limitation_note:
        id === "D"
          ? "Static engine cannot represent trend-following convexity"
          : "",
      shock_replay: [
        {
          simulated: true,
          day: "2026-01-26",
          loss_without: 4471,
          loss_with: 3500,
        },
      ],
    })),
  };
  const item: Intervention = {
    simulated: true,
    id: "proposal-test",
    run_id: "test-run",
    tick_index: 100,
    kind: "scale",
    strategy_id: "A",
    status: "proposed",
    level: "red",
    explanation: "A: scale; 2008 of 1066 USD of ES95 contribution.",
    explanation_source: "template",
    facts: { used: 2008, budget: 1066, es95: 4331 },
    decision_note: "",
  };
  const budget: Budget = {
    simulated: true,
    multiplier: 2,
    total_budget: 3199,
    strategies: portfolio.strategies,
    lead_time: [
      {
        episode_start: "2026-01-05",
        peak_loss_day: "2026-01-26",
        amber: null,
        red: { ts: portfolio.ts, hours_before_peak_close: -78 },
      },
    ],
    lead_time_note: "api_derived",
  };
  return {
    settings,
    portfolio,
    collisions,
    rank,
    item,
    budget,
    replay: {
      simulated: true as const,
      run_id: "test-run",
      preset: "calm_to_spike",
      tick_index: 100,
      status: "paused" as const,
      speed: 1,
    },
  };
}
