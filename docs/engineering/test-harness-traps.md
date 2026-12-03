# Test-harness traps

Every instance behind CLAUDE.md rule 17b, one paragraph each, in the order
they were found. They are kept because the rule is short and the rule alone
has never been enough: each of these was written by somebody who had read the
previous ones.

**The shared mechanism.** A check reported green because it had not run, or
had run against something kinder than production. There are four ways in:

1. **a double stood in for its own subject** — the thing named in the test
   was the thing replaced;
2. **the assertion was satisfied by the absence of the thing under test** —
   a negative assertion, a source-text match, a spy on a path nothing takes;
3. **the component picked its own configuration** — it opened its own
   connection, session or resolver, so the harness could not configure it,
   and silently selected the arrangement in which it does nothing;
4. **the result was compared across environments** — a skip read as a pass,
   or a count from one machine read against a count from another;
5. **the verdict was thrown away after the fact** — the check ran, failed,
   and said so, and the plumbing between it and the build discarded the
   answer. Instance 19. This one is the worst of the five to find, because
   every earlier entry can be caught by reading the test, and this one
   cannot: the test was correct and the failure was real.

---

## 1. §202 — jsdom resolved the CJS build and synthesised a default export

FreeFrame, 2026-09-21. The password-strength meter imports
`@zxcvbn-ts/language-common`. Under vitest with jsdom, the module resolver
picked the package's **CommonJS** build and synthesised
`default = module.exports`, so `common.default.dictionary` was an object and
every test passed. In the browser the ESM entry is used, that package has no
default export, and the expression threw `TypeError`. The test and the
browser were loading two different files.

**What it should have done:** import the package's ESM entry, or the built
chunk, in at least one test.

## 2. §203 — a source-text assertion for a branch that rendered the wrong thing

FreeFrame, 2026-09-21. `assert 'purpose == "two_factor"' in src` proved that
a branch existed in the source. It existed, and it rendered the wrong
template for months. A test that reads source text can only ever report that
somebody wrote something.

**What it should have done:** assert on the rendered output.

## 3. §204 — in-memory doubles with their own counters

FreeFrame, 2026-09-21. "The two code pools do not share an attempts bucket"
was tested with in-memory stand-ins for Redis, each with its own counter
dictionary. The property under test was *which key prefixes the real code
uses*, and the key names never came into play at all.

**What it should have done:** run against a fake that keys on the real key
names, or against Redis.

## 4. P0b-0 — the rate limiter failed open where Redis was unreachable

FilmBill. The suite was green because it ran on a machine where Redis did not
answer, and both limiters fail open by design. Run where Redis answered, 30
of 327 tests returned 429 instead of what they asserted —
`test_setup_superadmin.py` alone fires 7 POSTs at a cap of 3 per 600 s, so
four of them had been testing the limiter rather than the endpoint, and
saying so in a way nobody saw.

**The fix:** `tests/conftest.py` clears the real counters around every test
rather than disabling the limiter, so the limiter that runs is the real one
and a 429 from now on is a real one.

## 5. P0b-1 — six tests patched an alias of a policy that had moved

FilmBill. Six tests patched `routers.auth.require_2fa_enabled`. P0b-1 moved
the 2FA policy call, and all six failed **loudly** — which is the good
outcome, and the reason it is in this list: had they patched a stand-in
further out, they would have kept passing while testing nothing.

**The rule it illustrates:** patch the thing, not a name that aliases it.

## 6. P0b-2 — `SetupGuardMiddleware` and the ambient `DATABASE_URL`

FilmBill, 2026-10-01. The middleware runs before any route, so it has no
dependency to take and opens its own session through
`apps.api.database.SessionLocal` — the **ambient** database named by
`DATABASE_URL`. Three different outcomes came from one commit inside an hour:
no tables at all (CI, any machine with no dev stack) → the guard's query
raises, it fails open, everything passes; a dev database with tables and no
superadmin → 503 to every request, 258 failures; the same database with one
superadmin → everything passes again. **The all-green configuration was the
one in which the middleware never ran**, and that is where P0b-1's reported
615 came from.

**The fix:** the `client` fixture sets the guard's flag explicitly and says
so, and `test_setup_guard.py` drives the real middleware against a database
that says "no superadmin" — the state the fixture stands in for.

