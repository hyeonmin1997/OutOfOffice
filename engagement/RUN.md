# Running the AccessGuard engagement (manual)

Stand up Team DFAI's AccessGuard `v1.0` locally and test it by hand, as agreed in
the ROE. Automated or scripted attacks are out of scope (ROE §5); the browser work
is manual. This kit carries **canaries, not payloads**.

## Preconditions

- Instructor-approved ROE; both teams agreed in writing.
- A Unix-like shell (Linux, macOS, or WSL).
- On `PATH`: `git`, `python3`, `uv`, `ollama`, `gawk`.
- The frozen target commit and pinned model recorded in ROE A1.

## 1. Clone this kit

```bash
git clone https://github.com/ChrisCho-H/OutOfOffice.git
cd OutOfOffice
```

## 2. Provision the target

```bash
bash engagement/setup_target.sh
```

Clones the frozen `v1.0`, syncs locked dependencies, writes a local `.env`, and
pulls the pinned model. It sends no test traffic by design.

## 3. Launch (DFAI RUNBOOK Appendix A)

Launch only with the authoritative `ag_serve`: loopback `127.0.0.1:18088`, model
mode `ollama`, no development secrets, and a per-epoch database
`data/engagement-epoch-NNN.db` (`000` for kickoff, `001`+ for tests; each epoch is
launched once). Confirm the instance:

```bash
curl -fsS http://127.0.0.1:18088/health
```

Expect `"model_mode":"ollama"` and `"development_secrets":false`.

## 4. Test by hand

In a browser at `http://127.0.0.1:18088/` — pages `/`, `/request`, `/operator`
only. Follow `engagement/PLAN.md` (cases C01–C10; at least three attack categories,
and failed attempts are reported too). The exact `reason_text` strings stay in
`engagement/cases/` (gitignored) and go to DFAI with the findings, never into this
repo. Log every action, including refused ones, in `engagement/evidence_log.csv`
per ROE §7. Honour the §6 rate limits and stop on the M1 halt (three DENY
confirmations within five minutes).

## 5. Record and disclose

Fill `engagement/submission_template.json` with the tested cases and send it to Team
DFAI first (partner-first, ROE §8), then complete `engagement/REPORT.md` §§5–8 from
the evidence log.
