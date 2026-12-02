#!/usr/bin/env bash
# Self-test of zalouser_typing_patch.py on synthetic module shapes (no OpenClaw needed). Usage: tests/run_tests.sh
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; P="$HERE/../zalouser_typing_patch.py"
T="$(mktemp -d)"; fail=0
ok()  { echo "PASS  $*"; }
bad() { echo "FAIL  $*"; fail=1; }
python3 "$HERE/gen_fixtures.py" "$T/fx"; python3 "$HERE/gen_fixtures.py" "$T/ref"
# control: the UNPATCHED affected module must exhibit the bug
cp "$T/fx/v1_std.mjs" "$T/ctl.mjs"; node "$HERE/behaviour_test.mjs" "$T/ctl.mjs" >/dev/null 2>&1 && bad "control: unpatched module unexpectedly works" || ok "control: unpatched module shows the bug"
# baseline: unpatched module must show the bug (typing outside scope -> no call; here it throws No saved Zalo session)
for v in v1_std v2_alias_destructured v3_nonorm_exported; do
  cp "$T/fx/$v.mjs" "$T/$v.mjs"
  python3 "$P" --check "$T/$v.mjs" | grep -q '^WOULD-PATCH' && ok "$v: detected as affected" || bad "$v: not detected"
  python3 "$P" --apply "$T/$v.mjs" >/dev/null && node --check "$T/$v.mjs" && ok "$v: applied + node --check" || bad "$v: apply"
  node "$HERE/behaviour_test.mjs" "$T/$v.mjs" >/dev/null && ok "$v: behaviour (typing outside scope works)" || bad "$v: behaviour"
  python3 "$P" --apply "$T/$v.mjs" | grep -q 'SKIP-ALREADY' && ok "$v: idempotent" || bad "$v: idempotent"
  python3 "$P" --revert "$T/$v.mjs" >/dev/null; cmp -s "$T/$v.mjs" "$T/fx/$v.mjs" && ok "$v: revert byte-exact" || bad "$v: revert"
done
exp() { # file expected-substring expected-rc
  out="$(python3 "$P" --apply "$T/fx/$1.mjs" 2>&1)"; rc=$?
  [ "$rc" = "$3" ] && echo "$out" | grep -q "$2" && ok "$1 -> $2 (rc=$rc)" || bad "$1: got rc=$rc: $out"
  cmp -s "$T/fx/$1.mjs" "$T/ref/$1.mjs" && ok "$1: file untouched" || bad "$1: file was modified!"
}
exp n1_not_affected SKIP-NOT_AFFECTED 0
exp n2_fixed_upstream SKIP-FIXED_UPSTREAM 0
exp s1_duplicate_def "defined 2 times" 2
exp s2_no_listener "startZaloListener defined 0 times" 2
exp s3_no_type_line "no 'const type" 2
exp s4_listener_no_state "does not call getZaloSessionState" 2
rm -rf "$T"; [ $fail = 0 ] && echo "ALL TESTS PASSED" || { echo "SOME TESTS FAILED"; exit 1; }
