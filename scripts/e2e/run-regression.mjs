import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, mkdir, writeFile, copyFile, rm } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const here = dirname(fileURLToPath(import.meta.url));
const dbRoot = resolve(here, '../..');
const repoRoot = resolve(dbRoot, '..');
const evidenceDir = resolve(dbRoot, 'evidence');
const dashboardEvidenceDir = resolve(repoRoot, 'architecture-inception/aidlc/artifacts/visual-check/001');
const datasetteBase = (process.env.DATASSETTE_URL || 'http://127.0.0.1:8010').replace(/\/$/, '');
const recordingDir = await (await import('node:fs/promises')).mkdtemp(join(tmpdir(), 'ideal-casa-video-'));
const report = JSON.parse(await readFile(resolve(dbRoot, 'reports/validation-report.json'), 'utf8'));
const propertyId = report.checks.reference_13302.source_product_456_property_id;
assert.equal(report.status, 'OK', 'Ejecuta primero scripts/validate.py');
assert.ok(propertyId, 'El mapa de origen no resuelve ps_product 456');

const sql = `SELECT p.id AS new_id, m.source_key AS old_product_id, p.source_reference AS ref, p.title_original AS title, p.property_type AS type, p.operation, p.locality, p.price_source AS price, p.active_source AS active FROM properties p JOIN migration_source_map m ON m.target_table='properties' AND m.target_id=p.id WHERE p.id=${propertyId}`;
const databaseQuery = `${datasetteBase}/ideal-casa?sql=${encodeURIComponent(sql)}`;
const photoSql = `SELECT i.id AS new_image_id, m.source_key AS ps_image_id, i.original_path, i.position, i.is_cover FROM property_images i JOIN migration_source_map m ON m.source_table='ps_image' AND m.target_table='property_images' AND m.target_id=i.id WHERE i.property_id=${propertyId} ORDER BY i.is_cover DESC, i.position`;
const photoQuery = `${datasetteBase}/ideal-casa?sql=${encodeURIComponent(photoSql)}`;
const html = `<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Ideal Casa · comprobación 13302</title>
<style>
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;font-family:Arial,sans-serif;background:#f2f4f7;color:#17212b}
header{height:58px;background:#102a43;color:#fff;padding:18px 22px;font-size:18px;font-weight:700}
main{height:calc(100% - 58px);display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:12px}
section{background:white;border:1px solid #d5dde5;border-radius:8px;overflow:hidden;display:flex;flex-direction:column;min-width:0}
section h2{margin:0;padding:12px 15px;font-size:15px;background:#e8eef4;border-bottom:1px solid #d5dde5}
iframe{width:100%;height:100%;border:0;background:white}
</style></head><body><header>Ideal Casa · validación de migración · referencia 13302</header><main>
<section><h2>Ficha del sitio anterior</h2><iframe id="legacy" name="legacy" src="http://www.ideal-casa.es/"></iframe></section>
<section><h2>Registro migrado · ps_product 456 → properties.id ${propertyId}</h2><iframe id="database" name="database" src="${databaseQuery}"></iframe></section>
</main></body></html>`;

const server = createServer((req, res) => {
  res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
  res.end(html);
});
await new Promise((ok, fail) => server.listen(8021, '127.0.0.1', err => err ? fail(err) : ok()));
let browser;
let context;
try {
  await mkdir(evidenceDir, { recursive: true });
  browser = await chromium.launch({
    headless: true,
  });
  context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, recordVideo: { dir: recordingDir, size: { width: 1920, height: 1080 } } });
  const page = await context.newPage();
  await page.goto('http://127.0.0.1:8021/', { waitUntil: 'domcontentloaded' });
  const web = page.frameLocator('#legacy');
  await web.locator('#search_query_top').waitFor({ timeout: 30000 });
  await web.locator('#search_query_top').fill('13302');
  await web.locator('#searchbox input[type="submit"]').click();
  const listing = web.locator('a[href*="venta-piso-ronda-13302.html"]').first();
  await listing.waitFor({ state: 'visible', timeout: 30000 });
  await listing.click();
  await web.locator('body').waitFor({ state: 'visible' });
  await page.waitForTimeout(3000);

  const webFrame = page.frames().find(frame => frame.url().includes('ideal-casa.es'));
  assert.ok(webFrame?.url().includes('13302'), `La búsqueda no abrió la ficha esperada: ${webFrame?.url()}`);
  const webText = await webFrame.locator('body').innerText();
  assert.match(webText, /13302/, 'La ficha web no muestra la referencia 13302');
  assert.match(webText, /90\s*M/i, 'La ficha web no muestra 90 m²');
  assert.match(webText, /3\s*dormitorios/i, 'La ficha web no muestra tres dormitorios');
  assert.match(webText, /1\s*baño/i, 'La ficha web no muestra un baño');

  const jsonResponse = await page.request.get(`${datasetteBase}/ideal-casa/properties/${propertyId}.json`);
  assert.equal(jsonResponse.status(), 200, 'Datasette no devuelve el registro');
  const payload = await jsonResponse.json();
  const row = payload.rows[0];
  const columns = payload.columns;
  const value = name => row[columns.indexOf(name)];
  assert.equal(value('source_reference'), '13302');
  assert.equal(value('title_original'), 'Venta de piso en Ronda | 13302');
  assert.match(value('short_description_original'), /90 M², 3 dormitorios, 1 baño/);
  assert.equal(value('operation'), null, 'La discrepancia de operación debe seguir explícita como NULL');

  const dbFrame = page.frameLocator('#database');
  await dbFrame.locator('body').waitFor({ state: 'visible', timeout: 20000 });
  await dbFrame.getByText('old_product_id', { exact: true }).waitFor({ state: 'visible', timeout: 20000 });
  assert.match(await dbFrame.locator('body').innerText(), /13302/);
  assert.match(await dbFrame.locator('body').innerText(), /456/);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: resolve(evidenceDir, 'busqueda-referencia-13302.png'), fullPage: false });
  await page.locator('#database').evaluate((frame, src) => { frame.src = src; }, photoQuery);
  await dbFrame.getByText('ps_image_id', { exact: true }).waitFor({ state: 'visible', timeout: 20000 });
  assert.match(await dbFrame.locator('body').innerText(), /19 rows/);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: resolve(evidenceDir, 'fotos-verificadas.png'), fullPage: false });
  const video = page.video();
  await context.close();
  context = null;
  assert.ok(video, 'Playwright no activó la grabación de vídeo');
  const destinationVideo = resolve(evidenceDir, 'ideal-casa-13302-regression.webm');
  await video.saveAs(destinationVideo);
  await rm(recordingDir, { recursive: true, force: true });
  await mkdir(dashboardEvidenceDir, { recursive: true });
  for (const name of ['busqueda-referencia-13302.png','fotos-verificadas.png','ideal-casa-13302-regression.webm']) {
    await copyFile(resolve(evidenceDir,name),resolve(dashboardEvidenceDir,name));
  }
  const result={status:'OK',propertyId,reference:value('source_reference'),webUrl:webFrame.url(),databaseRecord:`ps_product/456 → properties/${propertyId}`,screenshot:'evidence/busqueda-referencia-13302.png',photosScreenshot:'evidence/fotos-verificadas.png',video:'evidence/ideal-casa-13302-regression.webm'};
  await writeFile(resolve(dbRoot,'reports/web-regression-report.json'),JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify(result,null,2));
} finally {
  if (context) await context.close().catch(() => {});
  if (browser) await browser.close().catch(() => {});
  await rm(recordingDir, { recursive: true, force: true });
  await new Promise(resolveClose => server.close(resolveClose));
}
