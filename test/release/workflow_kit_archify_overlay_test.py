"""Verify the Wiki overlay's guarded file moves and browser evidence."""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

import workflow_kit_installer_test as harness


ROOT = harness.ROOT
WIKI_SOURCE = harness.CURRENT_SOURCES["codebase-wiki"]
ARCHIVE = ROOT / "resources/offline-tools/sources" / WIKI_SOURCE["filename"]
OVERLAY = (ROOT / "resources/workflow-kit/overlays/archify-no-hardlink/.agents/skills/"
           "codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs")
PREFIX = WIKI_SOURCE["entryRoot"] + "/.agents/skills/codebase-wiki/vendor/archify/renderers/shared/"
ARCHIFY_PAYLOAD = "workflow-kit/payload/.agents/skills/codebase-wiki/vendor/archify/"


class ArchifyAtomicOverlayTests(unittest.TestCase):
    def test_both_packaged_visualizers_pin_the_installed_browser_manifest(self):
        skill = ".agents/skills/codebase-wiki"
        browser = f"{skill}/vendor/archify/bin/visual-check.mjs"
        with zipfile.ZipFile(harness.RELEASE_ZIP) as bundle:
            for profile in ("payload", "repository-payload"):
                with self.subTest(profile=profile):
                    prefix = f"workflow-kit/{profile}/"
                    source = ast.parse(bundle.read(prefix + skill + "/scripts/wiki-visualize.py"))
                    pin = next(node.value for node in source.body if isinstance(node, ast.Assign)
                               and any(isinstance(target, ast.Name) and target.id == "MANIFEST_SHA256"
                                       for target in node.targets))
                    manifest = bundle.read(prefix + skill + "/vendor/archify-manifest.json")
                    self.assertEqual(ast.literal_eval(pin), hashlib.sha256(manifest).hexdigest())
                    self.assertEqual(json.loads(manifest)["files"][browser],
                                     hashlib.sha256(bundle.read(prefix + browser)).hexdigest())

    @unittest.skipUnless(shutil.which("node"), "Release CI provides Node.js for Wiki visualization checks.")
    def test_windows_no_replace_move_replaces_outputs_after_hard_link_denial(self):
        with tempfile.TemporaryDirectory(prefix="kit-archify-overlay-") as temporary:
            base = Path(temporary)
            shared = base / "shared"
            shared.mkdir()
            with zipfile.ZipFile(ARCHIVE) as bundle:
                for name in bundle.namelist():
                    if name.startswith(PREFIX) and name.endswith(".mjs"):
                        relative = Path(*name[len(PREFIX):].split("/"))
                        target = shared / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(bundle.read(name))
            shutil.copyfile(OVERLAY, shared / "atomic-output.mjs")

            runner = base / "fallback-check.mjs"
            runner.write_text(r'''import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const api = await import(pathToFileURL(path.resolve(process.argv[2])));
const root = path.resolve(process.argv[3]);
fs.mkdirSync(root, { recursive: true });
const target = path.join(root, 'diagram.html');
const originalLink = fs.linkSync;
let attempts = 0;
let injectLateClaim = false;
fs.linkSync = (source, destination) => {
  attempts += 1;
  if (injectLateClaim && path.resolve(destination).toLowerCase() === target.toLowerCase()
      && !fs.existsSync(destination)) {
    fs.writeFileSync(destination, 'late claimant\n');
  }
  const error = new Error('simulated sandbox hard-link denial');
  error.code = 'EPERM';
  throw error;
};

function publish(candidate, output, contents) {
  fs.writeFileSync(candidate, contents);
  const captured = api.captureAtomicOutput(output);
  if (captured.status !== 'captured') throw new Error(JSON.stringify(captured));
  const binding = api.captureRegularFileBinding(candidate, { subject: 'test-candidate' });
  if (binding.status !== 'captured') throw new Error(JSON.stringify(binding));
  try {
    return api.publishRegularFileBinding(binding.binding, candidate, captured.snapshot, {
      subject: 'test-output',
    });
  } finally {
    const released = api.releaseRegularFileBinding(binding.binding);
    if (released.status !== 'released') throw new Error(JSON.stringify(released));
  }
}

try {
  const first = publish(path.join(root, 'candidate-first'), target, 'first\n');
  if (first.status !== 'committed' || fs.readFileSync(target, 'utf8') !== 'first\n') {
    throw new Error(JSON.stringify(first));
  }
  const replacement = publish(path.join(root, 'candidate-replacement'), target, 'replacement\n');
  if (replacement.status !== 'committed' || fs.readFileSync(target, 'utf8') !== 'replacement\n') {
    throw new Error(JSON.stringify(replacement));
  }

  injectLateClaim = true;
  const raced = publish(path.join(root, 'candidate-raced'), target, 'must not overwrite\n');
  const recovery = raced.recoveryFile;
  if (raced.status === 'committed'
      || fs.readFileSync(target, 'utf8') !== 'late claimant\n'
      || fs.readFileSync(path.join(root, 'candidate-raced'), 'utf8') !== 'must not overwrite\n'
      || !recovery || fs.readFileSync(recovery, 'utf8') !== 'replacement\n') {
    throw new Error(JSON.stringify(raced));
  }
  console.log(JSON.stringify({
    first: first.status,
    replacement: replacement.status,
    lateClaimPreserved: fs.readFileSync(target, 'utf8').trim(),
    candidatePreserved: fs.existsSync(path.join(root, 'candidate-raced')),
    recoveryPreserved: fs.existsSync(recovery),
    hardLinkAttempts: attempts,
  }));
} finally {
  fs.linkSync = originalLink;
}
''', encoding="utf-8")
            output_root = base / "output with spaces"
            result = subprocess.run(
                [shutil.which("node"), str(runner), str(shared / "atomic-output.mjs"), str(output_root)],
                cwd=ROOT,
                env={**os.environ, "TEMP": str(base), "TMP": str(base), "TMPDIR": str(base)},
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=60,
            )
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            self.assertIn('"first":"committed"', result.stdout)
            self.assertIn('"replacement":"committed"', result.stdout)
            self.assertIn('"lateClaimPreserved":"late claimant"', result.stdout)
            self.assertIn('"candidatePreserved":true', result.stdout)
            self.assertIn('"recoveryPreserved":true', result.stdout)


