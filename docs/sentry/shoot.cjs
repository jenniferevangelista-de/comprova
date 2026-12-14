// Screenshot docs/sentry/html/*.html into docs/sentry/*.png
const { chromium } = require('playwright'); const fs = require('fs'); const path = require('path');
(async () => {
  const dir = path.join(__dirname, 'html'); const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1236, height: 800 }, deviceScaleFactor: 2 });
  for (const f of fs.readdirSync(dir).filter(f => f.endsWith('.html')).sort()) {
    await p.goto('file://' + path.join(dir, f)); await p.evaluate(() => document.fonts.ready);
    await p.locator('.card').screenshot({ path: path.join(__dirname, f.replace('.html', '.png')) });
    console.log('shot', f);
  }
  await b.close();
})();
