"""
Run as a SEPARATE process, never imported by pytest. Usage:

    python -I containment_child.py <backend_dir> <out_dir> <control|raw|full>

"raw":  enter the job only (process_containment.enter_job: no packaging check, no canary).
"full": the production path (enter_launch_containment: packaging check, job, canary). If it refuses,
        the refusal is reported and no child is attempted.
Then try to start two harmless children that would each write a marker file the moment they run:
  * a normal child (no flags);
  * a child with CREATE_BREAKAWAY_FROM_JOB (the job grants no breakaway).
"control": the same attempts without containment, to prove the marker test can detect execution.

Prints one JSON line with the actual Windows results. SYNTHETIC; never touches MetaTrader5.
"""

import json
import os
import subprocess
import sys
import time

CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def attempt(out_dir: str, name: str, flags: int) -> dict:
    marker = os.path.join(out_dir, f"{name}.marker")
    code = f"open({marker!r}, 'w').write('ran')"
    rec = {"marker": marker, "creationflags": hex(flags)}
    try:
        proc = subprocess.Popen([sys.executable, "-I", "-c", code], creationflags=flags,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        rec["create_process_returned"] = True
        try:
            rec["exit_code"] = proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
            rec["exit_code"] = "TIMEOUT (killed)"
    except OSError as error:
        rec["create_process_returned"] = False
        rec["error"] = f"{type(error).__name__} winerror={getattr(error, 'winerror', None)}: {error}"
    return rec


def main() -> None:
    backend_dir, out_dir, mode = sys.argv[1:4]
    sys.path.insert(0, backend_dir)
    result = {"mode": mode, "python": sys.executable}
    from services.elliott_wave import process_containment as pc
    try:
        result["packaged_python"] = pc.packaged_process()
    except Exception as error:  # pragma: no cover
        result["packaged_python"] = f"unknown: {error}"
    if mode == "raw":
        result["containment"] = pc.enter_job()
    elif mode == "full":
        try:
            result["containment"] = pc.enter_launch_containment()
        except pc.ContainmentError as error:
            result["refused"] = str(error)
            print(json.dumps(result))
            return
    result["normal"] = attempt(out_dir, "normal", 0)
    result["breakaway"] = attempt(out_dir, "breakaway", CREATE_BREAKAWAY_FROM_JOB)
    time.sleep(3)                                   # give any child that did start time to write
    for key in ("normal", "breakaway"):
        result[key]["marker_exists"] = os.path.exists(result[key]["marker"])
    print(json.dumps(result))


if __name__ == "__main__":
    main()
