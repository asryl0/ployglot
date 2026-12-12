// Isolated Node.js profiler wrapper measuring real hrtime duration and heap/RSS memory.
const fs = require('fs');
const vm = require('vm');

const scriptPath = process.argv[2];
const reportPath = process.argv[3];
if (!scriptPath || !reportPath) process.exit(2);

const code = fs.readFileSync(scriptPath, 'utf-8');
let stdoutBuf = '';
let stderrBuf = '';
const origLog = console.log;
const origErr = console.error;
console.log = (...args) => { stdoutBuf += args.map(String).join(' ') + '\n'; };
console.error = (...args) => { stderrBuf += args.map(String).join(' ') + '\n'; };

const memBefore = process.memoryUsage();
const t0 = process.hrtime.bigint();
let exitCode = 0;
let errMsg = null;

try {
  const mod = { exports: {} };
  const fn = new Function('require', 'console', 'process', 'exports', 'module', code);
  fn(require, console, process, mod.exports, mod);
} catch (err) {
  exitCode = 1;
  errMsg = err && err.stack ? String(err.stack) : String(err);
  stderrBuf += errMsg + '\n';
} finally {
  const t1 = process.hrtime.bigint();
  const memAfter = process.memoryUsage();
  console.log = origLog;
  console.error = origErr;
  const durationMs = Number(t1 - t0) / 1e6;
  const peakHeapKb = Math.round(Math.max(memBefore.heapUsed, memAfter.heapUsed) / 1024 * 100) / 100;
  const rssKb = Math.round(memAfter.rss / 1024 * 100) / 100;

  fs.writeFileSync(
    reportPath,
    JSON.stringify({
      exit_code: exitCode,
      duration_ms: Math.round(durationMs * 1000) / 1000,
      current_memory_kb: peakHeapKb,
      peak_memory_kb: rssKb,
      stdout: stdoutBuf.slice(0, 16384),
      stderr: stderrBuf.slice(0, 16384),
      error: errMsg,
    }),
    'utf-8'
  );
}
process.exit(exitCode);