FAKE_BROWSER_DRIVER = r'''import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { PassThrough, Writable } from 'node:stream';
import { pathToFileURL } from 'node:url';

const { ChromeVisualBrowser } = await import(pathToFileURL(process.argv[1]));
function fakeBrowser({ onClose = () => {}, onKill = (_, exit) => queueMicrotask(exit), shutdownTimeoutMs } = {}) {
  const requests = [];
  const child = Object.assign(new EventEmitter(), {
    pid: 1234, exitCode: null, signalCode: null, stderr: new PassThrough(), unreferenced: false,
  });
  const reader = new PassThrough();
  const exit = () => {
    child.exitCode = 0;
    child.emit('exit', 0, null);
  };
  const responses = {
    'Target.getTargets': { targetInfos: [{ type: 'page', targetId: 'page' }] },
    'Target.attachToTarget': { sessionId: 'session' },
  };
  const writer = new Writable({
    write(chunk, _encoding, callback) {
      const { id, method } = JSON.parse(chunk.toString().slice(0, -1));
      if (method === 'Browser.close') {
        requests.push(method);
        onClose(reader, exit);
      } else {
        reader.write(JSON.stringify({ id, result: responses[method] || {} }) + '\0');
      }
      callback();
    },
  });
  child.stdio = [null, null, child.stderr, writer, reader];
  child.kill = (signal) => {
    requests.push(signal);
    return onKill(signal, exit);
  };
  child.unref = () => { child.unreferenced = true; };
  const browser = new ChromeVisualBrowser('test-browser', {
    platform: 'win32', spawnImpl: () => child, startupTimeoutMs: 1_000, shutdownTimeoutMs,
  });
  return { browser, child, reader, writer, requests, exit };
}
'''


FINALIZE_DRIVER = r'''import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const cliDir = path.dirname(process.argv[1]);
const { runFinalize } = await import(pathToFileURL(path.join(cliDir, 'finalize.mjs')));
const { runBrowserCheck } = await import(pathToFileURL(process.argv[1]));
const specification = path.resolve('candidate.json');
const artifact = path.resolve('diagram.html');
writeFileSync(specification, JSON.stringify({
  schema_version: 1, diagram_type: 'tree', meta: { title: 'Fixture', output: 'diagram.html' },
  nodes: [{ id: 'root', label: 'Root' }],
}));
const finalizeOptions = { cliPath: path.join(cliDir, 'archify.mjs'), type: 'tree',
  input: specification, output: artifact, runBrowserCheck, resolveChrome: () => 'fixture-browser' };
'''


