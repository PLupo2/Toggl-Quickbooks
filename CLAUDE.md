# TimeSync (Toggl-Quickbooks)

Syncs time entries from Toggl Track to QuickBooks Online as TimeActivity records, using a tag-based approval workflow. Web UI at timesync.pltheatrical.com.

**One system exists in this repo now.** The FastAPI service (`service/`) is what serves production traffic. The Google Apps Script system that preceded it (described in Phase 3 history below) was demolished 2026-09-03 — see "LEGACY SYSTEM — DEMOLISHED" below for exactly what was removed and what wasn't.

## LEGACY SYSTEM — DEMOLISHED 2026-09-03

The original Google Apps Script system (bound to a Google Sheet, Toggl Track API v9 + QBO REST via OAuth, web UI on GitHub Pages, Cloudflare Worker proxying `/api/*`) was retired from live traffic 2026-08-13 (Phase 3.5 cutover) and demolished after the Phase 3.6/3.7 burn-in + dormancy window. Removed from this repo and from Cloudflare/GitHub:
- All root-level Apps Script source: `Auth.gs`, `Config.gs`, `Mappings.gs`, `Menu.gs`, `QuickBooks.gs`, `Toggl.gs`, `WebAPI.gs`, `appsscript.json`
- clasp project files: `.clasp.json` (scriptId `1Ttcjyi8ddzMK8mQUpzPooeaT3zt6JowdrNGzQEuFwuy9g9ItHcDtWyiy`, not deleted from Google Drive/Apps Script itself — only the local clasp mirror), `.claspignore`
- `worker/` directory (Cloudflare Worker source, `timesync-api-proxy`) and the deployed Worker script itself (deleted from Cloudflare via API)
- `.github/workflows/deploy-pages.yml` (GitHub Actions Pages deployment), and GitHub Pages was disabled on the repo (`PLupo2/Toggl-Quickbooks`)
- A final in-flight change (Back Office preflight-corrections check, `Toggl.gs`/`WebAPI.gs`) was committed to git history before deletion so the work isn't lost even though the files are gone.

**Explicitly NOT removed, because both are live production for the current FastAPI system, not legacy:**
- `web/` — the static UI directory. It was originally built for GitHub Pages, but Phase 3 repointed the FastAPI service to serve it directly (`service/app.py` mounts `web/` as static files) rather than porting it. It is the live UI today.
- The Cloudflare Access app named "TimeSync" (`8eddb196-3382-425c-85e3-15dc49f4bfc2`, hostname-scoped to `timesync.pltheatrical.com`) — this is the same Access app that gated the old system and now gates the live FastAPI service; there was never a separate legacy-only policy.

`docs/` (`DEPLOYMENT.md`, `OAUTH_SETUP.md`, `TEST_CASES.md`) documents the old system and was left in place as historical reference, not deleted.

## PHASE 3 — FastAPI on the Mac Mini (LIVE — serving timesync.pltheatrical.com since 2026-08-13)

**Motivation:** a 2026-08-12 root-cause diagnosis (spec doc) measured Apps Script's `/exec → googleusercontent.com` serving layer at ~29% first-attempt failure / ~10% hard-fail on dashboard reads, with multi-minute dead windows. Four prior mitigation rounds narrowed but could not fix it. Philip approved a full migration off Apps Script rather than a fifth mitigation (2026-08-12, rulings R1–R5, spec doc).

**Target:** one FastAPI service in Docker (container `timesync`, port 5175) serving both the web UI and API at `timesync.pltheatrical.com`, behind the same (already-existing, hostname-scoped) Cloudflare Access app. `timesync.db` (SQLite) replaces the Google Sheet for `Sync_Log` + `Config`. QBO/Toggl tokens vend from PLT Core. Sandbox toggle retired (Core vends production only). Full rulings/scope/acceptance: Phase 3 entry in the spec doc.

**Status: Phases 3.1–3.5 of 7 complete and verified. Phase 3.5 (all 6 steps) EXECUTED 2026-08-13** — DNS points at the tunnel, the FastAPI service on the Mac Mini is what's actually serving `timesync.pltheatrical.com`, and the Apps Script/Worker/Pages system is no longer live traffic. Step 6 (Philip's real Cloudflare Access click-through sign-off): the 03:21–03:29 UTC browser session that filtered to 2026-08-10 and ran job `028aba9e-ad2c-45a1-bac5-b157cbb60f32` (11 synced, 0 failed, 11 already-synced) was **confirmed by Philip in-channel 2026-08-12 23:36 EDT** to be him. Step 6 is DONE — the 3.6 burn-in window is now active. **Burn-in watchlist:** the transient `401` on a `getSyncJobStatus` poll at 03:28:02 UTC (self-recovered 47s later) — `auth.py`'s first real exercise against a genuine Cloudflare-issued JWT — flag it if it recurs during burn-in.

**2026-08-13 post-cutover fixes (commit c44914a) + frozen-counter closure:** (1) Cache middleware — Cache-Control: no-cache on all static/index responses; no deploy can serve stale UI again and no cache purge is ever needed for this app. (2) Sync scoping — sync_approved_entries filters to Approved + not-already-synced before the walk (idempotency guard unchanged, consulted earlier). (3) Progress text is "X of Y processed"; sync_job gained total_entries (in-place ALTER TABLE on the live DB). (4) The one stale edge object (cached ~04:32 UTC under the old max-age=14400) was manually purged by Philip ~05:10 UTC; X-of-Y verified live by Philip. **Diagnostic fingerprints for future front-end confusion:** status polls arriving WITHOUT a jobId param = browser running pre-102b6d5 JS; a Cloudflare purge cannot reach browser caches; Chrome's normal reload does NOT revalidate JS subresources (hard refresh does); hash-compare live-served vs container vs repo before trusting any "verified live" claim about front-end code. Portfolio-wide cache lesson + Back Office exposure recorded in the Infrastructure Reference doc.

