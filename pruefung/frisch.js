// Erster Start wie bei einem neuen Nutzer, mit echtem Ollama: node frisch.js ADRESSE OLLAMA_STARTBEFEHL MODELL
const { chromium } = require('playwright'); const cp = require('child_process');
(async () => {
  const [url, startOllama, modell] = process.argv.slice(2); let rot = 0;
  const b = await chromium.launch(process.platform === 'win32' ? { channel: 'msedge' } : {}); const p = await b.newPage({ viewport: { width: 1180, height: 820 } });
  p.on('pageerror', (e) => { rot++; console.log('SEITENFEHLER', e.message); });
  const los = new Map(); p.on('request', (r) => los.set(r, Date.now())); p.on('response', (r) => { const t = Date.now() - los.get(r.request()); if (t > 1500) console.log('   langsam', t, 'ms', r.url().replace(/token=[^&]*/, '')); });
  const ok = async (n, f) => { const t = Date.now(); try { const r = await f(); console.log('OK  ', n, `[${((Date.now() - t) / 1000).toFixed(1)}s]`, r === undefined ? '' : String(r).slice(0, 700)); } catch (e) { rot++; console.log('ROT ', n, e.message.split('\n')[0], '|', (await p.evaluate(() => document.body.innerText)).slice(0, 900)); } };
  const text = () => p.$eval('#setup', (e) => e.innerText);
  await ok('Begrüßung, Schritt 1 ohne Ollama', async () => { await p.goto(url); await p.waitForSelector('#setup:not([hidden]) .cl-step.current'); await p.evaluate(() => typeof closeModal === 'function' && closeModal()); const t = await text(); if (!/Ollama/.test(t) || !(await p.$('a[href*="ollama.com/download"]'))) throw new Error('kein Link'); return t; });
  await ok('Ollama gestartet: Schritt 2 kommt von selbst', async () => { cp.spawn(startOllama, { shell: true, detached: true, stdio: 'ignore' }).unref(); await p.waitForSelector('[data-model]', { timeout: 60000 }); return text(); });
  await ok('Modell per Klick laden', async () => { await p.click(`[data-model="${modell}"]`); await p.waitForSelector('#pullBar', { timeout: 20000 }).catch(() => console.log('   Balken nicht gesehen')); await p.waitForSelector('#freeChat', { timeout: 600000 }); return text(); });
  await ok('Neues leeres Projekt', async () => { await p.click('#newProject'); await p.waitForSelector('#modalCard input'); await p.fill('#modalCard input', 'Erster Versuch'); await p.press('#modalCard input', 'Enter'); await p.waitForSelector('#composer:not([hidden])', { timeout: 30000 }); return p.evaluate(() => S.project && S.project.path); });
  await ok('Erster Auftrag', async () => {
    await p.fill('#input', 'Erstelle die Datei hallo.py, die genau „Hallo Welt“ ausgibt.'); const t0 = Date.now(); await p.press('#input', 'Enter'); await p.waitForFunction(() => busy, null, { timeout: 90000 }); console.log('   beschäftigt nach', Date.now() - t0, 'ms', await p.$eval('#toast', (e) => e.innerText));
    const ende = Date.now() + 15 * 60000; while (Date.now() < ende && await p.evaluate(() => busy)) { const x = (await p.$$('#messages [data-a=ja]')).pop(); if (x && await x.isVisible()) await x.click().catch(() => {}); await p.waitForTimeout(1000); }
    const fs = require('fs'), dir = await p.evaluate(() => S.project.path); const f = require('path').join(dir, 'hallo.py'); return (fs.existsSync(f) ? 'hallo.py: ' + fs.readFileSync(f, 'utf8') : 'KEINE DATEI') + ' || ' + (await p.$eval('#messages', (e) => e.innerText)).slice(-500); });
  await ok('Nach Neuladen alles da', async () => { await p.reload(); await p.waitForSelector('#composer:not([hidden])', { timeout: 20000 }); await p.waitForFunction(() => document.querySelectorAll('.msg-user').length >= 1, null, { timeout: 15000 }); });
  await b.close(); console.log('GESAMT rot:', rot); process.exit(rot ? 1 : 0);
})();