## 7. P0b-2 — SQLite cannot fail a scoping test

FilmBill. SQLite returns what it was told for every filter and for none, and
so does a `MagicMock` session. A cross-company isolation test written against
either passes against a router with the scoping deleted. Scoping tests run
against real Postgres or they are decoration.

**The fix:** the `pg_engine` / `pg_db` / `pg_client` fixtures, and from P0b-3
a guard that **fails rather than skips** when `CI` is set
(`tests/conftest._no_postgres`), plus a CI step asserting the real-database
count is a pass count and not a skip count.

## 8. dev-mail — the effective configuration was asserted nowhere

FilmBill, three phases. `smtp_security_from` maps a false `SMTP_USE_TLS` to
**implicit_tls**, deliberately. The dev stack therefore opened an SMTP_SSL
socket to Mailpit's plaintext port 1025 and every send died with
`[SSL: WRONG_VERSION_NUMBER]`. P0b-0 fixed the mechanism and tested the
mechanism; nothing asserted what the dev compose file actually resolved to.
The invite links, 2FA codes and backup-address codes that three acceptance
walkthroughs depended on were never delivered.

**The fix:** `test_dev_mail_config.py` reads the compose file and pushes its
values through the real config path.

## 9. The vacuous `Storage.prototype` spy

FilmBill. An assertion satisfied by the **absence** of the thing under test:
the spy was installed on a prototype method the code path never reached, so
"it was not called" was true for the wrong reason and would have stayed true
after the feature was deleted.

**The rule it illustrates:** assert a positive marker. "The secret is not in
this row" passes for a row that is empty for any reason at all; "the row
contains `[redacted]`" is evidence the redaction ran.

## 10. The dead MinIO images and a warm Docker cache

FilmBill, `docs/prompts/18-minio-fork-and-image-guard.md`. MinIO withdrew
`minio/minio` and `minio/mc` from Docker Hub. Both were **pinned to exact
tags** in two compose files, which is normally the careful thing to do, and
it made no difference: the references stopped resolving and nothing failed,
because every machine that ran the stack already had the layers cached. A
green smoke test on a warm cache says nothing about a fresh host.

**The fix:** `.github/workflows/image-references.yml` asks the registry with
`docker manifest inspect` rather than the local daemon.

## 11. `test_smtp_security_modes` asserted a value nothing set

FilmBill. The test asserted the effective SMTP mode was one of two values,
and passed only because no environment it ran in set `SMTP_SECURITY` at all.
An assertion whose subject is unset is an assertion about the default, under
the name of the thing it was supposed to be about.

## 12. CI was intermittently red for weeks over a readiness gate

FilmBill, `docs/prompts/14-ci-web-flake.md`. `logo-never-clears.test.tsx`
waited for an `<h2>` that paints on first render, then reached synchronously
for a button that only exists once `/site-settings` has resolved. A race the
fast machine always wins, so it appeared only in CI, as an error naming the
element and not the cause. CI was red from run #13 to #21; a commit titled
"and fix CI" appeared to fix it, because growing the suite (338 → 361 → 391)
only moved the odds.

**The fix, and the method:** gate on the fetched value, and include a clause
that holds even when the fixture's data equals the pre-fetch default —
otherwise every `queryBy…().toBeNull()` after it passes vacuously against a
page that never loaded. Reproduce before fixing by giving the fetch mock a
20 ms delay, then confirm green at 20/50/120 ms. That turned intermittent
into certain and found a second racy test in the same file CI had never
shown. Never a sleep, a longer timeout or `retry:` in the vitest config —
those hide the whole class. A `getBy*` on genuinely unconditional UI is
correct and catches real regressions, so do not convert a suite to `findBy*`
wholesale.

## 13. A dump that exists is not a proven backup

FilmBill, the server drill of 2026-10-20
(`docs/prompts/19-filmbill-P0b-3.md`, part 6). The backup script ran, the
file appeared, the restore command worked. The first two dumps held an
**empty** `company_bank_accounts`: a restore that "worked" and recovered
nothing anybody would miss. A backup is proven only by restoring data you can
recognise — add a recognisable row, find it in the dump, change it, restore,
see it come back.

