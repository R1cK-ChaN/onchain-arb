import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { siteUrl } from '../settings.mjs';

test('check the built files and anchors at the Pages project path', async (t) => {
  const dist = await mkdtemp(path.join(tmpdir(), 'course-links-'));
  t.after(() => rm(dist, { recursive: true, force: true }));
  const check = () => spawnSync(process.execPath, [
    fileURLToPath(new URL('./check-links.mjs', import.meta.url)), dist,
  ], { encoding: 'utf8' });

  await mkdir(path.join(dist, 'zh-cn/facts'), { recursive: true });
  await writeFile(path.join(dist, 'zh-cn/facts/index.html'),
    '<h2 id="pf-4">PF-4</h2><a name="术语"></a><a href="../../">Home</a>');
  await writeFile(path.join(dist, 'one figure.png'), '');
  const homepage = path.join(dist, 'index.html');
  await writeFile(homepage, [
    '<a href="zh-cn/facts/?ref=lesson#pf-4">PF-4</a>',
    '<a href="' + siteUrl + 'zh-cn/facts/#%E6%9C%AF%E8%AF%AD">Glossary</a>',
    '<img srcset="data:image/png;base64,AA== 1x, one%20figure.png 2x">',
    '<a href="https://github.com/other">Source</a>',
  ].join('\n'));
  const valid = check();
  assert.equal(valid.status, 0, valid.stderr);

  await writeFile(homepage, [
    '<a href="missing-page/">Missing page</a>',
    '<a href="zh-cn/facts/#pf-100">Missing anchor</a>',
    '<img srcset="one%20figure.png 1x, missing.png 2x">',
    '<script src="/stripped-base.js"></script>',
    '<starlight-lang-select><select><option value="missing-translation/">English</option></select></starlight-lang-select>',
  ].join('\n'));
  const invalid = check();
  assert.equal(invalid.status, 1);
  assert.match(invalid.stderr, /missing-page\/ \(missing file\)/);
  assert.match(invalid.stderr, /#pf-100 \(missing anchor\)/);
  assert.match(invalid.stderr, /missing.png \(missing file\)/);
  assert.match(invalid.stderr, /stripped-base.js \(outside the project base\)/);
  assert.match(invalid.stderr, /missing-translation\/ \(missing file\)/);
});