- ✅ **3.1 Prerequisites**: PLT Core service key issued (`timesync`, scopes `token:qbo`+`token:toggl`, id 40) → `~/secrets/plt_core_timesync_api_key.txt`. CF Access AUD written → `~/secrets/cf_access_timesync_aud.txt`. Both verified live.
- ✅ **3.2 Build**: Full service built at `service/` (11 Python files) + `Dockerfile` + `docker-compose.yml`. Real port-scope audit found most of QuickBooks.gs and large parts of Toggl.gs are dead code with zero reachability — not ported. All 3,200 `Sync_Log` rows imported into `timesync.db` (a real Sheets date/duration serialization bug was caught and correctly reverse-engineered before trusting the import — verified against known QBO ground truth). Every module verified against real live data during the build, not fakes. **Found and fixed mid-build**: routes were initially built as per-resource REST paths before realizing the actual frontend always calls one `/api` endpoint with an `action` field — rewritten to match. Real Docker image built and run; healthy, all 11 actions HTTP-verified.
- ✅ **3.3 Local verification**: real Playwright browser render check (not just curl/TestClient) across all 5 pages. Caught a real bug TestClient testing missed: an exception-handler class mismatch (`fastapi.exceptions.HTTPException` vs `starlette.exceptions.HTTPException` — different classes in the installed version) meant auth failures returned an unnormalized body and crashed the dashboard instead of showing a clean error. Fixed and re-verified.
- ✅ **3.4 Internal parity gate**: (a) `service/parity_check.py` diffed all comparable read actions old-vs-new. Found and fixed two real gaps the 3.2 import missed — Phase 3.2 imported `Sync_Log` history but never the live Config sheet's actual *values*: `TOGGL_API_BUDGET` (live=220, was defaulted 180) and `DEFAULT_SERVICE_ITEM_ID`/`NAME` (live=`1`/`Services`, was blank — functionally significant, the fallback for untasked entries). A third diff (explicit `START_DATE`/`END_DATE` on the live sheet) was confirmed by Philip to be a stale leftover, correctly left unimported. (b) Ran a real `syncApproved` against the new service for the first time — 13 entries (everything approved-and-unsynced in the last 2 weeks). Pre-verified resolution for all 13 before writing. Completed in 28s: 13 synced, 0 failed, 496 already-synced. Independently verified in QBO **by canonical ID** (not name-fuzzy-matching, which gave a false alarm on differently-worded-but-correct item names on the first attempt — caught and redone properly): all 13 exact matches. Confirmed the Toggl-side `Synced` tag landed on all 13 source entries too.
- ✅ **3.5 Cutover steps 1-5 EXECUTED 2026-08-13.** Tunnel ingress rule added to `~/.cloudflared/config.yml` (`timesync.pltheatrical.com` → `http://localhost:5175`), daemon reloaded and confirmed serving (public request to `https://timesync.pltheatrical.com/` returns a genuine Cloudflare Access login redirect, not the old GitHub Pages response). Worker route `ea86f3edffce491cbbdc02a67c6576a1` deleted (confirmed gone via API — code 10007). DNS record `64e9d96d1dd953231de8cb5bfddc9692` repointed to `ca143e70-40b0-48b9-883e-32872f4363a5.cfargotunnel.com` (modified_on 2026-08-13T03:13:57Z). Step 4 (Sync_Log delta check) verified *retroactively* in a follow-up session (the execution session hit a context-fill error right after completing the flip, before it could confirm/report) — since the old system's HTTP path was already gone (route deleted, no workers.dev fallback enabled), verification used the Toggl API directly instead: all 33 entries tagged "Synced" in the last 3 days cross-checked present in the new system's `sync_log` (3,709 rows = 3,200 original import + 509 from the 3.4 test batch). No gap, no duplicate-QBO-write risk. **Step 6 (Philip's real click-through sign-off through actual Cloudflare Access) is DONE** — confirmed by Philip in-channel 2026-08-12 23:36 EDT that the 03:21 UTC session was him. Rollback (step 7 below) remains ready and untested-because-unneeded.

  <details><summary>Original step-by-step plan (for reference / rollback)</summary>

  **Pre-flight facts (as of 2026-08-13 planning pass):** DNS record id `64e9d96d1dd953231de8cb5bfddc9692` (CNAME → `plupo2.github.io`, proxied). Worker route id `ea86f3edffce491cbbdc02a67c6576a1` (`timesync.pltheatrical.com/api*` → script `timesync-api-proxy`). Tunnel id `ca143e70-40b0-48b9-883e-32872f4363a5`, config at `~/.cloudflared/config.yml`, credentials at `~/.cloudflared/ca143e70-40b0-48b9-883e-32872f4363a5.json`. TimeSync's Cloudflare Access app is hostname-scoped to exactly `timesync.pltheatrical.com` (no path restriction) — confirmed it needs zero changes for the origin swap. Delta-import gap was 0 at planning time (old system's Sync_Log still exactly 3,200 rows, unchanged since the original Phase 3.2 export) — re-check, don't assume, at execution time.

  1. **Add tunnel ingress rule** — edit `~/.cloudflared/config.yml`, insert before the `service: http_status:404` catch-all (must stay last):
     ```yaml
     - hostname: timesync.pltheatrical.com
       service: http://localhost:5175
     ```
  2. **Reload the tunnel daemon**: `sudo launchctl kickstart -k system/com.cloudflare.cloudflared` — this is `com.cloudflare.cloudflared`, NOT Stage Manager (`com.plt.stage-manager`), so it's outside that protection clause and safe to restart independently.
  3. **Verify the tunnel is actually serving the new origin before touching DNS** — confirm ingress live so a DNS flip doesn't point traffic at something broken.
  4. **Final Sync_Log delta check + import** — re-pull the old system's `getSyncLog` total (via the Worker + TimeSync's existing reusable CF Access service token, `~/secrets/timesync_cf_client_id.txt`/`_secret.txt` — same method used throughout Phase 3 testing, no new secret needed). If it's grown past 3,200, import just the new rows, deduped by `toggl_entry_id` — `service/import_sync_log.py` is initial-import-only (aborts on a non-empty table), so this needs a small delta-aware variant, not a reuse as-is. If still 3,200, this step is a confirmed no-op.
  5. **DNS repoint + Worker route deletion, same change, route first:**
     ```bash
     # a) delete the Worker route (stops /api* interception before DNS even moves)
     curl -X DELETE "https://api.cloudflare.com/client/v4/zones/f8560ea50c7d4be88bc51ebfd022c1ea/workers/routes/ea86f3edffce491cbbdc02a67c6576a1" \
       -H "Authorization: Bearer $(cat ~/secrets/cloudflare_wrangler_token.txt)"
     # b) repoint DNS to the tunnel
     curl -X PATCH "https://api.cloudflare.com/client/v4/zones/f8560ea50c7d4be88bc51ebfd022c1ea/dns_records/64e9d96d1dd953231de8cb5bfddc9692" \
       -H "Authorization: Bearer $(cat ~/secrets/cloudflare_api_token.txt)" -H "Content-Type: application/json" \
       -d '{"type":"CNAME","name":"timesync.pltheatrical.com","content":"ca143e70-40b0-48b9-883e-32872f4363a5.cfargotunnel.com","proxied":true}'
     ```
     Route deletion needs `cloudflare_wrangler_token.txt` (Workers+routes scope); DNS PATCH needs `cloudflare_api_token.txt` (DNS-only scope) — see Credentials Model in global CLAUDE.md.
  6. **Philip click-through sign-off** immediately post-flip, on the real `https://timesync.pltheatrical.com`, through actual Cloudflare Access — **not** the service-token bypass used for all Phase 3 testing so far. This is the first time the real container's real `auth.py` JWT-verification path is exercised against a genuine Cloudflare-issued token; everything through Phase 3.4 went through FastAPI's TestClient or the service-token bypass, never this exact path. Watch closely, don't assume proven.
  7. **Rollback** (ready in advance, not drafted only if needed): PATCH DNS record `64e9d96d1dd953231de8cb5bfddc9692` back to `{"content":"plupo2.github.io"}`, and recreate the Worker route (same pattern `timesync.pltheatrical.com/api*`, script `timesync-api-proxy`) if truly reverting. A few minutes end to end.

  </details>