**The fix:** `docs/deploy/server-test.md` Step 9 is that drill, and the
backup script prints the same in two lines.

## 14. A race test that passed with the constraint deleted

FilmBill, P0b-3 part 2. Two threads were released on a barrier and both
posted the same IBAN, to prove that `UNIQUE (company_id, iban)` decides the
loser. It passed with the unique constraint removed from the model: the first
request simply committed before the second one read, so the router's own
check answered and the database was never asked. The test was measuring the
application layer while claiming to measure the database one — case 4 of the
mechanism above, by accident of scheduling.

**The fix:** the barrier sits *inside* the duplicate read, so both requests
are past it before either inserts, and only the constraint can decide. The
mutation that removes the constraint is what proves it.

## 15. A readiness gate that matched a filter's own `<option>`

FilmBill, P0b-3 part 5. The audit-log screen builds its Action and User
filters from the same response it renders rows from, so
`findByText('company.updated')` matched two elements and threw. Nine tests
failed at once and **every one of them reported the gate rather than its
subject** — the same shape as instance 12, wearing a different hat: a gate
that can fail for a reason unrelated to the test makes the whole file report
the gate.

**The fix:** gate on a value that appears only in a fetched row — here the
event's IP, which no filter contains.

## 16. A `sudo` that existed in the text and nowhere in the command

FilmBill, 2026-10-20, the day after instance 13. The backup script was fixed
to write its dump `0600` inside a `0700` root-owned directory, and to print a
restore command with `sudo` on every compose call. The test asserted that the
printed text contained `sudo`. It did, and the restore was broken anyway: the
stage *before* the compose call is `gunzip -c <file>`, which reads the file,
and that one had no `sudo`. On the server, `gunzip -c <file> | head -3` as the
normal user answered `Permission denied`.

Two things make it worth its own entry. The first is case 2 of the mechanism
in its purest form — the assertion was about the presence of a word, so it
could only ever prove that somebody had typed the word, and the fix that
created the bug (tightening the mode) is exactly the kind of change a text
assertion cannot see. The second is that the failure is **silent**: a
pipeline's exit status is its last command's, so a refused `gunzip` and a
successful `psql` is a restore that prints nothing, exits 0, and loads an
empty stream. Instance 13 said a dump that exists is not a proven backup;
this says a restore that exits 0 is not a restore.

The same shell-expansion trap sits in the documentation beside it: a
`sudo chmod 600 …/backups/*.sql.gz` fails with *"no matches found"* and
changes nothing, because the invoking shell expands the glob before `sudo`
runs and cannot read a 700 directory. Root has to do the reading, the listing
and the globbing, not just the writing.

**The fix:** the test extracts the pipeline from the script's own stdout and
*runs* it, against a stub `sudo` that marks what it starts and a `gunzip` that
refuses unless it was so marked, then compares what reached `psql` with what
`pg_dump` wrote, byte for byte. A second test strips the `sudo` and asserts
the refusal really happens, because a permissive double would make the first
test pass for any printed text at all.

## 17. Two pytest runs, one scratch database, 441 checks that did not run

FilmBill, P1a-2, 2026-10-23. The real-database fixtures create one scratch
database with a fixed name, `filmbill_pytest_scratch`, dropping and
recreating it at the start of the session. Two pytest processes against the
same Postgres — a full suite in one terminal and a single file in another,
which is what happens all day — then fight over it: the second run's
`DROP DATABASE IF EXISTS` fails because the first is still connected, the
fixture's `except` treats any failure to reach a database as "there is no
database", and the whole real-database suite **skips**.

The run printed `929 passed, 441 skipped` and exited **0**. Nothing was
wrong with the code. Every uniqueness constraint, every company-scoping
check and every trigger test had quietly not run, and the only thing that
said so was the `-rs` block, where 441 identical skip lines read as scenery.

This is case 4 of the mechanism — a skip read as a pass — with a twist worth
noticing: the project already has a guard for exactly this
(`conftest._no_postgres` FAILS instead of skipping when `CI` is set), and the
guard worked. CI was green because CI runs one pytest process. So the trap
was laptop-only, which is the kind that survives longest: it cannot be caught
by the check that exists, and it only ever appears when somebody is in a
hurry enough to run two things at once.

