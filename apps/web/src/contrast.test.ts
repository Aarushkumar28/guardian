import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
// Standard sRGB relative-luminance contrast; UI colors only, no risk calculations.
function luminance(hex: string) {
  const channels = hex
    .match(/\w\w/g)!
    .map((x) => parseInt(x, 16) / 255)
    .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
}
const css = readFileSync("src/index.css", "utf8");
function themeColor(token: string) {
  const match = css.match(new RegExp(`--${token}:\\s*#([\\da-f]{6});`, "i"));
  if (!match) throw new Error(`Missing theme token ${token}`);
  return match[1];
}
const pairs = [
  ["green status", "positive", "positive-wash"],
  ["amber status", "warning", "warning-wash"],
  ["red status and kill switch", "negative", "negative-wash"],
  ["selected candidate", "blue", "blue-wash"],
  ["selected navigation", "accent", "accent-wash"],
  ["muted body text", "muted", "paper"],
  ["primary button", "panel", "ink"],
];
it.each(pairs)(
  "%s text palette exceeds the normal-text contrast threshold",
  (_name, foreground, background) => {
    const values = [
      luminance(themeColor(foreground)),
      luminance(themeColor(background)),
    ].sort((a, b) => b - a);
    expect((values[0] + 0.05) / (values[1] + 0.05)).toBeGreaterThanOrEqual(4.5);
  },
);
