#!/usr/bin/env python3
"""Keep the Olympiad Geometry Forge AgentRun run going for 24 h or until the budget is spent.

Run every ~10 minutes (launchd). Each tick:
  working/queued/paused  -> nothing
  completed / stopped    -> follow-up message "keep going"
  input_required         -> answer "continue" (unless it is waiting on the spend cap -> stop)
  failed / cancelled     -> start a new run, handing over the previous run's work/ as a tarball
Stops for good after the deadline or once total spend reaches the budget.
"""
import io, json, os, socket, sys, tarfile, time, urllib.error, urllib.request
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
LOG = os.path.join(HERE, "heartbeat.log")
API = "https://api.agentrun.ai/v2"
AGENT = "01a2394d-ac02-7000-a25b-cd42f36a4e9e"
BUDGET_USD = 495.0        # stop before the OpenAI partner credit ($500) is exhausted
RUN_CAP_USD = 250.0
QUICK_END_LIMIT = 6
# Small cash hold per run ($1) so several workers fit in the cash balance; the rest is partner-credit allowances.
LIMIT_ALLOWANCES = [{"provider": "openai", "usd": 150.0}, {"provider": "groundbox", "usd": 5.0}, {"provider": "monid", "usd": 3.0}]       # consecutive follow-ups that end within one tick -> give up

_orig = socket.getaddrinfo   # force IPv4: one IPv6 address of this Mac is blocked by Cloudflare
socket.getaddrinfo = lambda h, p, f=0, *a, **k: _orig(h, p, socket.AF_INET, *a, **k)

def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%SZ} {msg}"
    print(line)
    with open(LOG, "a") as fh:
        fh.write(line + "\n")

def token():
    if os.environ.get("AGENTRUN_API_KEY"):
        return os.environ["AGENTRUN_API_KEY"]
    with open(os.path.expanduser("~/.config/agentrun/config.json")) as fh:
        return json.load(fh)["api_key"]

