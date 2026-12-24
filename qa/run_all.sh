#!/bin/bash
# The whole QA suite in one command:   bash qa/run_all.sh          (about 75 minutes)
#                                      QA_QUICK=1 bash qa/run_all.sh   (about 20 minutes: short soaks, robot presses every control at one size only)
# Needs python3 with playwright (chromium) and PySide6, and node. Starts the shared-ladder service locally on port 8799 if it is
# not running; never talks to the live service. Logs go to qa/out/. Exit code 0 only if everything passed.
cd "$(dirname "$0")" || exit 2
mkdir -p out
export KL_NO_WORLD=1 KL_NO_DISCORD=1 KL_ONLINE_URL=http://127.0.0.1:${QA_SERVICE_PORT:-8799} KL_LICENSE_KEY="${KL_LICENSE_KEY:-KURO-TEST-TEST-TEST-TEST}"
Q=""; [ -n "$QA_QUICK" ] && Q="--quick"
fail=0
run() {      # name, command...
  name=$1; shift
  start=$(date +%s)
  "$@" > "out/$name.log" 2>&1; code=$?
  line=$(grep -E "checks, [0-9]+ failed|all checks passed| ok$|^ok" "out/$name.log" | tail -1)
  printf "%-22s %s  (%ss)  %s\n" "$name" "$([ $code = 0 ] && echo PASS || echo FAIL)" "$(( $(date +%s) - start ))" "$line"
  [ $code = 0 ] || { fail=1; grep -E "^  - |Traceback|Error:" "out/$name.log" | head -12; }
}
if ! curl -s -o /dev/null "$KL_ONLINE_URL/health"; then
  node --no-warnings ../server/test/serve.mjs ${QA_SERVICE_PORT:-8799} > out/service.log 2>&1 &
  SVC=$!; for i in $(seq 60); do curl -s -o /dev/null "$KL_ONLINE_URL/health" && break; sleep 1; done
fi
run server_helpers  python3 t_server_unit.py
run update          python3 t_update.py
run double_start    python3 t_double_start.py
run sc2_friends     python3 t_friends_sc2.py
run api_fuzz        python3 t_api_fuzz.py
run soak_sc2        python3 t_soak_sc2.py
run soak_server     node --no-warnings soak_server.mjs
for t in titles voidgame gm oldapps; do run "server_$t" node --no-warnings ../server/test/$t.mjs; done
run ui_sc2_flow     python3 ui_sc2_flow.py
run ui_clock        python3 ui_clock.py
run ui_robot        python3 ui_robot.py $Q
run qt_friend       python3 qt_robot.py friend
run qt_shared       python3 qt_robot.py shared
[ -n "$SVC" ] && kill $SVC
[ $fail = 0 ] && echo "ALL PASSED" || echo "SOME FAILED: see qa/out/"
exit $fail