EXPLAINER_DRIVER = r'''import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const cliDir = path.dirname(process.argv[1]);
const { runFinalize } = await import(pathToFileURL(path.join(cliDir, 'finalize.mjs')));
const { runBrowserCheck, runVisualCheck } = await import(pathToFileURL(process.argv[1]));
const viewports = [[1280, 900, 'light'], [1440, 900, 'light'], [1280, 900, 'dark'], [1440, 900, 'dark']];
const measurementGroups = ['containment', 'readability', 'viewerChrome', 'themeStates'];
const detailGroups = ['commonQa', 'interactions', 'references', 'noJavaScript', 'print'];
const retainedDirectory = path.resolve('retained-browser-profile');
const inspectionFailure = 'fixture failed to inspect 1440x900 dark';
const cleanupFailure = 'fixture cleanup failed';
const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jE2sAAAAASUVORK5CYII=';
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const readJson = name => JSON.parse(readFileSync(name, 'utf8'));

function explainerArtifact(name) {
  const artifact = path.resolve(name + '.html');
  writeFileSync(artifact, '<!doctype html><html data-archify-artifact="explainer"><body>Fixture</body></html>');
  return artifact;
}

function explainerBrowser({ measured, failCleanup = true, failInspection = false,
  smallText = false, onClose = () => {} }) {
  let width, height, theme, media, javascript;
  function evaluate(expression) {
    if (expression.includes('document.fonts.status')) return 'loaded';
    if (expression.includes('async function measurePublicHtml')) {
      const screen = media === 'screen' && javascript;
      if (screen && failInspection && theme === 'dark' && width === 1440) throw new Error(inspectionFailure);
      if (screen) measured.push([width, height, theme]);
      return {
        innerWidth: width, innerHeight: height, scrollWidth: width, scrollHeight: height,
        resolvedTheme: theme, background: theme === 'dark' ? '#111111' : '#eeeeee',
        overflowElements: [], occluded: [], references: [], duplicateIds: [], keyboardIssues: [],
        smallText: screen && smallText ? [{ component: 'fixture', fontSize: 8 }] : [],
        controlCount: 0, staticReading: [], interactiveVisible: [],
        panels: [{ id: 'fixture', visible: true, text: 'Fixture' }],
        measurementMethod: { version: 'public-html-qa-v2', clippingMeasured: javascript },
      };
    }
    if (expression.includes('function measureNativePreviews')
      || expression.includes("querySelectorAll('[data-qa-key]')")) return [];
    if (expression.includes('.typical-ref')) return { links: [], notes: [] };
    if (expression.includes('dataset.diagramLink')) return null;
    if (expression.includes('document.activeElement?.dataset.qaKey')) return { radio: false };
    if (expression.includes('document.activeElement.blur') || expression === 'window.scrollTo(0,0)') return undefined;
    throw new Error('Unexpected fixture expression: ' + expression.slice(0, 130));
  }
  return {
    sessionPromise: Promise.resolve('fixture'),
    cdp: {
      async waitFor() {},
      async send(method, params) {
        if (method === 'Emulation.setDeviceMetricsOverride') {
          ({ width, height } = params);
        } else if (method === 'Emulation.setEmulatedMedia') {
          media = params.media;
          theme = params.features.find(({ name }) => name === 'prefers-color-scheme').value;
        } else if (method === 'Emulation.setScriptExecutionDisabled') {
          javascript = !params.value;
        } else if (method === 'Runtime.evaluate') {
          try {
            return { result: { value: evaluate(params.expression) } };
          } catch (error) {
            return { exceptionDetails: { text: error.message } };
          }
        } else if (method === 'Page.captureScreenshot') {
          return { data: png };
        }
        return { identifier: 'fixture' };
      },
    },
    async close() {
      onClose();
      if (failCleanup) {
        throw Object.assign(new Error(cleanupFailure), {
          code: 'ARCHIFY_TEMP_CLEANUP', directory: retainedDirectory,
        });
      }
    },
  };
}

function assertExplainerMeasurements(receipt, expected) {
  assert.equal(receipt.family, 'explainer');
  for (const group of measurementGroups) {
    const rows = receipt[group].viewports;
    assert.deepEqual(rows.map(row => [row.width, row.height, row.theme ?? row.requestedTheme]), expected, group);
    for (const row of rows) {
      assert.equal(row.resolvedTheme, row.theme ?? row.requestedTheme);
      assert.equal(row.ok, true);
      if (group !== 'themeStates') assert.equal(row.background, row.theme === 'dark' ? '#111111' : '#eeeeee');
    }
  }
  for (const group of detailGroups) {
    const { status, observations } = receipt[group];
    assert.equal(status, expected.length === viewports.length ? 'pass' : 'fail', group);
    assert.deepEqual(observations.map(row => row.width), expected.map(([width]) => width), group);
    if (group !== 'print') {
      assert.deepEqual(observations.map(row => row.theme), expected.map(([, , theme]) => theme), group);
    }
    assert.ok(observations.every(row => row.ok), group);
  }
  for (const { states } of receipt.noJavaScript.observations) {
    assert.deepEqual(states.map(row => [row.theme, row.ok, row.background]), [
      ['light', true, '#eeeeee'], ['dark', true, '#111111'],
    ]);
  }
}

function assertCleanupDiagnostic(receipt) {
  const evidence = receipt.diagnostics.find(entry => entry.code === 'viewer/temp-cleanup-incomplete')?.evidence;
  assert.equal(evidence?.reason, cleanupFailure);
  assert.equal(evidence?.retainedDirectory, retainedDirectory);
}
'''