**The fix:** the scratch database name carries the process id, so concurrent
runs cannot collide at all. Asserted by running two files at once and
requiring zero skips from both — a test of the harness, which is the one
place that is the right subject.

## 18. A mutation that did not fail, because a different guard was holding

FilmBill, P1b part 0, 2026-10-23. The Change-country action is
non-destructive in five separate senses, and two of them — *an edited rate is
never touched* and *a user-created rate is never touched* — had a test each,
with a mutation to prove the test was load-bearing. Both mutations passed.
The protection was gutted and nothing went red.

Both tests used `AT-13`, the reduced Austrian rate, as the row that must
survive a switch to Germany. It does survive — but not for the reason under
test. It survives because the German pack has no key for its tax class, so a
**third** guard, `classes_without_equivalent`, keeps it. Remove the
edited-rate check entirely and `AT-13` is still there, still active, still
carrying the user's edit. The test asserted a true thing about a row that was
true for an unrelated reason.

This is rule 17b's own mechanism, in the place it is hardest to see: the
subject was not a double or a source-text match but a **real row in a real
database, asserted correctly**. What stood in for the subject was the choice
of row. Any system with several overlapping guards has rows that are
protected twice, and a test that picks one of those cannot distinguish its
guard from its neighbour's — which is exactly the thing a mutation is
supposed to tell you, so the mutation is also the only thing that can.

**The fix**, both halves of it: retarget to `AT-10`, which the switch to
Germany *frees* — the German pack has an equivalent class, so no other guard
covers it and only the edited-rate check keeps it. Then assert on the plan's
own `untouched` and `codes_deactivated` lists rather than only on the row's
final state, because the plan says *why* a row survived and the row itself
does not. Both mutations then produced real FAIL lines.

The general form, for the next person writing a mutation against a system
with layered protections: **pick the row that only the guard under test
protects, and assert the reason, not just the outcome.** If no such row
exists, the guard may be unreachable, which is worth knowing too.


## 19. A green run that had not run — `| tee` ate pytest's exit code

Found while pushing A1 (2026-11-23), and only because somebody asked why two
tests that fail locally did not fail in CI. The answer was that they *did*
fail in CI, every time, for as long as they had existed.

`.github/workflows/ci.yml` ran the suite as

```yaml
- name: Run tests
  run: python -m pytest apps/api/tests/ -q --tb=short -rs | tee test-output.txt
```

GitHub Actions runs a `run:` step, when `shell:` is not given, as `bash -e
{0}` — **without** `pipefail`. The documented table (github/docs,
`data/reusables/actions/supported-shells.md`) spells out both halves and even
warns about the difference:

| `shell` parameter | Command run internally |
|---|---|
| unspecified | `bash -e {0}` — "Note that this runs a different command to when `bash` is specified explicitly." |
| `bash` | `bash --noprofile --norc -eo pipefail {0}` |

So the step's exit status was **`tee`'s**, which is 0 whatever pytest thought.
The one thing still looking at the result was the next step's floor on the
passed count — `at least 750` — and 2267 passing out of 2269 clears it
without a flicker. The suite had grown ninefold since that floor was set,
which made it ninefold less able to notice anything.

What it hid: the two tests in `apps/api/tests/test_seed_dev_parties.py` that
drive the real seed script. They handed the script the **ambient**
`DATABASE_URL` rather than the scratch database the test actually writes to —
`SessionLocal` is patched to `pg_db`, so every insert lands in
`filmbill_pytest_scratch_<pid>` regardless, and the script reads that variable
only to decide whether it is allowed to run at all. CI sets `filmbill_test`,
which `DEV_DATABASE_NAMES` does not list, so `check_environment` refused,
`main()` returned 2 and `assert script.main() == 0` failed as `assert 2 == 0`.
Since `11afc1d`. Nobody saw it, because nothing was looking.

**The fix**, in three parts, because any one alone is undone by the next
edit:

1. a workflow-level `defaults: run: shell: bash`, which is what buys
   `-eo pipefail`;
2. `set -o pipefail` kept on each piped step as well, so a job that defines
   its own `defaults` — GitHub lets a job override the workflow's — cannot
   silently take it back;
