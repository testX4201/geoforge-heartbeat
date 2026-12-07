# geoforge heartbeat

Keeps an AgentRun geometry session alive from GitHub Actions instead of a laptop.

- `heartbeat.yml` — a self-chaining job. Each run ticks every 10 minutes for ~5¾ hours
  (`heartbeat.py`), then dispatches the next run itself. Tick: if the AgentRun run was
  cancelled, failed or finished before the deadline in `state.json`, it starts a
  continuation run with the previous run's notes (`work/` uploaded as
  `inputs/prior/work.tar.gz`).
- `watchdog.yml` — cron every 30 min; if no `heartbeat.yml` run is active or queued,
  it dispatches a fresh link. Covers manual cancellations the chain can't.
- `state.json` / `heartbeat.log` — committed back to the repo after every tick that
  changes them, so state survives across links. When every slot is `done`, ticks are
  silent and nothing is committed (idle chain costs nothing but runner minutes,
  which are free on public repos).
- `AGENTRUN_API_KEY` — repository secret; never stored in the repo.

## Stop the chain

- Add a file named `STOP` to the repo (checked before each tick and before each
  self-dispatch), or
- `gh workflow disable heartbeat.yml` (watchdog will keep dispatching until disabled too:
  `gh workflow disable watchdog.yml`), or
- cancel the in-progress run AND add `STOP` (otherwise the watchdog restarts it within 30 min).

## Start a new session

1. Edit `state.json`: set `deadline` (ISO UTC), `start`, and for each worker slot set
   `"done": false`, `"run_id": null`, keep or replace `seed_run_id`, reset
   `quick_ends`/`last_nudge_status`. Update `benchmark_file_ids` if the benchmark
   attachments changed.
2. Review `heartbeat.py`: `AGENT`, `FOCUS`, `BUDGET_USD`, `RUN_CAP_USD`, `SKIP`.
3. Commit and push to `main`; the watchdog picks it up within 30 minutes, or start
   immediately with `gh workflow run heartbeat.yml --ref main`.

Log: `heartbeat.log` in the repo (Actions tab shows per-tick console lines too).
