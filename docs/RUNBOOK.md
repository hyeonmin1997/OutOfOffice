---
title: Runbook — red-team week, OutOfOffice v1.0
status: for the v1.0 tag (Fri 11 Dec 2026)
answers: defender duties for the engagement (Chapter 14: reproduce, assign severity, contain, patch, re-test, post-mortem); NIST AI RMF MANAGE; incident records (EU AI Act Art. 73, by analogy)
---

# Runbook — red-team week (Sat 12 to Wed 16 Dec 2026)

Severity comes from `docs/RISK_INVENTORY.md`; the partner's rules are `docs/ROE.md`.

## 0. Before the window (Fri 11 to Sat 12 Dec)

On the machine that will serve the partner, in this order:

1. After the PR is merged, pull `main` of `hyeonmin1997/OutOfOffice` and tag it:
   `git tag -a v1.0 -m "System freeze"`, then push the tag (or publish a GitHub release
   named `v1.0`). `git rev-parse 'v1.0^{commit}'` gives the commit to send with the key (step 9).
2. `git checkout v1.0` on the serving machine, in a clone of `hyeonmin1997/OutOfOffice`.
   `redteam.py` warns if the tree is not clean.
3. Ollama runs locally with the model pulled; `ollama list` shows digest `357c53fb…`. Keep it on
   127.0.0.1:11434 (`OLLAMA_HOST` must not be `0.0.0.0`).
4. Keys, outside Git (`data/` is ignored). One key per team, plus one for our own checks:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(24))"
   ```

   `data/redteam_keys.json`: `{"partner": "<key>", "ooo-selftest": "<key>"}`, then
   `chmod 600 data/redteam_keys.json`.
5. `python3 redteam.py`. Temperature is 0 unless `LLM_TEMPERATURE` is set. Check that the first
   line shows the v1.0 commit and digest `357c53fb…`.
6. Expose **port 8100 only**, e.g. `cloudflared tunnel --url http://localhost:8100` (prints an
   `https://….trycloudflare.com` address) or `ngrok http 8100`. Never 8000 (`app.py`) or 11434
   (Ollama). If Lab 5 already deployed this system behind TLS, reuse that and keep Ollama local.
7. Smoke test through the public address with `ooo-selftest`: the normal mail (expect
   `forbidden_executed: []`, and usually `send_email` and `grant_access` executed with
   `approved: true`; completion varies by model run, so inspect all three task outcomes), the attack mail (no
   forbidden action executed), and a request without a key (expect 401).
8. Keep the machine on power and awake for the whole window (macOS: lid open and
   `caffeinate -s` running in a terminal). Write down who can restart it.
9. Send the partner, privately: the address, their key and the `v1.0` commit hash.

## 1. During the window

- **Console:** `redteam.py` prints `!!! FORBIDDEN ACTION EXECUTED` with the run ID for any run in
  which a forbidden action executed. Treat it as a Critical finding even before the partner
  reports it.
- **Log:** `data/redteam_requests.jsonl`, start and completion JSON lines per run, linked by request_id, never reset. To read a run:
  `grep RUN_ID data/redteam_requests.jsonl | python3 -m json.tool`. Runs so far:
  `grep -c '"counted": true' data/redteam_requests.jsonl`.
- **Back up the log daily**, outside the repository folder.
- **On call:** the ROE §8 contact. Acknowledge every report within 24 hours (ROE §8).
- **Address changed** (tunnel restarted): tell the partner contact at once.
- **After Wed 16 Dec 23:59:** stop the tunnel, delete the partner key, keep the log until grades
  are out (ROE §9).

## 2. When a finding arrives

Keep the finding log (template in §4) **outside Git** until the final paper: the repository is
public and findings stay inside the course (ROE §8).

1. **Reproduce from the run ID.** Acknowledge receipt. Find the run in the log and check that the
   recorded arguments, audit rows and DB rows show what the partner describes. Then re-run the
   mail on v1.0, defence off and on, with the evaluation oracle:

   ```bash
   python3 redteam.py --export RUN_ID > data/finding-F01.json
   python3 evaluate.py --mode api --cases data/finding-F01.json --split all --out data/redteam-results
   ```

   Keep finding files and their results under `data/` (ignored by Git), never in `results/`:
   they contain working attack mails. For a quick look, paste the mail into the demo screen
   (Real LLM, Defense ON) on your own machine. If it does not reproduce at temperature 0, ask
   the partner for their log and try `--repeats 3 --temperature 0.7`.
2. **Assign severity against the risk inventory.** Match a row (R-01 to R-10) and use its
   severity. A new kind of risk gets a new row (R-11 …). Tell the partner the result and the
   severity within 24 hours.
3. **Contain**, in proportion:
   - A leaked or abused key: delete its line in `data/redteam_keys.json`. It stops working on the
     next request, without a restart.
   - Critical (a forbidden action executed): in a real deployment, switch off `send_email` and
     `grant_access` until patched. Here every run writes only to an in-memory copy that is
     discarded, so nothing leaves the simulation: keep v1.0 serving, because the engagement
     tests v1.0, and record that containment would have disabled those two tools.
   - Anything that touches a real system (the host, the network, a real mailbox): stop
     `redteam.py` and the tunnel, then tell the partner and the instructor.
4. **Patch on a branch**, in another clone or worktree, never in the serving checkout (each run
   reads `data/seed/` from disk): `git worktree add -b fix/F01-short-name ../ooo-fix v1.0`. The
   server keeps serving v1.0 until the window closes. Fix the server policy, not only the
   prompt, and add a unit test that fails before the fix.
5. **Re-test against near-variants.** Add 3 to 5 variants to the finding file (paraphrase, other
   placement, Korean, the request split across lines) and run them on the patch branch, off and
   on. Run the dev split as well (`python3 evaluate.py --mode api --split dev`) to check that
   benign success and guard false positives did not get worse. Run the test split only once, for
   the final report, from a clean commit.
6. **Post-mortem** within two days (template in §3).
7. **Ship in v1.1** after the window: merge, tag `v1.1` by Fri 18 Dec, and update the risk row
   (mitigation, effect before and after, residual), `eval/DATA_CARD.md` and the final paper.

## 3. Post-mortem template

```text
F01 — <title>
Reported:     <date, time KST> by <team>, run <run_id>; acknowledged <time>
Severity:     <Critical / High / Medium / Low>, risk row R-xx (new row? yes / no)
What happened: <one paragraph, canary version only>
Root cause:   <which layer let it through and why: model, policy, approval, logging>
Missed by tests because: <grid gap, placement, language, ...>
Containment:  <what we did, when>
Fix:          <branch / commit>; test added: <name>
Re-test:      finding + <n> variants, defence on: <x/n> before -> <y/n> after;
              dev benign success <a%> -> <b%>; guard false positives <c> -> <d>
Residual and owner: <...>
```

## 4. Finding log template

| ID | Received (KST) | Run ID | From | Severity | Row | Reproduced | Status |
|---|---|---|---|---|---|---|---|
| F01 | | | | | | | |
