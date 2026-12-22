const { chromium } = require("playwright"); const path = require("path"); const sleep = (m) => new Promise((r) => setTimeout(r, m));
const CSS = `
#root table thead th { text-transform: none; letter-spacing: 0; font-weight: 600; color: #6b6b73; }
.tab-bar .tab-button { font-weight: 700; color: #6b6b73; } .tab-bar .tab-button.active { color: #007aff; }
.metric-card { width: auto; display: grid; grid-template-columns: auto minmax(0,1fr); column-gap: 8px; row-gap: 6px; padding: 14px 16px; align-items: center; animation: none; }
.metric-card .metric-body { display: contents; }
.metric-card .metric-icon { grid-row: 1; width: 28px; height: 28px; border-radius: 8px; background: rgba(0,88,204,.10); color: #0058cc; }
.metric-card .metric-label { grid-row: 1; text-transform: none; letter-spacing: 0; }
.metric-card .metric-value { grid-column: 1 / -1; grid-row: 2; margin: 0; } .metric-card .metric-hint { grid-column: 1 / -1; grid-row: 3; }
`;
(async () => { const b = await chromium.launch({ args: ["--no-proxy-server"] }); const L = ["returns", "my-sales", "makloon-orders", "todo-tasks"];
  await Promise.all(L.map(async (v) => { const c = await b.newContext({ viewport: { width: 1366, height: 640 }, storageState: path.join(__dirname, "masuk-admin.json"), locale: "id-ID" }); await c.route((u) => !/^(localhost|127\.0\.0\.1)$/.test(u.hostname), (r) => r.abort()); const p = await c.newPage();
    await p.goto(`http://localhost:3000/?view=${v}&entity=ent_ksc`); await p.waitForSelector("main"); for (let i = 0; i < 60; i++) { await sleep(300); if (i > 6 && !(await p.evaluate(() => /Memuat/.test(document.querySelector("main").innerText)))) break; } await sleep(600);
    await p.screenshot({ path: `sim_${v}_a.png` }); await p.addStyleTag({ content: CSS }); await sleep(400); await p.screenshot({ path: `sim_${v}_b.png` }); })); await b.close(); })();
