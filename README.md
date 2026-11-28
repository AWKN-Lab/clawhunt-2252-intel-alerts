# clawhunt-2252-intel-alerts

ClawHunt #2252 (S5-INTEL-030) sample repository: high-relevance policy
alerts for the responsible member manager, merged into one daily summary.

All data in this repo is fictional test data. No real personal information,
enterprise information or customer names appear anywhere.

## What it does

When a policy match is approved, for score >= 85 (`high_relevance`) and
status `suggested` or `confirmed`, one `intel_alerts` record is generated
per responsible manager (`manager_id`):

- one manager's alerts for one day merge into a single summary alert
  (item titles, related enterprises, deadlines, source links);
- a deadline within 3 days is marked urgent;
- the same item is alerted to the same manager only once;
- approvals after 18:00 are sent at 09:00 the next day;
- alerts go through the platform station-notification interface (stub
  here, see "Integration points") to employee accounts only, never to
  member accounts; the account type comes from the IAM lookup
  (`src/iam.py`, test stub for S2-IAM), never from caller input;
- a new item merged into an already-sent but still unread summary
  re-sends the updated summary under the same notification id
  (the summary's `alert_id`): the notification stub overwrites the
  record in place instead of posting a second reminder. "One summary
  a day" (AC1) means exactly one summary per manager-day (M16): a
  read summary is re-opened by a later item and re-sent under the
  same notification id, never replaced by a second summary;
- if that update re-send fails, the summary stays unread and is
  flagged pending update, so the due scan retries it later instead
  of silently losing the new item; a pending summary cannot be
  marked read until the retry succeeds (M17);
- every actual send re-verifies the recipient through IAM
  immediately before sending (M18, single gate in `_send_summary`):
  an append re-send is checked exactly like a due send, and the
  send is refused if IAM now reports a non-employee account;
- an evening approval never merges into the daytime summary: it goes
  into the next-day 09:00 summary, sent by `deliver_due(now)` /
  `run_due_deliveries(now)` when its send time arrives;
- dedup keys have two states: registered when an item enters a
  summary, delivered only after a successful send, so a failed send
  can be retried instead of silently losing the notification;
- after a manager views an alert in the workbench its status becomes
  `read`;
- `GET /api/intel/alerts?status=` lists only the viewer's own records;
  the viewer identity comes from the authenticated session
  (`src/auth.py:AuthContext`), never from a caller-supplied id.

## Run

```bash
bash setup.sh   # pytest + mutation check + recipient check + MANIFEST check
```

Expected output, last line:

```
SELFTEST: PASS
```

Individual steps:

```bash
python3 -m pytest -q tests/            # 47 passed
python3 scripts/mutation_check.py      # MUTATION CHECK: PASS (16/16 caught)
python3 scripts/check_recipients.py    # RECIPIENT CHECK: PASS (28 functions)
```

Python 3.11+ is required. If no interpreter with pytest is found,
`setup.sh` creates `.venv` and installs `requirements.txt` (pytest only).
The venv lives inside the repo (home directory), never under /tmp.

## Layout

- `src/models.py` — `Match`, `IntelAlert`, `AlertItem`, `Account`.
- `src/alerts.py` — generation, daily merge, dedup, 18:00/09:00
  scheduling, `mark_read`, `deliver_due` / `run_due_deliveries`.
- `src/auth.py` — authenticated viewer identity (`AuthContext`,
  `require_authenticated_manager`): query and read take the viewer
  from the platform session, never from a caller-supplied id.
- `src/iam.py` — trusted identity lookup boundary (test stub for
  S2-IAM); `resolve_employee_account` is the only place recipients
  are built, and its account type comes from the IAM result.
- `src/notifications.py` — station-notification stub; refuses any
  non-employee recipient; re-sends update the record under the
  summary's notification id in place.
- `src/query.py` — `list_alerts`: only the viewer's own records, with
  an optional `status` filter; viewer identity from `AuthContext`.
- `src/store.py` — in-memory store (production swaps in SQLAlchemy);
  two-state dedup keys (registered / delivered), `due_summaries`
  (due scheduled summaries plus unread summaries with a failed
  update pending retry).
- `tests/test_intel_alerts.py` — 47 tests, including the 4 acceptance
  criteria (AC1 daily merge, AC2 no duplicate, AC3 18:00/09:00 with
  injected times, AC4 employee-only recipients) and the rework cases
  M1 (sent-then-append, read-then-append), M2 (mixed time bands),
  M3 (forged identity, IAM member refusal), M4 (failed send retry),
  M10 (due delivery, repeat scheduling), M12 (same notification id,
  update overwrites in place), M13 (failed update flagged and
  retried), M14 (IAM re-verified before due send, identity from
  authenticated session), M16 (strict AC1: read re-opens the same
  summary), M17 (pending update cannot be closed), M18 (every send
  re-verifies IAM, including append re-sends).
- `scripts/mutation_check.py` — 16 mutations, each must be caught.
- `scripts/check_recipients.py` — guard: employee-only send path, no
  member-send function, recipients built as employee accounts.
- `evidence/` — original run logs.

## Integration points

- `src/alerts.py:process_approval` — call from the approval flow when a
  match is approved; pass the approval time (injected, so tests can
  simulate 18:00/09:00 without a wall clock).
- `src/alerts.py:next_send_time` — 18:00 cutoff / next-day 09:00 rule.
  Production must confirm the platform timezone for the cutoff.
- `src/alerts.py:deliver_due` / `run_due_deliveries` — due-delivery
  scheduler: scan scheduled summaries whose send time has arrived and
  send them, plus unread summaries flagged pending update after a
  failed update re-send. Before each send the recipient is
  re-verified through IAM (`resolve_employee_account`); a manager
  IAM now reports as non-employee is skipped, not sent. Production
  wires this to the real scheduler (cron or delayed queue); the
  sample only proves the function itself, it is not a production
  schedule.
- `src/auth.py:AuthContext` — the viewer identity for query and read
  comes from the authenticated platform session; production builds
  it in the FastAPI handler from the session token (verified through
  S2-IAM), never from a request body or query parameter.
- `src/iam.py:IamLookupStub` — replace with a real S2-IAM client; the
  stub reports every fixture manager as employee and must never be
  used as proof of a real account. Caller-supplied account types are
  never accepted anywhere in this sample.
- `src/notifications.py:StaffNotificationStub.send` — replace with a
  client for the real station-notification endpoint; keep the
  `send(alert, recipients)` shape and the employee-only refusal. The
  real endpoint must support update-by-notification-id: a re-send
  of an updated summary overwrites the earlier reminder under the
  same notification id instead of posting a second one.
- `src/query.py:list_alerts` — backing for
  `GET /api/intel/alerts?status=`; the FastAPI handler must pass the
  authenticated session's `AuthContext`, not a raw manager id.
- `src/store.py:AlertStore` — replace with SQLAlchemy 2 / PostgreSQL 16
  persistence (`intel_alerts` table, common fields `id`, `org_id`,
  `site_id`, `created_at`, `created_by`, `updated_at`, `deleted_at`).
  Keep the `(manager_id, item_id)` delivered set: it is the dedup key.
- Configuration and secrets are read only from environment variables;
  no third-party SDK that sends data overseas is used.

## Known limits

- The store is in-memory and the notification sender is a stub; neither
  is production wiring (see "Integration points").
- The 18:00/09:00 rule uses the injected approval time; the platform
  timezone is a question for the core team (see the proposal).
- Summary update rule (M1/M12/M16): an item merged into a sent-but-unread
  summary re-sends the updated summary under the same notification
  id; an item arriving after the summary was read re-opens the same
  summary and re-sends under the same notification id. AC1 "one
  summary a day" means exactly one summary per manager-day.
- Update-failure retry (M13/M17): a failed update re-send leaves the
  summary unread and flagged pending update; the due scan retries it.
  A pending summary cannot be marked read until the retry succeeds.
- Identity re-check (M14/M18): every actual send re-verifies IAM in
  `_send_summary`, the single send gate; query and read accept only
  an authenticated session context.
- The due-delivery function is proven inside the sample only;
  production still needs the scheduler wired to a real cron or
  delayed queue (see "Integration points").
