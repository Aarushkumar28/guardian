import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
// These are DOM namespace identifiers and React diagnostic text, not resources.
// The chart attribution is a user-selected navigation link, not a runtime load.
// Direct fetch/resource uses still fail below, including this exact origin.
const identifiers = [
  "http://www.w3.org/",
  "https://react.dev/errors/",
  "https://www.tradingview.com/?utm_medium=lwc-link&utm_campaign=lwc-chart",
];
export function externalReferences(source) {
  // License comments are inert text, not resource origins.
  source = source.replace(/\/\*[\s\S]*?\*\//g, "");
  const urls = source.match(/https?:\/\/[^"'\s<>`\\)]+/g) ?? [];
  const unknown = urls.filter(
    (url) => !identifiers.some((prefix) => url.startsWith(prefix)),
  );
  const directNetwork =
    source.match(
      /(?:fetch|WebSocket|EventSource|Worker)\s*\(\s*["']https?:\/\/[^"']+/g,
    ) ?? [];
  const resources =
    source.match(
      /(?:src|href)\s*=\s*["']https?:\/\/[^"']+|(?:url\(|@import\s*)\s*["']?https?:\/\/[^"'\s)]+/g,
    ) ?? [];
  return [...unknown, ...directNetwork, ...resources];
}
function files(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? files(join(dir, entry.name))
      : [join(dir, entry.name)],
  );
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const findings = files("dist")
    .filter((p) => /\.(js|css|html|svg)$/.test(p))
    .flatMap((path) =>
      externalReferences(readFileSync(path, "utf8")).map((reference) => ({
        path,
        reference,
      })),
    );
  if (findings.length) {
    console.error(findings);
    process.exitCode = 1;
  } else
    console.log(
      "Offline bundle check passed: no external resource/network origins; only namespace/diagnostic identifiers and chart attribution navigation allowed.",
    );
}