@unittest.skipUnless(shutil.which("node"), "Release CI provides Node.js for Wiki visualization checks.")
class ArchifyBrowserOverlayTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="wk-browser-")
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)
        with zipfile.ZipFile(harness.RELEASE_ZIP) as bundle:
            for name in bundle.namelist():
                if name.startswith(ARCHIFY_PAYLOAD) and not name.endswith("/"):
                    path = self.base / name.removeprefix(ARCHIFY_PAYLOAD)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(bundle.read(name))

    def run_driver(self, driver):
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", driver, str(self.base / "bin/visual-check.mjs")],
            cwd=self.base, env={**os.environ, "TEMP": str(self.base), "TMP": str(self.base),
                                "TMPDIR": str(self.base), "ARCHIFY_UPDATE_CHECK_DISABLED": "1"},
            capture_output=True, text=True, encoding="utf-8", timeout=40,
        )
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)

    def test_browser_shutdown_requests_graceful_exit_before_signals(self):
        self.run_driver(FAKE_BROWSER_DRIVER + r'''
for (const handlesClose of [true, false]) {
  const { browser, requests } = fakeBrowser({
    shutdownTimeoutMs: 40,
    onClose: (_, exit) => { if (handlesClose) queueMicrotask(exit); },
  });
  await browser.sessionPromise;
  await browser.close();
  assert.deepEqual(requests, handlesClose ? ['Browser.close'] : ['Browser.close', 'SIGTERM']);
  assert.equal(existsSync(browser.profileRoot), false, 'remove only the profile owned by the exited child');
}
''')

    def test_windows_shutdown_waits_after_devtools_pipe_closes(self):
        self.run_driver(FAKE_BROWSER_DRIVER + r'''
const { browser, child, requests } = fakeBrowser({
  onClose(reader, exit) {
    reader.end();
    setTimeout(exit, 6000);
  },
});
await browser.sessionPromise;
const closing = browser.close();
assert.equal(browser.close(), closing);
await closing;
assert.equal(child.exitCode, 0);
assert.deepEqual(requests, ['Browser.close']);
assert.equal(existsSync(browser.profileRoot), false);
''')

    def test_launch_errors_clean_the_unstarted_profile(self):
        self.run_driver(FAKE_BROWSER_DRIVER + r'''
for (const synchronous of [true, false]) {
  const failure = new Error('fixture spawn unavailable');
  const browser = new ChromeVisualBrowser('missing-browser', {
    platform: 'win32',
    spawnImpl() {
      if (synchronous) throw failure;
      const child = new EventEmitter();
      queueMicrotask(() => child.emit('error', failure));
      return child;
    },
  });
  const profile = browser.profileRoot;
  assert.equal(existsSync(profile), true);
  await assert.rejects(browser.sessionPromise, (error) => error === failure);
  await browser.close();
  assert.equal(existsSync(profile), false);
}
''')

    def test_windows_fallback_confirms_exit_and_keeps_unconfirmed_profiles(self):
        self.run_driver(FAKE_BROWSER_DRIVER + r'''
const neighbor = path.resolve('archify-visual-check-profile-neighbor');
mkdirSync(neighbor);
const sentinel = path.join(neighbor, 'owned-elsewhere.txt');
writeFileSync(sentinel, 'untouched');
for (const outcome of ['false', 'throw', 'no-exit']) {
  const shutdown = fakeBrowser({
    shutdownTimeoutMs: 80,
    onKill(_, exit) {
      assert.equal(shutdown.reader.destroyed, true);
      assert.equal(shutdown.writer.destroyed, true);
      assert.equal(existsSync(shutdown.browser.profileRoot), true);
      if (outcome !== 'no-exit') setTimeout(exit, 15);
      if (outcome === 'throw') throw new Error('termination fixture error');
      return false;
    },
  });
  const { browser, child, reader, requests } = shutdown;
  await browser.sessionPromise;
  reader.destroy();
  const closing = browser.close();
  assert.equal(browser.close(), closing);
  if (outcome === 'no-exit') {
    await assert.rejects(closing, { code: 'ARCHIFY_TEMP_CLEANUP', directory: browser.profileRoot });
    assert.equal(child.exitCode, null);
    assert.equal(child.unreferenced, true);
    assert.equal(existsSync(browser.profileRoot), true);
  } else {
    await closing;
    assert.equal(child.exitCode, 0);
    assert.equal(existsSync(browser.profileRoot), false);
  }
  assert.deepEqual(requests, ['SIGTERM']);
  assert.equal(readFileSync(sentinel, 'utf8'), 'untouched');
}
''')

    def test_profile_cleanup_refuses_a_replaced_directory(self):
        self.run_driver(FAKE_BROWSER_DRIVER + r'''
const { browser, exit } = fakeBrowser();
await browser.sessionPromise;
exit();
const profile = browser.profileRoot;
const moved = profile + '-moved';
assert.equal(path.dirname(profile).toLowerCase(), process.cwd().toLowerCase());
renameSync(profile, moved);
mkdirSync(profile);
const sentinel = path.join(profile, 'replacement.txt');
writeFileSync(sentinel, 'replacement');
await assert.rejects(browser.close(), error => error.code === 'ARCHIFY_TEMP_CLEANUP'
  && error.directory.toLowerCase() === profile.toLowerCase());
assert.equal(readFileSync(sentinel, 'utf8'), 'replacement');
assert.equal(existsSync(moved), true);
''')

    def test_finalize_preserves_inspection_and_cleanup_diagnostics(self):
        self.run_driver(FINALIZE_DRIVER + r'''
const retainedDirectory = path.resolve('retained-browser-profile');
let inspections = 0;
const result = await runFinalize({
  ...finalizeOptions,
  createBrowser: () => ({
    sessionPromise: Promise.resolve(),
    async inspect({ width, height, theme }) {
      if (inspections++) throw new Error('fixture inspection failed');
      return {
        innerWidth: width, innerHeight: height, scrollWidth: width + 10, scrollHeight: height,
        resolvedTheme: theme, minimumProjectedNodeTextPx: 16,
      };
    },
    async close() {
      throw Object.assign(new Error('fixture cleanup failed'), {
        code: 'ARCHIFY_TEMP_CLEANUP', directory: retainedDirectory,
      });
    },
  }),
});
assert.equal(result.exitCode, 1);
assert.equal(result.summary.failedStage, 'browser-check', JSON.stringify(result.summary));
assert.deepEqual(result.summary.gates, {
  validate: 'pass', deliver: 'pass', check: 'pass', 'browser-check': 'fail',
});
const browser = JSON.parse(readFileSync(result.receipt.evidence.browserCheckReceipt, 'utf8'));
const full = JSON.parse(readFileSync(result.receipt.evidence.receipt, 'utf8'));
const summary = JSON.parse(readFileSync(result.receipt.evidence.summaryReceipt, 'utf8'));
for (const receipt of [browser, full, summary]) {
  const diagnostics = new Map(receipt.diagnostics.map(entry => [entry.code, entry]));
  assert.equal(diagnostics.get('viewer/browser-check-runtime')?.evidence.reason, 'fixture inspection failed');
  assert.equal(diagnostics.get('viewer/temp-cleanup-incomplete')?.evidence.retainedDirectory, retainedDirectory);
  assert.equal(diagnostics.get('viewer/viewport-overflow')?.evidence.overflowX, true);
}
assert.equal(browser.ok, false);
assert.equal(browser.containment.viewports.length, 1);
assert.equal(browser.containment.viewports[0].overflowX, true);
assert.deepEqual(browser.containment.viewports, full.stages['browser-check'].receipt.containment.viewports);
''')

    def test_finalize_does_not_launch_a_browser_on_receipt_preflight_failure(self):
        self.run_driver(FINALIZE_DRIVER + r'''
const occupiedReceipt = path.resolve('diagram.browser-check.json');
const original = 'unowned file that the gate must preserve';
writeFileSync(occupiedReceipt, original);
let launches = 0;
const result = await runFinalize({
  ...finalizeOptions,
  createBrowser() {
    launches++;
    return { sessionPromise: Promise.resolve(), close() { throw new Error('fixture close failed'); } };
  },
});
assert.equal(launches, 0);
assert.equal(result.exitCode, 1);
assert.equal(result.summary.failedStage, 'browser-check');
assert.equal(readFileSync(occupiedReceipt, 'utf8'), original);
const summary = JSON.parse(readFileSync(result.receipt.evidence.summaryReceipt, 'utf8'));
assert.deepEqual(summary.diagnostics, result.summary.diagnostics);
assert.ok(summary.diagnostics.some(entry => entry.code === 'viewer/evidence-path-conflict'));
''')

    def test_finalize_retains_binding_failure_distinct_from_inspection_error(self):
        self.run_driver(FINALIZE_DRIVER + r'''
let inspections = 0;
const retainedDirectory = path.resolve('retained-profile');
const result = await runFinalize({
  ...finalizeOptions,
  createBrowser: () => ({
    sessionPromise: Promise.resolve(),
    async inspect({ width, height, theme }) {
      if (inspections++) {
        writeFileSync(artifact, '<html><body>replaced after first inspection</body></html>');
        throw new Error('fixture inspection failed');
      }
      return { innerWidth: width, innerHeight: height, scrollWidth: width + 10, scrollHeight: height,
        resolvedTheme: theme, minimumProjectedNodeTextPx: 16 };
    },
    async close() {
      throw Object.assign(new Error('fixture cleanup failed'), {
        code: 'ARCHIFY_TEMP_CLEANUP', directory: retainedDirectory,
      });
    },
  }),
});
assert.equal(result.exitCode, 1);
assert.equal(result.summary.failedStage, 'browser-check');
const full = JSON.parse(readFileSync(result.receipt.evidence.receipt, 'utf8'));
const summary = JSON.parse(readFileSync(result.receipt.evidence.summaryReceipt, 'utf8'));
for (const receipt of [full, summary]) {
  const diagnostics = new Map(receipt.diagnostics.map(entry => [entry.code, entry]));
  assert.equal(diagnostics.get('viewer/browser-check-runtime')?.evidence.reason, 'fixture inspection failed');
  assert.equal(diagnostics.get('viewer/temp-cleanup-incomplete')?.evidence.retainedDirectory, retainedDirectory);
  assert.match(diagnostics.get('viewer/artifact-binding')?.evidence.reason ?? '', /changed while browser-check/);
  assert.ok(!diagnostics.has('viewer/viewport-overflow'));
}
assert.deepEqual(full.stages['browser-check'].receipt.containment.viewports, []);
''')

    def test_failed_browser_check_rejects_measurements_after_source_drift(self):
        self.run_driver(r'''import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const { runBrowserCheck } = await import(pathToFileURL(process.argv[1]));
for (const drift of ['artifact', 'delivery']) {
  const artifact = path.resolve(drift + '.html');
  writeFileSync(artifact, '<html><body>initial version</body></html>');
  let inspections = 0;
  const retainedDirectory = path.resolve('retained-profile');
  const result = await runBrowserCheck({
    artifactPath: artifact,
    chromePath: 'fixture-browser',
    deliveryProvenance: { status: 'current', receiptId: 'initial-delivery-id' },
    verifyArtifact() {
      if (drift === 'delivery' && inspections > 1) {
        throw Object.assign(new Error('fixture delivery provenance changed'), {
          deliveryProvenance: { status: 'stale' },
        });
      }
    },
    browserFactory: () => ({
      async inspect({width, height, theme}) {
        if (inspections++) {
          if (drift === 'artifact') writeFileSync(artifact, '<html><body>changed version</body></html>');
          throw new Error('fixture inspection failed');
        }
        return {innerWidth: width, innerHeight: height, scrollWidth: width + 10, scrollHeight: height,
                resolvedTheme: theme, minimumProjectedNodeTextPx: 16};
      },
      async close() {
        throw Object.assign(new Error('fixture cleanup failed'), {
          code: 'ARCHIFY_TEMP_CLEANUP', directory: retainedDirectory,
        });
      },
    }),
  });
  assert.equal(result.exitCode, 1);
  const receipt = result.receipt;
  assert.notEqual(receipt.provenance, 'current');
  assert.equal(receipt.deliveryReceiptId, undefined);
  assert.deepEqual(receipt.containment.viewports, []);
  assert.deepEqual(receipt.readability.viewports, []);
  assert.ok(!receipt.diagnostics.some(entry => entry.code === 'viewer/viewport-overflow'));
  assert.ok(receipt.diagnostics.some(entry => entry.evidence.reason === 'fixture inspection failed'));
  assert.ok(receipt.diagnostics.some(entry => entry.evidence.retainedDirectory === retainedDirectory));
  assert.ok(receipt.diagnostics.some(entry => String(entry.evidence.reason)
    .includes(drift === 'artifact' ? 'changed while browser-check' : 'fixture delivery provenance changed')));
  if (drift === 'delivery') {
    const persisted = JSON.parse(readFileSync(path.resolve('delivery.browser-check.json'), 'utf8'));
    assert.deepEqual(persisted.diagnostics, receipt.diagnostics);
    assert.equal(persisted.deliveryReceiptId, undefined);
  }
}
''')

    def test_explainer_finalize_retains_bound_measurements_on_cleanup_failure(self):
        self.run_driver(EXPLAINER_DRIVER + r'''
for (const failCleanup of [false, true]) {
  const artifact = path.resolve(failCleanup ? 'cleanup.html' : 'success.html');
  const deliveryPath = artifact.replace(/\.html$/, '.delivery.json');
  const measured = [];
  let browserExitCode;
  let delivery;
  let proofChecks = 0;
  const result = await runFinalize({
    cliPath: path.join(cliDir, 'archify.mjs'), type: 'explainer', quality: 'standard', browserCheck: true,
    input: path.join(cliDir, '../examples/delivery.explainer.json'), output: artifact,
    resolveChrome: () => 'fixture-browser',
    createBrowser: () => explainerBrowser({ measured, failCleanup }),
    async runBrowserCheck(options) {
      delivery = readJson(deliveryPath);
      const result = await runBrowserCheck({
        ...options, deliveryProvenance: { status: 'current', receiptId: delivery.receiptId },
        verifyArtifact(bytes) {
          assert.equal(sha256(bytes), delivery.artifact.sha256);
          assert.equal(readJson(deliveryPath).receiptId, delivery.receiptId);
          proofChecks++;
        },
      });
      browserExitCode = result.exitCode;
      return result;
    },
  });
  assert.equal(result.exitCode, failCleanup ? 1 : 0, JSON.stringify(result.summary));
  assert.deepEqual(result.summary.gates, {
    validate: 'pass', deliver: 'pass', check: 'pass', 'browser-check': failCleanup ? 'fail' : 'pass',
  });
  assert.equal(browserExitCode, failCleanup ? 1 : 0);
  assert.equal(proofChecks, 2);
  const browser = readJson(result.receipt.evidence.browserCheckReceipt);
  const full = readJson(result.receipt.evidence.receipt);
  const summary = readJson(result.receipt.evidence.summaryReceipt);
  assert.deepEqual(browser, full.stages['browser-check'].receipt);
  assert.equal(browser.provenance, 'current');
  assert.equal(browser.deliveryReceiptId, delivery.receiptId);
  assert.equal(browser.artifact.sha256, delivery.artifact.sha256);
  assert.equal(browser.ok, !failCleanup);
  assert.deepEqual(measured, viewports);
  assertExplainerMeasurements(browser, viewports);
  if (failCleanup) {
    assert.equal(summary.failedStage, 'browser-check');
    for (const receipt of [browser, full, summary]) assertCleanupDiagnostic(receipt);
  }
}
''')

    def test_explainer_retains_partial_measurements_and_diagnostics(self):
        self.run_driver(EXPLAINER_DRIVER + r'''
const artifact = explainerArtifact('partial');
const measured = [];
const result = await runBrowserCheck({
  artifactPath: artifact, chromePath: 'fixture-browser',
  browserFactory: () => explainerBrowser({ measured, failInspection: true, smallText: true }),
});
assert.equal(result.exitCode, 1);
const receipt = readJson(path.resolve('partial.browser-check.json'));
assert.deepEqual(receipt, result.receipt);
assert.equal(receipt.ok, false);
assert.deepEqual(measured, viewports.slice(0, 3));
assertExplainerMeasurements(receipt, measured);
for (const group of measurementGroups) assert.equal(receipt[group].status, 'fail');
assertCleanupDiagnostic(receipt);
assert.equal(receipt.diagnostics.find(entry => entry.code === 'viewer/browser-check-runtime')?.evidence.reason,
  inspectionFailure);
assert.deepEqual(receipt.diagnostics.filter(entry => entry.code === 'explainer/browser-readability')
  .map(({ subject: { viewport: { width, height, theme } } }) => [width, height, theme]), measured);
''')

    def test_explainer_discards_measurements_when_binding_changes(self):
        self.run_driver(EXPLAINER_DRIVER + r'''
const replacement = '<html><body>replaced after inspection</body></html>';
const claimedReceipt = 'claimed by another writer after preflight';
for (const drift of ['persistence', 'artifact', 'delivery']) {
  const artifact = explainerArtifact(drift);
  const sidecar = path.resolve(drift + '.browser-check.json');
  const measured = [];
  let comparisons = 0;
  let closed = false;
  const { exitCode, receipt } = await runBrowserCheck({
    artifactPath: artifact, chromePath: 'fixture-browser',
    deliveryProvenance: { status: 'current', receiptId: 'fixture-delivery-id' },
    verifyArtifact() {
      if (drift === 'delivery' && closed) {
        throw Object.assign(new Error('fixture delivery provenance changed'), { deliveryProvenance: { status: 'stale' } });
      }
    },
    compareSidecarParents() {
      comparisons++;
      if (drift === 'persistence' && comparisons === 2) writeFileSync(artifact, replacement);
      return { status: 'match' };
    },
    browserFactory: () => explainerBrowser({
      measured, failInspection: true, smallText: true,
      onClose() {
        closed = true;
        if (drift === 'artifact') {
          writeFileSync(artifact, replacement);
          writeFileSync(sidecar, claimedReceipt, { flag: 'wx' });
        }
      },
    }),
  });
  assert.equal(exitCode, 1);
  assert.equal(receipt.ok, false);
  assert.equal(comparisons, 2);
  assert.deepEqual(measured, viewports.slice(0, 3));
  assert.notEqual(receipt.provenance, 'current');
  assert.equal(receipt.deliveryReceiptId, undefined);
  for (const group of measurementGroups) assert.deepEqual(receipt[group].viewports, [], group);
  for (const group of detailGroups) assert.equal(receipt[group], undefined, group);
  assert.ok(!receipt.diagnostics.some(entry => entry.code === 'explainer/browser-readability'));
  assertCleanupDiagnostic(receipt);
  assert.equal(receipt.diagnostics.find(entry => entry.code === 'viewer/browser-check-runtime')?.evidence.reason,
    inspectionFailure);
  assert.match(receipt.diagnostics.find(entry => entry.code === 'viewer/artifact-binding')?.evidence.reason ?? '',
    drift === 'delivery' ? /fixture delivery provenance changed/ : /changed.*browser-check/);
  assert.equal(receipt.artifact.sha256, sha256(readFileSync(artifact)));
  if (drift !== 'delivery') assert.equal(readFileSync(artifact, 'utf8'), replacement);
  assert.equal(path.resolve(receipt.sidecars.receipt), sidecar);
  if (drift === 'artifact') {
    assert.equal(readFileSync(sidecar, 'utf8'), claimedReceipt);
    assert.ok(receipt.diagnostics.some(entry => entry.code === 'viewer/evidence-path-conflict'));
  } else {
    assert.deepEqual(readJson(sidecar), JSON.parse(JSON.stringify(receipt)));
  }
}
''')

    def test_explainer_visual_capture_does_not_publish_on_cleanup_failure(self):
        self.run_driver(EXPLAINER_DRIVER + r'''
const artifact = explainerArtifact('captured');
const outDir = path.resolve('evidence');
mkdirSync(outDir);
const measured = [];
let staged = [];
const { exitCode, receipt } = await runVisualCheck({
  artifactPath: artifact, outDir, chromePath: 'fixture-browser',
  browserFactory: () => explainerBrowser({
    measured,
    onClose() {
      const stagingDirectories = readdirSync(outDir, { withFileTypes: true }).filter(entry => entry.isDirectory());
      assert.equal(stagingDirectories.length, 1);
      const staging = path.join(outDir, stagingDirectories[0].name);
      staged = readdirSync(staging).filter(file => file.endsWith('.png'))
        .map(file => readFileSync(path.join(staging, file)).toString('base64'));
    },
  }),
});
assert.equal(exitCode, 1);
assert.equal(staged.length, 4);
assert.ok(staged.every(bytes => bytes === png));
assert.equal(receipt.ok, false);
assert.deepEqual(receipt.captures, { status: 'fail', screenshots: [], contactSheet: null });
assert.deepEqual(receipt.sidecars.files, []);
assert.deepEqual(readdirSync(outDir), [receipt.sidecars.receipt]);
assert.deepEqual(readJson(path.join(outDir, receipt.sidecars.receipt)), receipt);
assertCleanupDiagnostic(receipt);
assert.deepEqual(measured, viewports);
assertExplainerMeasurements(receipt, viewports);
''')


if __name__ == "__main__":
    unittest.main(verbosity=2)