- ✅ **3.6 burn-in COMPLETE** (window started 2026-08-13 ~23:36 EDT). No recurrence of the transient `getSyncJobStatus` 401 during burn-in.
- ✅ **3.7 demolition COMPLETE (2026-09-03).** Apps Script source, clasp files, `worker/`, the deployed Cloudflare Worker script, and the GitHub Pages workflow/site were all removed — see "LEGACY SYSTEM — DEMOLISHED" near the top of this file for the full list. Phase 3 (all 7 steps) is now fully closed out.

**Note on handoff files:** `~/Projects/stage-manager/state/timesync-handoff.json` has been observed getting cleared/consumed automatically (twice now, not always tied to an explicit restart mention) — treat it as a single-use aid for an imminent restart, NOT a durable record. This CLAUDE.md file, committed to git, is the durable source of truth for Phase 3 continuity.

**Full narrative handoff** (what was done, exact commands/commits, what remains, blockers): `~/Projects/stage-manager/state/timesync-handoff.json` — written 2026-08-12 specifically so a Stage Manager daemon restart can't lose continuity on this build. Read it before resuming Phase 3 work in a new session.

**Service architecture reference** (`service/`):
```
app.py              — FastAPI entrypoint; mounts web/ static, registers routes, /health unauthenticated
auth.py             — Cloudflare Access JWT verification (ported from Back Office's pattern)
core_client.py      — QBO + Toggl token vending from PLT Core
db.py               — SQLite schema: settings, sync_log, sync_job, disagreement_snapshot, connection_status_cache
back_office_client.py — mapping fetch (ported from Mappings.gs)
toggl_client.py     — Toggl API v9 + Reports v3 client (ported from Toggl.gs)
qbo_client.py       — qboRequest + createTimeActivity only (ported from QuickBooks.gs — the rest was dead)
sync_engine.py      — sync logic + D1-D4 idempotency guard + D5 async job. R4 simplification: the Apps
                      Script trigger-relaunch pause/resume machinery is replaced by an in-process wait in
                      a background thread (a native process has no execution-time ceiling to work around)
routes.py           — all 11 actions behind a SINGLE /api endpoint (action as GET param / POST body field),
                      mirroring handleApiRequest's dispatch, NOT per-resource REST paths
scheduler.py        — built, deliberately NOT wired into app.py — inert until Phase 3's scheduler is enabled
import_sync_log.py  — one-time Sheet-export → timesync.db import (already run for the initial 3,200 rows)
```
Container: `docker-compose up -d --build` from the repo root. `./data/timesync.db` and `~/secrets/*` are mounted, both gitignored (real business data / credentials, never committed). Live and publicly routable at `timesync.pltheatrical.com` since the 2026-08-13 cutover (port 5175 is the local/tunnel-internal address, not directly exposed).

## SPEC DOC
- Doc ID: `1AKjumu4V-Kqqp3z4CBjyFiKiwm5iFGV_HJVBCxvjEuM` ("Toggl-QuickBooks Sync — Spec & Changelog"). Phase 2 (2026-07-13), D2 cutover + cleanup (2026-08-11), root-cause diagnosis + Phase 3 approval (2026-08-12) all recorded there.

## CONVENTIONS
- Service code lives under `service/`; `web/` is the static UI, served directly by `service/app.py` (no separate frontend deploy pipeline)
- THE MAC MINI IS THE PRIMARY AND ONLY DEVELOPMENT PATH for this repo. MacBook is last resort only (physically-impossible-elsewhere tasks).
- TimeSync is actively used in production (real payroll-adjacent QBO writes) — changes are deliberate and verified before deploy. Verify modules against real live data, do a real browser check before trusting API-level tests alone.

## BILL RATE PUSH TO QBO (fixed 2026-09-28)

`qbo_client.create_time_activity` sent no `HourlyRate`, so QBO fell back to
the service item's `UnitPrice` (0 for most items) -- ~100 Nosferatu 2026
entries synced 2026-09-28 06:15-06:30 UTC landed at $0 though Back Office
held real rates ($20/$22/$20). Scope was new pushes only; entries already
in QBO were not touched (Philip handling those separately).

