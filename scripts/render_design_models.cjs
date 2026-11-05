// Requires playwright and a local Mermaid browser bundle.
// node scripts/render_design_models.cjs /path/to/mermaid.min.js
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

(async () => {
  const bundle = path.resolve(process.argv[2] || 'mermaid.min.js');
  if (!fs.existsSync(bundle)) throw new Error('Pass a local Mermaid browser bundle path.');
  const root = path.resolve(__dirname, '..');
  const dir = path.join(root, 'docs/assets/design-models');
  const executablePath = process.env.GEARFLOW_BROWSER || [
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ].find(p => fs.existsSync(p));
  const browser = await chromium.launch({ headless: true, ...(executablePath ? { executablePath } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
    await page.setContent('<html><head><meta charset="utf-8"></head><body style="margin:0;background:white"><main style="display:inline-block;padding:24px;background:white"></main></body></html>');
    await page.addScriptTag({ path: bundle });
    await page.evaluate(() => mermaid.initialize({
      startOnLoad: false, theme: 'neutral', securityLevel: 'strict',
      fontFamily: 'Microsoft YaHei, Arial, sans-serif',
      themeVariables: { noteBkgColor: '#fff8df', noteTextColor: '#222222' },
      class: { useMaxWidth: false },
      sequence: { useMaxWidth: false, actorMargin: 60, messageMargin: 40, wrap: true, width: 220, wrapPadding: 12 },
      state: { useMaxWidth: false, nodeSpacing: 100, rankSpacing: 100 },
    }));
    for (const file of fs.readdirSync(dir).filter(f => f.endsWith('.mmd')).sort()) {
      const source = fs.readFileSync(path.join(dir, file), 'utf8');
      const svg = await page.evaluate(async ({ source }) => {
        const host = document.querySelector('main');
        host.innerHTML = '';
        const { svg } = await mermaid.render('model', source);
        host.innerHTML = svg;
        await document.fonts.ready;
        const drawing = host.querySelector('svg');
        const box = drawing.viewBox.baseVal;
        drawing.style.maxWidth = 'none';
        drawing.setAttribute('width', Math.ceil(box.width));
        drawing.setAttribute('height', Math.ceil(box.height));
        return drawing.outerHTML;
      }, { source });
      fs.writeFileSync(path.join(dir, file.replace('.mmd', '.svg')), svg);
      await page.locator('main').screenshot({ path: path.join(dir, file.replace('.mmd', '.png')) });
      console.log('Rendered ' + file);
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
