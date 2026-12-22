import fs from "fs";
const S = "/app/frontend/src/config/";
const ambil = (f) => fs.readFileSync(S + f, "utf8");
const meta = [...ambil("navMeta.js").matchAll(/^\s{2}"?([a-z][a-z0-9-]+)"?:\s*\{\s*kicker/gm)].map((m) => m[1]);
const tabs = [...ambil("hubTabs.js").matchAll(/\bview:\s*"([^"]+)"/g)].map((m) => m[1]);
const u = [...new Set([...meta, ...tabs])]; fs.writeFileSync(new URL("./views.json", import.meta.url), JSON.stringify(u)); console.log("meta", meta.length, "tab hub", tabs.length, "unik", u.length);
