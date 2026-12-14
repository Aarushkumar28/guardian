export const areas = [
  "Risk Desk",
  "Marketplace",
  "Trading Bot",
  "Activity",
] as const;
export type Area = (typeof areas)[number];
