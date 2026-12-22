const { chromium } = require("playwright"); const path = require("path");
(async () => { const b = await chromium.launch({ args: ["--no-proxy-server"] });
  await Promise.all(process.argv.slice(2).map(async (a) => { const [n, em] = a.split("="); const c = await b.newContext({ viewport: { width: 1366, height: 850 } }); const p = await c.newPage();
    await p.goto("http://localhost:3000/"); await p.getByTestId("login-email-input").fill(em); await p.getByTestId("login-password-input").fill(process.env.KN_SANDI_DEMO); await p.getByTestId("login-submit-button").click();
    await p.waitForFunction(() => !document.querySelector('[data-testid="login-submit-button"]'), null, { timeout: 25000 }); await p.waitForTimeout(1500); await c.storageState({ path: path.join(__dirname, `masuk-${n}.json`) }); console.log(n, "ok", p.url()); await c.close(); }));
  await b.close(); })().catch((e) => { console.error(String(e).slice(0, 300)); process.exit(1); });