- `back_office_client.get_bill_rates(toggl_entry_ids)` -- one bulk POST per
  sync run (mirrors `build_mapping_lookups`' shape) to Back Office's new
  `POST /api/timesync/bill-rates`, returning `{str(id): rate or None}`. A
  fetch failure degrades to `{}` (holds this run's billable entries for
  retry) rather than aborting the whole sync, unlike the mappings fetch.
- `sync_engine.sync_single_entry(entry, mappings, bill_rates)` gates only
  billable entries: a resolved rate (0 included) is sent as `HourlyRate`; an
  unresolved one (missing or explicit `None`) returns `{"held": True, ...}`
  instead of calling QBO at all. Non-billable entries are unaffected.
- The main loop logs a held entry to `sync_log` with status `"Held"` (not
  `"Success"`, not tagged `Synced` in Toggl) -- picked up and retried
  automatically on every later run via the existing already-synced filter,
  no special-case retry logic needed. `sync_job.total_held` (additive
  migration) and the web UI (Sync Log filter/badge, completion toast)
  surface it.
- **Cloudflare Access gap found and fixed during deploy verification**: Back
  Office's TimeSync service token is only recognized by a path-scoped Access
  app for `/api/mappings/all` -- there was no equivalent for
  `/api/timesync/*`, so both this new endpoint and the pre-existing (and, it
  turns out, never-actually-reachable) `/api/timesync/preflight` 302'd to a
  Cloudflare login page before ever reaching the app. Fixed by adding a new
  Access app scoped to exactly `/api/timesync/bill-rates` with the same
  non_identity + TimeSync-service-token policy the `/api/mappings/all` app
  already uses. `/api/timesync/preflight` was deliberately left broken --
  its frontend caller (`API.post('preflightCheck')` in `web/js/app.js`)
  also isn't wired to any action in `routes.py`'s dispatch table, a second,
  unrelated dead-code gap, out of scope here. **Both gaps fixed 2026-09-28,
  see PREFLIGHT CHECK WIRED below.**
- Tests: `tests/test_bill_rate_push.py` (the three rate cases at
  `sync_single_entry` + `qbo_client` payload level, plus non-billable
  bypass), `tests/test_back_office_client_bill_rates.py` (fetch-failure
  degradation). First pytest setup in this repo (`requirements-dev.txt`,
  `tests/conftest.py` puts `service/` on `sys.path`).
- Deployed 2026-09-28T07:55:37Z (03:55:37 EDT); DB backed up first
  (`data/timesync.pre-billrate-fix.20260928-075532.db`, 4819/4819 sync_log
  rows, integrity ok); `total_held` column confirmed present post-migration,
  row counts unchanged. Behavioral check: called
  `back_office_client.get_bill_rates` from inside the running container
  against three real Nosferatu 2026 `toggl_entry_id`s pulled from Back
  Office's live DB -- got back the real $22.00 rate for all three, over the
  actual public path (Cloudflare Access + service token), not a mock.

## PREFLIGHT CHECK WIRED (2026-09-28, DEPLOYED)

Closed the two gaps the BILL RATE PUSH section above flagged as out of
scope: `preflightCheck` was called by `web/js/app.js` since 2026-08-29 but
never registered as an action, and Back Office's `/api/timesync/preflight`
had no Cloudflare Access route for TimeSync's service token -- every call
404'd (unregistered action) and, even if it had been registered, would
then have hit a CF Access login redirect. Both fixed together:

- `routes._post_preflight_check` (new, registered in `POST_ONLY_ACTIONS`)
  collects the same approved-not-yet-synced Toggl entry IDs
  `_preview_approved` would push (same date-range/tag/already-synced-map
  walk) and POSTs them to Back Office via `back_office_client.get_preflight`
  (new, mirrors `get_bill_rates`' fail-open shape exactly). Returns
  `{entry_count, total_flagged, by_reason, held_count, corrections_url}`.
  Fails open at every layer -- a Toggl error, missing credentials, or a
  Back Office round-trip failure all return `total_flagged: 0, held_count: 0`
  so `runSync`'s non-blocking preflight proceeds with the sync exactly as
  before this fix existed.
- Back Office (`routers/sync_router.py`): `TIMESYNC_RELEVANT_REASONS` gained
  `unknown_user` alongside `no_task`/`unknown_project`. Response gained
  `held_count` -- billable entries with an unresolved `bill_rate`, mirroring
  `sync_single_entry`'s own hold rule (a non-billable entry's NULL bill_rate
  is normal and never held) so the count can't false-positive on ordinary
  non-billable time.
- `web/js/app.js`'s confirm dialog now fires on `held_count` too (previously
  only `total_flagged`), naming how many approved entries will sync held
  (no bill rate) this run, in addition to the existing corrections warning.
- Cloudflare Access: added `backoffice.pltheatrical.com/api/timesync/preflight`
  as a second (exact-path) destination on the existing
  `backoffice-timesync-bill-rates` Access app, same TimeSync-service-token
  policy `/api/timesync/bill-rates` already uses -- confirmed via a full
  GET-then-PUT-full-body round trip that `session_duration` (730h) and
  `app_launcher_visible` (false) survive; an earlier partial PUT (destinations
  only) silently reset both to API defaults, caught and corrected before
  moving on -- Cloudflare's Access Application PUT is NOT a field-level
  merge for every field, despite behaving that way for some (e.g.
  `oauth_configuration`); send the full object back every time.
- Tests: `tests/test_back_office_client_preflight.py` (5, mirrors the
  bill-rates client tests), `tests/test_preflight_check_action.py` (7,
  covers action registration, approved/already-synced ID collection,
  Toggl-failure fail-open, Back-Office-failure fail-open, GET rejection).
  Back Office: `tests/test_timesync_preflight.py` gained `held_count`
  assertions plus 4 new cases (`unknown_user`, held-only-if-billable, a
  genuine $0 rate not counted as held). Full suites green both sides:
  TimeSync 25/25, Back Office 555/555.
- Deployed 2026-09-28 (both containers rebuilt/restarted, healthy). Verified
  live end-to-end through the real Cloudflare Access path (not a mock):
  `POST https://timesync.pltheatrical.com/api {"action":"preflightCheck"}`
  with the TimeSync service token returned 200 with the full response shape
  (production currently has 0 approved-not-yet-synced entries, so
  `entry_count: 0`). Independently confirmed the two branches this wires up
  against real Back Office data, direct to
  `https://backoffice.pltheatrical.com/api/timesync/preflight`: a real
  billable/NULL-bill_rate pair returned `held_count: 2, total_flagged: 0`
  (dialog now fires); a real `needs_review=0` pair returned all zeros
  (dialog stays silent, sync proceeds). Production currently has zero
  `needs_review=1` rows, so the `no_task`-triggers-the-dialog branch itself
  was verified via the seeded unit tests rather than live data -- the same
  SQL path is now live in production and covered by
  `test_flagged_entries_counted_by_reason`/`test_unknown_user_reason_counted`.

## LIVE BILL RATE RESOLUTION (2026-09-30, DEPLOYED)

Follow-up to BILL RATE PUSH TO QBO above: reading only Back Office's stored
`time_entries.bill_rate` held entries wrongly whenever that column trailed
reality. Real incident (Back Office side, Dracula 389 + Events 408): one
entry's rate was saved in Back Office AFTER the last Toggl sync had already
stamped its row NULL; another was logged after the last sync entirely, so
it had no row at all. Neither is fixable by reading stored state -- Back
Office's `/api/timesync/bill-rates` now resolves the rate LIVE (see that
repo's CLAUDE.md), which requires this side to actually send an identity,
not just a bare id.