def call(method, path, body=None, raw=False, ctype="application/json", url=None):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(url or API + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": ctype,
                                          "User-Agent": "geoforge-heartbeat/1.0 (curl/8.7.1)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = r.read()
            return r.status, (out if raw else json.loads(out or b"{}"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(txt)
        except ValueError:
            return e.code, {"error": txt[:500]}

def load():
    with open(STATE) as fh:
        return json.load(fh)

def save(s):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(s, fh, indent=1)
    os.replace(tmp, STATE)

def run_spend(run):
    c = run.get("cost") or {}
    return float(c.get("usd") or c.get("so_far_usd") or 0)

def hours_left(s):
    return (datetime.fromisoformat(s["deadline"]) - datetime.now(timezone.utc)).total_seconds() / 3600

FOCUS = {
    "A": ("You are worker A: work ONLY on Track A (conditional triangle geometry). NEW 72-HOUR ROUND (Dec 8-11). "
          "PHASE 1 (about the first 24 hours): RESUME A11 as a REFEREE/POLISH pass, not new exploration. Read work/A11 files, PAUSED.md and "
          "FINAL_REPORT.md. (a) Referee line by line, as a hostile IMO coordinator, the synthetic proofs of: TX=TY implies T strictly inside the "
          "incircle (S31); B,O,I,T concyclic implies angle A or C = 60 degrees (S37); 2BC < AB+AC; the 112.5-degree and sharp 13-13-22 cutoffs. "
          "Fix every gap or mark the step false. (b) For the Fermat-free version of the 60-degree problem (equilateral ACE on the far side of AC, "
          "circle BOI meets BE again at P, PA+PC=PE iff angle A or C = 60), give a synthetic argument for triangles with an angle of at least 120 degrees, "
          "or state the hypothesis needed. (c) Try once more to close the last region of |B-C| < 45 degrees (90 < C < 109.47, A < B, C-B >= 45). "
          "(d) Write clean contest-ready LaTeX (evan.sty) for the best one or two problems, stated WITHOUT the words Fermat point "
          "(define T by angle ATB = angle BTC = 120 degrees, or by the equilateral-triangle/Ptolemy-equality trick), each with one full synthetic solution, "
          "a difficulty estimate and a bash-resistance note. Put them in work/accepted/ only if they pass every gate. "
          "PHASE 2 (the remaining time): start NEW triangle configurations (A13, A14, ...), one at a time in depth mode, each combining two ideas, not "
          "involving the OI line or the Fermat point, and not repeating anything in rejected.md or the A12 notes. "
          "Rules throughout: SYNTHETIC proofs only (no coordinate/analytic/certificate proofs; bashing is only an adversarial test, and a statement a "
          "routine bash kills must be repaired or replaced). Prefer length/angle conditions, few circles, metric/angle over tangency. Prefer statements "
          "whose objects are in the IMO syllabus, with no named special points beyond O, I, H, G and the excenters. NUMERICS (Ryan): ordinary double "
          "precision only, 8 significant digits (tolerance ~1e-8) is enough; NEVER use mpmath / 50-300-digit high precision. Keep DEEP.md, STATUS.md "
          "and the candidate folders current after every step so the next run continues exactly where you are. The session lasts 72 hours: do not wrap "
          "up or write a final report before the deadline."),
    "B": "You are worker B of a parallel team: work ONLY on Track B (Andy vs Bob construction problems). Another worker handles Track A.",
    "C": "You are worker C of a parallel team: take the single most promising unresolved lead from either track and go deep on it for hours "
         "(full synthetic proof, hostile bash/cheese audit) before moving on. Workers A and B handle breadth.",
}
PEER_NOTE = ("Files under inputs/prior/peers/ (inside the archive: peers/) are other workers' rejection lists and status: "
             "read them and never repeat a rejected idea or toolset. ")

def nudge_text(s, slot):
    h = hours_left(s)
    return (f"Heartbeat from Ryan's scheduler: about {h:.1f} hours of the 72-hour session remain and budget remains. "
            f"Do not stop and do not wrap up or write a final report before the deadline. {FOCUS[slot]} Update work/STATUS.md, then continue with the next candidate, "
            "following your instructions. Keep work/FINAL_REPORT.md current.")

SKIP = ("work/toolchain/", "work/build/", "work/background/", "work/vendor/", "work/.deps/")

def add_run_files(tar, run_id, prefix, only=None):
    from concurrent.futures import ThreadPoolExecutor
    st, files = call("GET", f"/runs/{run_id}/files")
    want = []
    for f in (files.get("files") or []):
        p = f["path"]
        if not p.startswith("work/") or p.startswith(SKIP) or (f.get("size_bytes") or 0) > 300_000:
            continue
        if p.endswith((".pyc", ".csv")) or (p.endswith(".json") and "/search" in p.lower()):
            continue
        if only and p not in only:
            continue
        want.append(p)
    def get(p):
        for _ in range(3):
            st2, data = call("GET", f"/runs/{run_id}/files/{p}", raw=True)
            if st2 == 200:
                return p, data
            time.sleep(3)
        return p, None
    with ThreadPoolExecutor(8) as ex:
        for p, data in ex.map(get, want):
            if data is not None:
                ti = tarfile.TarInfo(prefix + p); ti.size = len(data); tar.addfile(ti, io.BytesIO(data))

def start_run(s, slot, seed_run_id):
    """Start a run for a slot. Its own previous work (or the seed run's) becomes inputs/prior/work.tar.gz,
    plus peers' rejected.md/STATUS.md under peers/<slot>/."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        if seed_run_id:
            add_run_files(tar, seed_run_id, "")
        for other, o in s["slots"].items():
            if other != slot and o.get("run_id"):
                add_run_files(tar, o["run_id"], f"peers/{other}/", only={"work/rejected.md", "work/STATUS.md"})
    st, up = call("POST", f"/files?path=prior/work.tar.gz", buf.getvalue(), ctype="application/octet-stream")
    prior_id = (up.get("file") or {}).get("file_id")
    ids = s["benchmark_file_ids"] + ([prior_id] if prior_id else [])
    msg = ("Continue the 72-hour geometry session (it is NOT a one-day session; ignore any 24-hour limit in your instructions). The previous work/ folder is in "
           "inputs/prior/work.tar.gz: extract it first (mkdir -p work && tar xzf inputs/prior/work.tar.gz -C .), read STATUS.md, LOG.md, "
           "rejected.md and accepted/, then continue where it left off. ALSO extract inputs/prior/restore-a11.tar.gz (tar xzf inputs/prior/restore-a11.tar.gz -C work): work/restore/ holds the ORIGINAL Dec 4-6 A11 write-ups (S31-incircle-main.tex + S31-README.md with the exact TX=TY premise, S37, S46, S23, S25-S26, A11-PAUSED.md, rejected.md, FINAL_REPORT.md) and the A12 write-ups; they were lost from the handover chain, so treat them as authoritative inputs. " + PEER_NOTE + FOCUS[slot] + " "
           "Do NOT try to install LaTeX: the sandbox network blocks CTAN/TinyTeX/Tectonic bundles. Python (numpy/sympy/mpmath via pip, "
           "installed outside work/) is enough; write .tex source only. Avoid long-running find/grep over large trees; "
           f"run anything slow with bash_background. About {hours_left(s):.1f} hours remain.")
    return call("POST", f"/agents/{AGENT}/runs",
                {"input": {"content": msg}, "file_ids": ids, "max_cost_usd": RUN_CAP_USD, "effort": "high"})

def tick_slot(s, slot):
    o = s["slots"][slot]
    if not o.get("run_id"):
        st2, r = start_run(s, slot, o.get("seed_run_id"))
        log(f"[{slot}] start -> {st2} {json.dumps(r)[:200]}")
        if st2 < 300 and r.get("run_id"):
            o["run_id"] = r["run_id"]; o["quick_ends"] = 0; o["last_nudge_status"] = None
        return
    st, run = call("GET", f"/runs/{o['run_id']}")
    if st != 200:
        log(f"[{slot}] GET run {o['run_id']} -> {st} {json.dumps(run)[:200]}"); return
    status, state = run.get("status"), run.get("state")
    log(f"[{slot}] run {o['run_id']} status={status}/{state} hours_left={hours_left(s):.1f}")
    if hours_left(s) <= 0:
        if status in ("working", "queued", "paused"):
            call("POST", f"/runs/{o['run_id']}/messages", {"content":
                 "Heartbeat: deadline reached. Finish the current step, write work/FINAL_REPORT.md and work/STATUS.md, then stop."})
        o["done"] = True; return
    if status in ("queued", "working", "paused"):
        o["quick_ends"] = 0
        if not o.get("focus_sent"):
            st2, r = call("POST", f"/runs/{o['run_id']}/messages", {"content": "Scheduler update: " + FOCUS[slot] +
                          " Other workers' rejection lists will be supplied on restarts under inputs/prior/peers/."})
            log(f"[{slot}] focus steer -> {st2}"); o["focus_sent"] = st2 < 300
        return
    if status in ("completed", "input_required"):
        if o.get("last_nudge_status") == "sent":
            o["quick_ends"] = o.get("quick_ends", 0) + 1
        if o.get("quick_ends", 0) >= QUICK_END_LIMIT:
            log(f"[{slot}] STOP: keeps ending immediately"); o["done"] = True; return
        st2, r = call("POST", f"/runs/{o['run_id']}/messages", {"content": nudge_text(s, slot)})
        log(f"[{slot}] follow-up -> {st2} {json.dumps(r)[:200]}")
        if not (st2 in (402, 409) or (st2 >= 400 and "not_continuable" in json.dumps(r))):
            o["last_nudge_status"] = "sent" if st2 < 300 else f"err{st2}"; return
        status = "failed"
    if status in ("failed", "cancelled"):
        st2, r = start_run(s, slot, o["run_id"])
        log(f"[{slot}] restart -> {st2} {json.dumps(r)[:200]}")
        if st2 < 300 and r.get("run_id"):
            o["history"] = o.get("history", []) + [o["run_id"]]
            o["run_id"] = r["run_id"]; o["quick_ends"] = 0; o["last_nudge_status"] = None; o["focus_sent"] = True

def main():
    s = load()
    if all(o.get("done") for o in s["slots"].values()):
        return  # session over: idle silently so loop.sh commits nothing
    log(f"tick ({os.environ.get('GITHUB_ACTIONS') and 'github' or 'local'})")
    for slot in sorted(s["slots"]):
        if s["slots"][slot].get("done"):
            continue
        try:
            tick_slot(s, slot)
        except Exception as e:
            log(f"[{slot}] ERROR {type(e).__name__}: {e}")
        save(s)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never crash launchd loop silently
        log(f"ERROR {type(e).__name__}: {e}")
        sys.exit(1)
