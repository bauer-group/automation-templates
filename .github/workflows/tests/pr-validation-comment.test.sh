#!/usr/bin/env bash
#
# Regression test for the pull request comment of ../modules-pr-validation.yml.
#
# The table read context.payload.inputs and context.payload.steps. The payload is
# the event, which holds neither, so every check was shown as "SKIP" whatever had
# happened - next to a details column that said "success" or "failure". The step now
# gets the inputs and the step outcomes through env. This pins:
#
#   - an enabled check shows PASS or FAIL as its step ended, with its details;
#   - a disabled check, and a secret scan without an engine, shows SKIP, Disabled;
#   - an enabled check whose step did not run shows SKIP, skipped;
#   - the comment is created once and updated afterwards.
#
# The real script runs in node with the real env expressions of the step and a
# stand-in for the github client, so nothing is sent.
#
# Needs bash, node and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/pr-validation-comment.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
command -v node > /dev/null || { echo "FATAL: node is required"; exit 1; }
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I - "$SCRIPT_DIR/../modules-pr-validation.yml" "$WORK/step.json" <<'PYEOF' || { echo "FATAL: comment step not found"; exit 1; }
import json, sys, yaml
steps = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))["jobs"]["pr-validation"]["steps"]
step = next(s for s in steps if "Comment on PR" in s["name"])
json.dump({"env": step["env"], "script": step["with"]["script"]}, open(sys.argv[2], "w", encoding="utf-8"))
PYEOF

cat > "$WORK/run.cjs" <<'EOF_JS'
const step = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
let failed = 0;
const check = (label, ok, ...detail) => {
  console.log(`  ${ok ? 'ok  ' : 'FAIL'} ${label}`);
  if (!ok) { failed += 1; detail.forEach((line) => console.log(`         ${line}`)); }
};

// ${{ }} of inputs and steps, with the operators JavaScript shares with it.
const fill = (text, values) => String(text).replace(/\$\{\{\s*(.*?)\s*\}\}/gs, (_, expr) => {
  const js = expr.replace(/\b(?:inputs|steps)\.[\w.-]+/g, (name) => `(values[${JSON.stringify(name)}] ?? '')`);
  return String(new Function('values', `return ${js}`)(values));
});

async function comment(values, existing = []) {
  const calls = [];
  const record = (name) => async (args) => calls.push([name, args]);
  const github = { rest: { issues: {
    listComments: async () => ({ data: existing }), createComment: record('create'), updateComment: record('update') } } };
  const context = { repo: { owner: 'o', repo: 'r' }, issue: { number: 1 }, payload: { pull_request: { number: 1 } } };
  const env = Object.fromEntries(Object.entries(step.env).map(([name, value]) => [name, fill(value, values)]));
  await new AsyncFunction('github', 'context', 'process', fill(step.script, values))(github, context, { env });
  return calls;
}

const DEFAULTS = { 'inputs.enable-commit-lint': true, 'inputs.enable-security-scan': true,
  'inputs.enable-license-check': true, 'inputs.security-scan-engine': 'gitleaks',
  'steps.summary.outputs.validation-passed': 'true', 'steps.commits.outcome': 'success',
  'steps.security.outcome': 'success', 'steps.security.outputs.security-score': '100',
  'steps.license.outcome': 'success', 'steps.license.outputs.compliance-status': 'compliant' };

async function rows(label, changes, commits, security, license) {
  const [[, { body }]] = await comment({ ...DEFAULTS, ...changes });
  const table = body.split('\n').map((line) => line.trim()).filter((line) => /^\| (Conv|Sec|Lic)/.test(line));
  const want = [`| Conventional Commits | ${commits} |`, `| Security Scan | ${security} |`,
    `| License Compliance | ${license} |`];
  check(label, JSON.stringify(table) === JSON.stringify(want), ...want.map((l) => `expected ${l}`),
    ...table.map((l) => `got      ${l}`));
}

(async () => {
  const COMMITS = '✅ PASS | success', SECURITY = '✅ PASS | Score: 100/100', LICENSE = '✅ PASS | compliant';
  const OFF = '⏭️ SKIP | Disabled';
  await rows('every check passed', {}, COMMITS, SECURITY, LICENSE);
  await rows('every check failed', { 'steps.commits.outcome': 'failure', 'steps.security.outcome': 'failure',
    'steps.security.outputs.security-score': '40', 'steps.license.outcome': 'failure',
    'steps.license.outputs.compliance-status': 'non-compliant' },
  '❌ FAIL | failure', '❌ FAIL | Score: 40/100', '❌ FAIL | non-compliant');
  await rows('every check disabled', { 'inputs.enable-commit-lint': false, 'inputs.enable-security-scan': false,
    'inputs.enable-license-check': false, 'steps.commits.outcome': 'skipped', 'steps.security.outcome': 'skipped',
    'steps.security.outputs.security-score': '', 'steps.license.outcome': 'skipped',
    'steps.license.outputs.compliance-status': '' }, OFF, OFF, OFF);
  for (const engine of ['none', '']) {
    await rows(`secret scan enabled with engine '${engine}'`, { 'inputs.security-scan-engine': engine,
      'steps.security.outcome': 'skipped', 'steps.security.outputs.security-score': '' }, COMMITS, OFF, LICENSE);
  }
  await rows('an enabled check that did not run', { 'steps.security.outcome': 'failure',
    'steps.security.outputs.security-score': '', 'steps.license.outcome': 'skipped',
    'steps.license.outputs.compliance-status': '' }, COMMITS, '❌ FAIL | failure', '⏭️ SKIP | skipped');

  const [first] = await comment(DEFAULTS);
  check('the first run creates the comment', first[0] === 'create' && first[1].issue_number === 1, first[0]);
  const [second] = await comment(DEFAULTS,
    [{ id: 7, user: { login: 'github-actions[bot]' }, body: first[1].body }]);
  check('the next run updates it', second[0] === 'update' && second[1].comment_id === 7, second[0]);

  console.log(failed === 0 ? '\nall checks passed' : `\n${failed} check(s) failed`);
  process.exit(failed ? 1 : 0);
})();
EOF_JS
node "$WORK/run.cjs" "$WORK/step.json"