- `back_office_client.get_bill_rates(entries)` -- signature changed from
  `(toggl_entry_ids)` to `(entries)`: a list of
  `{toggl_entry_id, toggl_user_id, toggl_project_id, toggl_task_id,
  is_billable}` dicts, built in `sync_approved_entries` from the raw Toggl
  Reports API fields already in hand (`user_id`/`project_id`/`task_id` on
  each `entries_to_sync` row) -- no extra Toggl call needed. POSTs
  `{"entries": [...]}` (was `{"toggl_entry_ids": [...]}`). Returns
  `(bill_rates, hold_reasons)` -- was a bare `bill_rates` dict. A fetch
  failure now degrades to `({}, {})`.
- `sync_engine.sync_single_entry(entry, mappings, bill_rates, hold_reasons=None)`
  gained the fourth param. A held entry's message now names why via
  `TIMESYNC_HOLD_REASON_TEXT` ("Toggl user not mapped in Back Office." /
  "Toggl project not mapped in Back Office." / "Toggl task not mapped in
  Back Office." / "no bill rate set in Back Office for this role on this
  project.") instead of the old generic "not yet resolved in Back Office
  for this entry." -- that generic text is still the fallback when
  `hold_reasons` has no entry for the id (e.g. a total fetch failure) or
  the caller omits the param entirely (backward compatible).
- Tests: `tests/test_back_office_client_bill_rates.py` rewritten for the
  new signature/return shape (9 cases, incl. a wire-format check that the
  POST body is `{"entries": [...]}` with the identity fields intact, not
  the old `{"toggl_entry_ids": [...]}`); `tests/test_bill_rate_push.py`
  gained 6 new hold-message cases (one per reason, the no-reason fallback,
  the hold_reasons-omitted backward-compat case). Full suite 33/33 green.
- Deployed 2026-09-30 (container rebuilt, healthy; confirmed via
  `docker exec timesync grep` that `get_bill_rates`'s new signature and
  `TIMESYNC_HOLD_REASON_TEXT` are present in the running image). Back
  Office side verified live against the real four-entry incident (see that
  repo's CLAUDE.md for the full writeup) -- this side's change is a data-
  shape/message-text change with no independently-observable production
  behavior beyond what Back Office's own verification already covers
  (the next live sync run is what actually exercises this path end to
  end), so verification here is the test suite plus the in-container
  source check above.

## ARCHIVED-PROJECT ENTRIES FAILED TO RESOLVE A QBO CUSTOMER (fixed 2026-10-30)

`toggl_client.fetch_projects(active_only=False)` fetched `?active=false` with
no pagination. The real incident: the workspace has 263 archived projects,
but the endpoint's default page returned only ~151 of them -- any archived
project past that cutoff (confirmed: WDCI2526, PGN, THRT25, THP) was simply
absent from the lookup, even though `build_toggl_lookups()` (the push path)
and `_preview_approved` (the preview path) both already requested the full
(active+archived) set and both treat a missing project the same way as no
project at all: `togglClientId` comes back `""`, so `resolve_sync_mappings`
fails with `"No QBO customer mapping for client: (no client)"` -- Philip's
2026-10-30 06:15 UTC run on 2026-04-27 to 05-03 (QB Bookkeeper finding
F2026-032) pushed 84 entries, 20 of which failed exactly this way, all on
those 4 projects. The preview's `_preview_approved` had a second, narrower
bug on top of the same pagination gap: it called `fetch_projects()` with the
`active_only=True` default, so even a correctly-paginated archived list was
never fetched for the preview's Project column at all (shown as "—").

- `TogglClient.fetch_projects` -- new `_fetch_projects_page` paginates both
  the active and archived calls (`per_page=200`, loop until a page returns
  fewer than that), and `fetch_projects` now always fetches and caches both
  sets together per instance (one fetch per run, matching
  [[anthropic-skills:plt-toggl]]'s per-run caching rule) rather than lazily
  skipping the archived call when `active_only=True` -- the old lazy split
  is also what caused a latent (never actually triggered) cache bug: a
  cached active-only result had no way to later satisfy an `active_only=False`
  call on the same instance. Confirmed live: fetching both pages costs 3
  Toggl calls total (1 active + 2 archived, well inside the 240/hr org
  bucket) and resolves all 4 previously-missing projects.
- `routes._preview_approved` -- calls `fetch_projects(active_only=False)`
  instead of the bare default, so the Project column shows the real name for
  an entry on an archived project instead of "—".
- Tests: `tests/test_toggl_client_projects.py` (pagination spans multiple
  pages, per-instance caching, active_only filtering of the cached set),
  `tests/test_preview_approved_archived_project.py` (preview resolves an
  archived project's real name; active-project case unaffected). Full suite
  38/38 green.
- Deployed 2026-10-30T06:28:33Z (02:28:33 EDT; container rebuilt, healthy).
  Verified live through the real public path (Cloudflare Access + TimeSync's
  service token, not a mock): `previewApproved` for 2026-04-27 to 05-03 now
  returns 0 entries with a blank Project, and all 20 of the originally-failed
  entries resolve to their real project (WDCI2526 x14, PGN x2, THRT25 x1,
  THP x2). Independently confirmed at the `sync_engine.resolve_sync_mappings`
  level (dry run against live Toggl + Back Office data, no QBO write) that
  all 20 resolve to a QBO customer: WDCI2526 -> United Arts of Central
  Florida, PGN -> Orlando Shakes, THRT25 -> Seaworld Orlando, THP -> IceHouse
  Theatre. Nothing was pushed -- Philip re-runs the week himself.

## PREFLIGHT held_count COMPUTED LIVE (2026-10-30, DEPLOYED)

The Sync Approved preflight popup reported a stale held_count. Back Office's
`/api/timesync/preflight` returns a `held_count` derived from stored
`time_entries.bill_rate` + a stored billable flag; the real sync, by
contrast, holds off each entry's LIVE Toggl `billable` flag and a per-run
live `get_bill_rates` resolve. When an entry's billable status or rate in
Toggl differs from Back Office's stored row, the popup and the run
disagreed. Real scenario (2026-10-30): the popup said "13 of 31 held" but
the run held 0, because all 31 had gone non-billable in Toggl while Back
Office still held stored billable/no-rate history. Fixed by making the
preflight compute held_count the exact same way the sync does, off the same
helpers.

- `sync_engine.bill_rate_hold(entry, bill_rates=None, hold_reasons=None)` --
  new module-level helper, now the single source of the hold decision. Takes
  a normalized entry dict (needs only `billable` + `togglEntryId`), returns
  `None` when not held or `{"held": True, "error": ...}` when held. Rule is
  byte-identical to before: only `billable`-truthy entries are gated; an id
  missing from `bill_rates` or whose value is `None` is held; a resolved rate
  of 0 is NOT held; reason text via `TIMESYNC_HOLD_REASON_TEXT` with the same
  "not yet resolved in Back Office for this entry" fallback.
  `sync_single_entry` now calls it (no signature/behavior change).
- `sync_engine.build_bill_rate_payload(entries)` -- new module-level helper,
  the single source of the `get_bill_rates` payload shape (one identity dict
  per billable raw-Toggl entry). `sync_approved_entries` uses it instead of
  the inline comprehension.
- `routes._post_preflight_check` -- now keeps the full approved-not-yet-synced
  entry objects (not just ids), calls `build_bill_rate_payload` +
  ONE `back_office_client.get_bill_rates` (no per-entry Toggl calls), and
  counts held via `bill_rate_hold` over the billable entries. Back Office's
  `get_preflight` is still called but used ONLY for
  `total_flagged`/`by_reason`/`corrections_url`; its `held_count` is ignored.
  Fail-open unchanged: any exception in the Toggl/get_bill_rates block returns
  all-zeros; a `get_preflight` failure degrades to zeros for total_flagged
  while the live held_count still stands.
- Held-entry project naming in the confirm dialog (optional, reviewer-gated):
  SKIPPED, no code change. The preflight path fetches only tags + all_entries;
  raw entries carry only `project_id` and no project-name source is pulled
  there, so naming held projects would require a new Toggl `fetch_projects`
  call, which the reviewer constraint forbids on this path. `web/js/app.js`'s
  confirm dialog is unchanged.
- Tests: `tests/test_preflight_check_action.py` gained 5 cases (live held_count
  ignores Back Office's; non-billable-live not held; billable resolved not
  held; billable unresolved held; get_bill_rates failure fails open) and the
  existing pass-through case updated (held_count now live-computed, Back
  Office's 2 ignored -> 0). `tests/test_bill_rate_push.py` gained a parity
  case asserting the set of entries `bill_rate_hold` marks held equals the set
  `sync_single_entry` would hold for a fixed input. Full suite 44/44 green.
- Deployed 2026-10-30T12:15Z (08:15 EDT; DB backed up first to
  `data/timesync.pre-preflight-livehold.20261030-121520.db`, integrity ok,
  5253 sync_log rows; container rebuilt, healthy; `bill_rate_hold` +
  `build_bill_rate_payload` confirmed in the running image). Behavioral check
  (no sync) through the real Cloudflare Access + TimeSync service-token path:
  `POST https://timesync.pltheatrical.com/api {"action":"preflightCheck"}`
  returned 200 with `entry_count: 0, held_count: 0` (production currently has
  0 approved-not-yet-synced entries). Before/after for the 10/30 scenario: the
  popup previously read "13 of 31 held" while the run held 0 (all 31 went
  non-billable in Toggl); after this fix the preflight reads the live billable
  flag and would report 0 held, matching the run.

## PREFLIGHT held_count MAPPING-AWARE (2026-10-30, DEPLOYED)

Follow-up to PREFLIGHT held_count COMPUTED LIVE above: the popup still
counted a billable+unresolved-rate entry as held even when its mappings
fail, but the real run marks such an entry Failed (via
`resolve_sync_mappings`), never Held -- so the popup over-reported held for
any approved entry whose user/client/project/task isn't mapped in Back
Office. Fixed by making the preflight predict held through the exact same
two-step decision the run uses.

- `sync_engine.prepare_approved_entries(entries_to_sync, toggl)` -- new,
  extracts the run's per-entry bulk prep (Toggl `build_toggl_lookups` + Back
  Office `build_mapping_lookups`, still raises/aborts on failure; the
  task-name display merge; ONE `get_bill_rates`) into one shared function.
  Returns `(processed_entries, mappings, bill_rates, hold_reasons)`. NO
  per-entry Toggl calls. `sync_approved_entries` now uses it (zips raw +
  processed through the loop) -- behavior unchanged.
- `sync_engine.would_hold(entry, mappings, bill_rates, hold_reasons=None)` --
  new single held-prediction path. True ONLY when `resolve_sync_mappings`
  succeeds AND `bill_rate_hold` holds, in that order (matching
  `sync_single_entry`). A billable entry whose mappings fail is NOT held.
- `routes._post_preflight_check` -- computes held CANDIDATES cheaply first
  (billable + unresolved rate per `bill_rate_hold`, off the one
  `get_bill_rates` call -- Back Office, not Toggl). ZERO candidates =>
  `held_count` 0 with NO `build_toggl_lookups`/`build_mapping_lookups` call
  (no Toggl workspace-bucket spend). Candidates present => run
  `prepare_approved_entries` ONCE and count only those passing `would_hold`,
  dropping any whose mappings fail. Fail-open unchanged (a mapping-fetch
  failure raises and is caught -> all-zeros); `get_preflight`'s `held_count`
  still ignored.
- Toggl quota: `build_toggl_lookups`' fetches share the workspace hourly
  bucket (per [[anthropic-skills:plt-toggl]]), hit once per preflight only
  when a held candidate exists; the `get_bill_rates` call hits Back Office,
  not Toggl. Before/after per preflight: zero-candidate path spends the same
  one Back Office `get_bill_rates` and nothing on Toggl's bucket (unchanged);
  candidate path now additionally spends one `build_toggl_lookups` on the
  Toggl workspace bucket + one Back Office `build_mapping_lookups`.
- Tests: `tests/test_sync_engine_would_hold.py` (4), `tests/test_preflight_mapping_hold.py`
  (7, incl. prediction==run parity and the zero-candidate no-call proof);
  `tests/test_preflight_check_action.py`'s `_patch_common` gained prep mocks.
  Full suite 55/55 green.
- Deployed 2026-10-30T18:22Z (14:22 EDT; DB backed up first to
  `data/timesync.pre-mapping-hold.20261030-182248.db`, integrity ok, 5253
  sync_log rows; container rebuilt, healthy; `prepare_approved_entries` +
  `would_hold` confirmed in the running image). Behavioral check (no sync)
  through the real Cloudflare Access + TimeSync service-token path:
  `POST https://timesync.pltheatrical.com/api {"action":"preflightCheck"}`
  returned 200 with `entry_count: 0, held_count: 0` (production currently has
  0 approved-not-yet-synced entries, exercising the zero-candidate
  short-circuit live). The mapped/unmapped-candidate branches are covered by
  the seeded unit/parity tests -- the same paths are now live in production.

## SYNC CONFIRM MODAL + DISCORD ALERT 403 (fixed 2026-11-18, DEPLOYED)

Two bugs found by Philip 2026-11-18.

- **Sync button silently cancelled.** `runSync`'s preflight dialog used
  native `confirm()`. A browser auto-dismisses `confirm()` (returns `false`)
  if the tab is backgrounded while it's open -- real incident: Philip
  clicked Sync, switched tabs, and every one of 6+ attempts silently took
  the Cancel path (popup-blocked `window.open` + a 4s toast); `syncApproved`
  was sent exactly once that day. Fixed with a new `Modal.confirm` component
  (`web/js/app.js`, new `.modal-overlay`/`.modal-box`/`.modal-actions` CSS in
  `web/css/styles.css`) that only resolves on an explicit button click --
  no backdrop click, no Escape, no auto-dismiss. `runSync` now awaits it
  with "Sync anyway" / "Review corrections" buttons; the cancel toast
  passes `{ persist: true }` so it no longer auto-dismisses after 4s either.
  Preflight itself is still fail-open (unchanged).
- **Discord failure alerts 403'd.** `service/alerts.py`'s `discord_alert`
  sent no `User-Agent`; Discord's Cloudflare blocks urllib's default UA
  (403/1010) -- verified in the container: webhook GET with the default UA
  = 403/1010, with `"DiscordBot (https://pltheatrical.com, 1.0)"` = 200.
  Fixed by sending that UA on every alert request. Best-effort error
  swallowing unchanged.
- No app.js cache-buster exists to bump -- unnecessary anyway, since
  `service/app.py` already sends `Cache-Control: no-cache` on every
  static/index response (the 2026-08-13 post-cutover fix), so no deploy
  can serve a stale `app.js`.
- Tests: `tests/test_alerts.py` (3 -- UA header asserted via mocked
  `urlopen`, missing-webhook short-circuit, urlopen-failure swallowed).
  No JS test harness exists in this repo, so the modal was verified
  manually (see below) rather than with a JS unit test. Full suite 58/58
  green.
- Scope held exactly to the two bugs: no sync run, no QBO write, no Toggl
  call (Toggl quota had hit 402 on 2026-11-18).
- Deployed 2026-11-18T20:57 EST (no DB migration -- UI/alerting only;
  container rebuilt via `docker-compose up -d --build`, healthy;
  `DiscordBot` UA string and `modal-overlay`/`Modal.confirm` confirmed
  present in the running image's `alerts.py`/`app.js`). Verified live
  without triggering a sync: fetched `app.js` from the running container's
  own origin (`http://localhost:5175/js/app.js` on the Mac Mini, bypassing
  Cloudflare Access) and confirmed it is byte-identical to the pushed repo
  file, contains `Modal.confirm`/`modal-overlay`/"Sync anyway"/"Review
  corrections", and has no bare `confirm(` call left in the sync flow.

## NEEDS-ATTENTION FIX GUIDANCE (2026-11-19, DEPLOYED)

Every surface that tells Philip an entry didn't sync now shows the SAME
plain-English fix + a deep link, instead of a raw error string or reason code.

- `service/remedy.py` (new) -- single source of fix guidance. Pure, no network:
  `remedy_for(status, error, row, mappings=None, workspace_id="")` classifies a
  reason code from the exact strings `sync_engine` emits (reusing
  `TIMESYNC_HOLD_REASON_TEXT`) and returns `{reason, instruction, link,
  link_label}`. Links: registry `#/registry` (NOT `#/clients`); Toggl deep link
  `track.toggl.com/<ws>/projects/<pid>`; both fall back safely
  (registry / Toggl projects list) when an id is missing. The Back Office
  project mapping has no internal project-id field (only qbo*), so `no_rate`
  falls back to the registry -- documented, not a bug.
- `service/db.py` + `sync_engine.log_sync_result` -- sync_log gained
  `toggl_project_id` / `toggl_task_id` / `toggl_user_id` (TEXT, additive ALTER,
  idempotent); new rows persist them. `service/backfill_toggl_ids.py` (new,
  re-runnable, NULL-only, no Toggl calls) fills them on latest Failed/Held rows
  by name from one Back Office mapping fetch. DB backed up first per the
  new-column rule (`data/timesync.pre-attention-ids.20261119-162247.db`,
  integrity ok, 6234 rows); backfill run in-container filled 2 task ids
  (user/project names don't match the mapping's QBO names -> left NULL -> safe
  registry/list fallback).
- `service/routes.py` -- new `getNeedsAttention` (READ action): one object per
  latest-Failed/Held `toggl_entry_id` with remedy fields + hours; drops off once
  a later Success row exists (purely sync_log-derived, no Toggl call).
  `getSyncLog` Failed/Held rows now carry `remedy` + `resolved_later`.
  `getDashboard` returns `needs_attention_count`. `preflightCheck` now computes
  `total_flagged` / `by_reason` (unknown_user/unknown_project/no_task) LIVE off
  the raw Toggl ids + ONE mapping fetch -- Back Office's `get_preflight` is no
  longer called (its stored counts can trail reality); the zero-candidate Toggl
  short-circuit and fail-open-to-zeros are intact.
- `web/js/app.js` + `web/css/styles.css` -- Sync Entries shows a grouped
  "Needs attention" card above the preview (hidden when zero); the pre-sync
  `Modal.confirm` and post-sync toast point to it with a count (no reason
  codes); Sync Log Failed/Held rows show the inline instruction + link and a
  "resolved later" tag once re-synced; the dashboard Sync Status card shows a
  "Needs Attention" tile linking to Sync Entries. New `esc()` helper escapes
  user-derived text. No cache-buster needed (app.py sends `Cache-Control:
  no-cache`).
- Tests: `tests/test_remedy.py` (14), `tests/test_backfill_toggl_ids.py` (7),
  `tests/test_needs_attention.py` (13); `tests/test_preflight_check_action.py`
  + `tests/test_preflight_mapping_hold.py` updated for the live correction
  counts. Full suite 88/88 green.
- Deployed 2026-11-19 ~16:22 UTC (container rebuilt, healthy; the three columns
  + `getNeedsAttention` + `remedy.py` confirmed in the running image; row count
  unchanged 6234). Verified live through the real Cloudflare Access + TimeSync
  service-token path, NO sync run:
  `POST .../api {"action":"preflightCheck"}` -> 200
  `{entry_count:16, total_flagged:3, by_reason:{no_task:3}, held_count:6}`;
  `GET .../api?action=getNeedsAttention` -> 200, count 26, first entry a real
  remedy ("HTS: no bill rate for Electrics. Set the rate in Back Office.").
  Back Office code untouched.

## NEEDS-ATTENTION DISMISSAL (2026-12-24, DEPLOYED)

Reversible per-entry/per-group dismiss for the Needs Attention card, so a
known-unfixable or low-priority entry stops cluttering the list and
retrying every sync without anyone having to leave it unresolved forever
or purge it from history.

- `service/db.py` -- new table `needs_attention_dismissal` (toggl_entry_id
  PRIMARY KEY, reason, dismissed_by, dismissed_at). A parallel registry, not
  a sync_log edit -- `CREATE TABLE IF NOT EXISTS`, no ALTER/migration needed.
  DB backed up first per the schema-change rule
  (`data/timesync.pre-dismissal-feature.20261224-160434.db`, integrity ok,
  6863 sync_log rows, row count unchanged post-deploy).
- `sync_engine.get_dismissed_entry_ids` / `dismiss_entries` / `undismiss_entries`
  / `list_dismissed_entries` -- the single source of the dismissal registry.
  `dismiss_entries` upserts (re-dismissing just refreshes who/when);
  `undismiss_entries` deletes the row -- reversible, never touches sync_log,
  Toggl, or QBO.
- `sync_engine.sync_approved_entries` -- a dismissed entry is excluded from
  the walk entirely (as if not approved): never attempted, never re-logged,
  until undismissed. `force_entry_ids` (D4, explicit per-entry override)
  still reaches a dismissed entry, the same way it already overrides the
  already-synced guard.
- `routes._post_preflight_check` / `_preview_approved` -- both also exclude
  dismissed entries from their counts/rows, so the preflight warning and the
  Sync Entries preview match what the real run will actually do (an
  undismissed-but-dismissed-looking entry showing as "will sync" would
  reproduce the exact preview/run mismatch bug class this file has fixed
  before -- see PREFLIGHT held_count COMPUTED LIVE above).
- `_LATEST_NEEDS_ATTENTION_SQL` (shared by `_get_needs_attention`'s row list
  and `_get_dashboard`'s count) gained
  `AND s.toggl_entry_id NOT IN (SELECT toggl_entry_id FROM needs_attention_dismissal)`
  -- one shared exclusion, not two call sites to keep in sync.
  `getSyncLog`'s historical rows are untouched by dismissal -- it's a raw log.
- New actions: `dismissNeedsAttention` / `undismissNeedsAttention`
  (POST, take `entryIds`: a single id for a per-entry dismiss, every row's id
  in a group for a per-group dismiss) and `getDismissedEntries` (READ, lists
  everything currently dismissed with its remedy reason + who/when, for the
  undismiss UI). `dismissNeedsAttention` records the caller's Cloudflare
  Access email via `auth.require_access` (now called a second time per
  dismiss call, off the `_request` object threaded into `params` by
  `api_get`/`api_post` -- the app-level `Depends(require_access)` gate
  already verified the same JWT once; this is a second, cheap verification
  only on the two actions that need the identity, not a new auth path) and
  the entry's reason classified server-side from its own latest row
  (`remedy.classify_reason`), never trusted from the client.
- `web/js/app.js` + `web/css/styles.css` -- each Needs Attention row gets a
  "Dismiss" button, each group header gets a "Dismiss all (N)" button. A new
  collapsed-by-default `<details>` panel ("N dismissed entries") sits below
  the card, hidden entirely when nothing is dismissed, with a "Restore"
  button per row -- a dismissal is never permanent-looking.
- Tests: `tests/test_needs_attention_dismissal.py` (18 -- dismiss/undismiss/
  list actions, who+when recorded, group dismiss, sync_log never touched,
  the real sync walk skipping a dismissed entry, the D4 force override still
  reaching one, undismiss re-enabling sync). Three existing test files
  (`test_preflight_check_action.py`, `test_preflight_mapping_hold.py`,
  `test_preview_approved_archived_project.py`) had their Toggl/Back-Office
  mock helpers extended to also stub `get_dismissed_entry_ids` -- without it
  they were silently hitting the real (nonexistent in a test env) `/data`
  path; `_post_preflight_check`'s own fail-open swallowed the resulting
  `OperationalError` into a same-shape zeros response, which is why most of
  those tests kept passing anyway and only the ones asserting a non-zero
  count caught it. Full suite 107/107 green.
- Deployed 2026-12-24 (DB backed up first, see above; container rebuilt,
  healthy; `needs_attention_dismissal` table confirmed present via
  `sqlite3 data/timesync.db`, row count unchanged; the new dismiss/undismiss/
  classify functions confirmed in the running image's source). Verified live
  through the real Cloudflare Access + TimeSync service-token path, NO
  dismissal performed against real data (held back deliberately -- see the
  Needs Attention audit entry in the spec doc changelog for the
  pre-2026-06-01 list awaiting Philip's go-ahead): `getNeedsAttention` (25),
  `getDismissedEntries` (0), `getDashboard.needs_attention_count` (25) all
  consistent; `dismissNeedsAttention` with no `entryIds` returned the
  expected `{"error":"Missing entryIds"}`; `undismissNeedsAttention` against
  a nonexistent id executed the real DELETE through the live write path
  (`undismissed: 1`) and left `needs_attention_dismissal` at 0 rows,
  confirming the action is wired without touching any real entry. A GET to
  `dismissNeedsAttention` correctly 405'd. `web/js/app.js`/`styles.css`
  fetched from the running container's own origin
  (`http://localhost:5175`, bypassing Cloudflare Access) are byte-identical
  to the pushed repo files and contain `dismissEntry`/`dismissGroup`/
  `undismissEntry`/`_renderDismissedEntries`.

## MODEL ROUTING
- L1 for config changes, CSS tweaks
- L2 for mapping logic, sync workflow, API client changes
- L3 for auth flow changes or web UI architecture changes
- Opus for changes touching both the sync engine and web UI simultaneously, or infrastructure/cutover-scale changes
