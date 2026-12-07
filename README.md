# geoforge heartbeat

Keeps the AgentRun "Olympiad Geometry Forge" session alive. A GitHub Actions job ticks every 10 minutes
(`heartbeat.py`): if the run was cancelled, failed or finished before the deadline in `state.json`, it starts
a continuation run with the previous run's notes. Each job runs ~5¾ hours and then starts the next one itself.

- Log: `heartbeat.log`. State: `state.json` (deadline, current run).
- Stop: add a file named `STOP` to the repo (or `gh workflow disable heartbeat.yml`).
- Secret: `AGENTRUN_API_KEY` (repository secret; never in this repo).
