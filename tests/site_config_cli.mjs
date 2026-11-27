// 測試用：讓 Python 測試可以呼叫網站的 site/paytick-config.js。
//   node tests/site_config_cli.mjs roundtrip < config.toml   → 印出網頁會產生的 TOML
//   node tests/site_config_cli.mjs validate  < config.toml   → 印出檢查結果（JSON）
import { readFileSync } from "node:fs";
import { normalize, parseToml, renderToml, validate } from "../site/paytick-config.js";

const mode = process.argv[2];
const text = readFileSync(0, "utf8");
try {
  const cfg = normalize(parseToml(text));
  if (mode === "roundtrip") process.stdout.write(renderToml(cfg));
  else process.stdout.write(JSON.stringify({ errors: validate(cfg) }));
} catch (e) {
  process.stdout.write(JSON.stringify({ parse_error: e.message }));
  process.exitCode = mode === "roundtrip" ? 2 : 0;
}