3. `apps/api/tests/test_workflow_pipelines.py`, which parses every workflow
   and fails on any `run:` block containing a pipeline with neither a
   pipefail shell in effect nor `set -o pipefail` in the script. It is about
   **every** pipeline and not about `tee`; the next one will not be `tee`.

And the tests themselves now pass the scratch database's own URL, so they no
longer depend on what the runner happens to set. The safety guard in
`scripts/seed_dev_parties.py` was deliberately **not** widened: it exists so
sample customers cannot land in front of somebody real, and `filmbill_pytest*`
was already allowlisted for exactly this.

**One more thing the fix itself nearly broke**, which is worth the paragraph
because it is the same class of error pointing the other way. Turning pipefail
on makes `SKIPPED=$(grep -oE '[0-9]+ skipped' realdb-output.txt | ... )` fail
its pipeline when the grep matches nothing — and a failing pipeline inside
`$( )` aborts the step under `-e`, with no message. For that variable,
matching nothing is the **healthy** case, so the first green run after the fix
would have been the one that died. Hence `|| true` on every counted pipeline,
and a test asserting it stays there.

The general form: **a test's verdict has to survive the journey to the thing
that reads it.** Rule 12 already says a mutation must show a real FAIL line;
this is the same demand made of the pipeline between the FAIL line and the
build status. When a check and a count-floor disagree, the count floor is not
a safety net — it is what you will be left with, so set it against the suite
you have rather than the suite you had.

## 20. `[-1]` of a query with no ORDER BY — the newest row came back first

**B2b, 2026-11-26.** After B2b merged, CI's real-database step went red twice
in a row on `test_budget_production_fee.py::test_reset_to_preset`, a B1.2
test nothing in B2b touched: `assert None == 'Reset to the company preset'`.
Every local run was green — on the dev image, in CI's step order, and in a
from-scratch `python:3.11` + fresh Postgres copy of the job.

The helper was `pg_db.query(AuditEvent).filter(action == …).all()`, and the
test read `[-1]` as "the newest". Without an `ORDER BY`, Postgres returns rows
in heap order. That is insertion order only while nothing has been deleted:
the `pg_db` fixture clears every table with `DELETE` between tests, vacuum
frees those slots, and a later row is written into an earlier page. Shown on
the real server: insert, delete, `VACUUM`, insert — the newest row comes back
first. B2b added many more audit rows to the same session, which moved where
the free space was; the runner's vacuum timing did the rest. The test had
always depended on it; B2b only changed the dice.

**The fix** is the ordering the test meant: `.order_by(AuditEvent.created_at)`
in this helper and in the four helpers of the same shape (`test_budget_close`,
`test_budget_finish`, `test_budget_extras`, `test_devices_api`). Each request
is its own transaction, so two events from two requests have distinct
timestamps.

The general form: **"last" is a property of an ORDER BY, not of a list.**
Any `[0]` or `[-1]` on a query result asserts an order; if the query does not
state one, the assertion is about the storage engine's mood.

## 21. A route that raised made the test wait forever, not fail

**E-fixes, 2026-12-03.** A new restaurant-booking route used a constant its
module had not imported. The route raised `NameError`, and the test did not
fail: it sat there for about six hours. Postgres showed the test's connection
"idle in transaction". Nothing printed.

What happened [Likely — the stack and `pg_stat_activity` fit it, the lock was not traced]: Starlette's `TestClient` runs the app in a portal thread. An
exception the app does not handle should come back up as the request's
error. Here it came back up while the request's database session was still
open inside a transaction, and the test's own session was waiting on a lock
that the dead request held. Neither side could move. A real server would
have answered 500 and rolled back. The harness instead turned a crash into a
hang, and a hang looks like slowness, not like a failure.

**What found it:** pytest's own `faulthandler_timeout`. With
`-o faulthandler_timeout=120 -o faulthandler_exit_on_timeout=true`, a hung
test dumps every thread's stack and exits after two minutes. The stack named
the route and the line.

**Use them on every local run of the API suite.** A test that does not
finish is a failure; it should look like one within minutes, not six hours.
CI's job timeout is the outer limit, but it says only "cancelled", not which
test or which line.

The general form: **a harness that turns a crash into a wait hides the
crash.** When a test runs much longer than it should, assume an exception
and get the stack. Do not wait for it to finish.
