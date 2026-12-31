# FilmBill — LAN-only test instance on the TrueNAS server

A temporary FilmBill you can open from the office LAN, running on the TrueNAS
server next to FreeFrame. **Not production.** Its data survives rebuilds.
Mathias also points a Cloudflare Tunnel at it (`https://filmbill.yon.studio`);
see "Through the Cloudflare Tunnel" near the end.

Everything below runs **in a terminal on your Mac, over SSH to the server**,
unless a step says otherwise. Each step gives the full command — copy the
whole line — and says what to paste back.

**Where you end up:** `http://192.168.1.100:3100`

---

## What this does and does not touch

It creates its own Compose project (`filmbill-v2`), its own network, its own
images and its own data directory. It does not stop, restart, rebuild or
reconfigure FreeFrame, Immich, Cloudflare Tunnel, DockMon, Dockge or anything
else on that host, and no step in this document does either.

Two warnings worth reading once:

- **Mailpit has no authentication.** Anyone on the office LAN who can reach
  `http://192.168.1.100:8125` can read every message this instance has sent —
  including magic codes and invite links, which is the same as being able to
  sign in as anyone on it. Fine for test data. Never put real customer mail
  through it.
- **Do not enable auto-update for the `filmbill-v2-*` containers in DockMon.**
  Every service carries `com.centurylinklabs.watchtower.enable=false`, but
  that label is Watchtower's convention and DockMon does not read it. The
  images are built on the server and exist in no registry, so there is nothing
  legitimate to update them from.

---

## Step 1 — a read-only deploy key (server shell)

The server pulls the code itself. Give it a key that can read and nothing
else, separate from the key on your Mac.

```
ssh truenas_admin@192.168.1.34
```

```
ssh-keygen -t ed25519 -C "filmbill-v2-server-test" -f ~/.ssh/filmbill_deploy -N ""
```

```
cat ~/.ssh/filmbill_deploy.pub
```

**Paste back:** the whole `ssh-ed25519 …` line.

Then, in a browser on your Mac:

1. Open `https://github.com/OddOne1/filmbill/settings/keys`
2. Click **Add deploy key**
3. Title: `truenas server test (read-only)`
4. Key: paste the line above
5. **Leave "Allow write access" UNCHECKED**
6. Click **Add key**

Back in the server shell, tell SSH to use that key for GitHub:

```
printf 'Host github-filmbill\n  HostName github.com\n  User git\n  IdentityFile ~/.ssh/filmbill_deploy\n  IdentitiesOnly yes\n' >> ~/.ssh/config
```

```
ssh -T git@github.com -i ~/.ssh/filmbill_deploy
```

**Paste back:** the reply. `Hi OddOne1/filmbill! You've successfully
authenticated, but GitHub does not provide shell access.` is success.

---

## Step 2 — clone the repo (server shell)

**As your normal user, not with `sudo`.** FreeFrame is pulled with
`sudo git pull` and that habit makes git refuse later with *"detected dubious
ownership in repository"* — because the files end up owned by root while you
run git as yourself. Cloning as yourself avoids it entirely.

```
cd /mnt/HDDs/Applications/Dockers/stacks/
```

```
git clone github-filmbill:OddOne1/filmbill.git filmbill-v2-src
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && git log --oneline -1
```

**Paste back:** the one-line commit.

---

## Step 3 — the data directory (server shell)

This is the one thing that must survive everything else. It lives **outside**
the clone, so deleting and re-cloning the source never touches it.

```
sudo mkdir -p /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/{postgres,redis,minio,mailpit,open-meteo,backups}
```

Postgres inside its container runs as uid 999 and refuses to start on a
directory it cannot own:

```
sudo chown -R 999:999 /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/postgres
```

```
sudo chown -R 999:1000 /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/redis
```

MinIO and Mailpit run as root in their images and need no change. (Checked for
the fork named below, not assumed: `pgsty/minio` declares no `USER` and `id`
inside it reports uid 0.)

> **The S3 server here is a community fork, and that is a deliberate,
> bounded choice.**
>
> MinIO withdrew `minio/minio` and `minio/mc` from Docker Hub, and the quay.io
> mirror now requires authentication, so the images this stack used no longer
> resolve anywhere we can reach. The replacement is
> **`pgsty/minio:RELEASE.2026-08-04T00-00-00Z`** — a fork maintained by the
> Pigsty project: AGPL-3.0, **one maintainer**, whose stated scope is to
> "track CVEs and fix bugs", with **no commercial SLA**.
>
> That is acceptable *for this instance and for dev* because this is a LAN
> test environment, and because **production storage is real S3** —
> `docker-compose.prod.yml` runs no MinIO at all. A fork going quiet costs a
> test environment and never a customer's documents.
>
> It is **not** a reason to put this fork behind production storage. If a
> production deployment ever needs self-hosted object storage, that is its own
> decision with its own review, not an inheritance from this file.
>
> `.github/workflows/image-references.yml` now checks weekly that every image
> this repository names still resolves. That check did not exist when the
> MinIO images were withdrawn, which is why nobody noticed for weeks: every
> machine that ran the stack already had the layers cached.

```
ls -la /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/
```

**Paste back:** that listing.

> **Snapshots.** Open the TrueNAS UI → **Data Protection → Periodic Snapshot
> Tasks** and check whether a task covers the dataset this path sits in. Tell
> me what you find — I have not assumed either way. If it is not covered,
> Step 9's backup script is the only copy of this instance's data.

---

## Step 4 — generate the environment (server shell)

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && ./scripts/gen-server-test-env.sh
```

It asks six questions. **Press Enter for every one** — the defaults are this
server's values:

| Question | Default |
|---|---|
| Server LAN IP | `192.168.1.100` |
| Web port | `3100` |
| API port | `8100` |
| MinIO S3 port | `9100` |
| Mailpit UI port | `8125` |
| DATA_DIR | `/mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data` |

It writes `.env.server-test` with fresh random secrets, mode 600, and
**refuses to run twice** — that file holds the only copy of the database
password for the data in Step 3.

**Paste back:** the last two lines it prints.

> **Why `192.168.1.100` and not `192.168.1.34`.** The server has both. `.34`
> is a DHCP lease on `eno2`; `.100` is static on `bond50`. Every port here is
> published on one specific address, and if that address ever stops being on
> the host, `up` fails with **"cannot assign requested address"** — and every
> link already emailed points somewhere nobody answers. `.34` still works for
> SSH; it is just not what the stack should bind to.

---

## Step 5 — pre-flight (server shell)

Read-only. It creates, starts, stops and removes nothing.

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && ./scripts/server-test-preflight.sh
```

**Paste back:** all of its output.

It refuses if a port is taken, if `LAN_IP` is not actually on the host, if
`DATA_DIR` is unset, or if this project is already running (in which case use
Step 8, not Step 6). It warns — and continues — if the address is a DHCP
lease. It also **lists** anything else on the host named `filmbill` without
touching it; if a v1 turns up there, stop and tell me.

---

## Step 6 — first build and start (server shell)

Two separate commands. Never `up --build`: on this host a combined invocation
has silently reused a stale image before, and a stale worker has broken email
in FreeFrame more than once.

**Build** (several minutes; the web image compiles a production Next build):

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 build --no-cache
```

**Then start:**

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```

**Paste back:** the last 20 lines of the build, and all of the `up` output.

Check what is running:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 ps
```

**Paste back:** that table. Every service should be `Up`; `web` and `api` take
up to a minute to report `(healthy)`, and so does `proxy`, which serves both
on port 3100.

If something is not up:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 logs --tail=80 api
```

(swap `api` for whichever service, and paste it back)

Database migrations run automatically when `api` starts — there is no separate
step and you should never run one by hand.

---

## Step 7 — first-run setup (your browser, on the office LAN)

Open:

```
http://192.168.1.100:3100
```

A fresh instance has no accounts, so it sends you to the setup screen. Create
the first superadmin there: your name, your email, and a password that
satisfies the policy (12+ characters with an upper-case letter, a lower-case
letter, a digit and a symbol — it tells you if it is short).

Then test that mail works, because almost everything else depends on it:

1. Sign out.
2. On the login screen choose the email-code option and enter your address.
3. Open `http://192.168.1.100:8125` — the Mailpit inbox.
4. The message should be there, and **the link in it must start
   `http://192.168.1.100:3100`**. If it says `localhost`, stop and tell me:
   `FRONTEND_URL` has not reached the API.

**Paste back:** whether the code arrived, and the first line of the link.

---

## Step 8 — updating to newer code (server shell)

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && git pull
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 build --no-cache
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```

Your data is untouched by this — it lives in `DATA_DIR`, not in the
containers.

### One-off: the move from Redis to Valkey (2026-12-10)

Redis 7.4 and later are not open source, so the stack now runs **Valkey**
(`valkey/valkey:9.2.2-alpine`). Valkey cannot read the data files an older Redis
7.4 wrote: started on one it stops with `Can't handle RDB format version 12`
(observed, not assumed). The instance therefore needs its Redis directory
cleared **once**. It holds only short-lived things: login codes, rate-limit
counters, the hospital-search timestamp and queued background jobs. Nothing a
person typed is in it. Do this when nobody is logging in and no mail is waiting
to be sent. A login code requested just before is lost and has to be asked for
again.

**Where:** the server shell. Run the lines one at a time.

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && git pull
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 down
```

```
sudo rm -rf /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/redis/*
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 build --no-cache
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```

`down` keeps every other data folder. The `redis` folder keeps its owner
(`999:1000`): the Valkey image runs as the same uid and gid. The first `up -d`
downloads the Valkey and Gotenberg 8.40.0 images (the Gotenberg one is about
2.5 GB). **Paste back:** the last 15 lines of
`sudo docker ps --format '{{.Names}}  {{.Status}}' | grep filmbill-v2`.

The same applies to any other stack that ran the old Redis image with
`--appendonly`: clear its Redis directory or volume once before the first start.

> **If you change `LAN_IP` or `WEB_PORT`,** `down` and `up -d` are enough:
> the browser calls the API at `/api` on whatever address the page came from,
> so no address is compiled into the bundle any more.

---

### Weather on call sheets (2026-12-30)

The stack runs its own Open-Meteo (service `open-meteo`, AGPL-3.0). Nothing has
to be added to `.env.server-test`. Its published image is built for Intel
Skylake level processors (about 2015 on; AMD Ryzen and EPYC are fine). A
processor without AVX2 cannot run it, and one that is too old shows `Illegal
instruction` in the container's log. Check once, on the server shell; it should
print `avx2`:

```
grep -m1 -o avx2 /proc/cpuinfo
```

Then the three update lines above. After them, ask it for a forecast (the first
answer can take a minute):

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 exec api python -c "from apps.api.services import weather_client as w; r = w.forecast(48.2082, 16.3738); print(r['timezone'], len(r['days']), 'days')"
```

Expected: `Europe/Vienna 16 days`. Otherwise paste back the output and the last
lines of `sudo docker logs --tail 30 filmbill-v2-open-meteo`.

---

## Step 9 — backup and restore (server shell)

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo ./scripts/server-test-backup.sh
```

**`sudo`, because the script needs root twice over:** it talks to the Docker
socket, and it writes into `DATA_DIR`, which is root-owned (Step 2 created it
with `sudo mkdir`). Run as a normal user it fails at the first of those with
*"permission denied while trying to connect to the Docker daemon socket"*.

It writes a timestamped `pg_dump` into `DATA_DIR/backups/`, keeps the newest
14, and prints the exact restore command for the file it just made. The file
is **mode 600** and the directory **700**: a dump of this database holds every
password hash and every bank account number in the clear, and on a shared NAS
world-readable means readable by every account on the box. The script prints
the mode it actually achieved, so a cron mail says what is true rather than
what the script intended.

**Paste back:** its last few lines, including the `mode` line.

> **One-off, for dumps taken before 2026-10-20.** Files that already exist
> keep the mode they were created with; no script can fix that retroactively.
> Run this once:
>
> ```
> sudo chmod 700 /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/backups
> sudo sh -c 'chmod 600 /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/backups/*.sql.gz'
> sudo ls -l /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/backups
> ```
>
> **The `sh -c` and the second `sudo` are the point.** Your shell expands
> `*.sql.gz` *before* `sudo` runs, as you — and once the directory is 700 you
> cannot read it, so the glob matches nothing and the line dies with
> *"no matches found"* having changed no file at all. Wrapping it in
> `sudo sh -c '…'` hands the pattern to a root shell, which can see the
> directory and expand it. The same applies to every later command in this
> document that names a path inside `backups/`: **root has to do the reading,
> the listing and the globbing, not just the writing.**

To restore, use the command the script printed. Every stage of it carries
`sudo`, and both of them need it: the `gunzip` that **reads** the dump,
because the file is 600 inside a 700 root-owned directory, and the compose
call that feeds it to `psql`, because of the Docker socket. Without the first
you get *"gzip: …: Permission denied"*; without the second, *"permission
denied while trying to connect to the Docker daemon socket"*. Both read as a
broken instruction rather than as a missing prefix, and the drill of
2026-10-20 hit each of them in turn. It stops `api`, `worker`, `email_worker`
and `beat` first so nothing writes mid-restore, and restarts them after.

> Do not drop the `sudo` from the `gunzip` stage on the grounds that the
> restore still "runs". It does: the pipeline's exit status is `psql`'s, so a
> `gunzip` that printed *Permission denied* and nothing else leaves you with a
> silent, successful-looking restore of an empty stream.

### Proving the backup

**A dump that exists proves nothing.** The first two taken in the drill of
2026-10-20 held an empty `company_bank_accounts` and would have restored an
empty table just as happily — a restore that "worked" and recovered nothing
anybody would miss. A backup is proven only by restoring **data you can
recognise**, so do this once, deliberately:

1. **Put something recognisable in.** In the browser, Settings → Company →
   Bank accounts, add an account labelled `BACKUP-PROBE`.

2. **Take the dump and check the probe is in it.**

   ```
   cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo ./scripts/server-test-backup.sh
   sudo sh -c 'zcat "$(ls -1t /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data/backups/*.sql.gz | head -1)"' | grep -c BACKUP-PROBE
   ```

   Everything that touches the directory is inside `sudo sh -c '…'` — the
   `ls`, the glob and the `zcat` — because the directory is root-only. Only
   the `grep` runs as you, and it reads the pipe rather than the file.

   It must print `1` or more. `0` means the dump does not contain the row you
   just created, and nothing after this step is worth doing until that is
   understood.

3. **Change the row.** In the browser, rename that account to
   `PROBE-CHANGED`.

4. **Restore**, using the command the script printed in step 2 — the one with
   `sudo` on *both* stages, the `gunzip` as well as the compose call —
   including the `stop` before and the `start` after.

5. **Check it came back.** Reload Settings → Company → Bank accounts. The
   label must read `BACKUP-PROBE` again. That, and only that, is a proven
   backup: data you recognise went away and came back.

6. Remove the probe account when you are satisfied.

**Paste back:** the number from step 2 and what the label says in step 5.

---

## Step 10 — stopping, starting, removing

**Stop** (keeps everything, including data):

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 down
```

**Start again:**

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```

> ### Never add `-v` to `down`
>
> `down -v` removes volumes. This stack keeps its data in bind mounts
> precisely so that command cannot reach it, but do not rely on that — `-v`
> appears nowhere in this document or in any script here, and it should not
> start now. There is no reason to ever type it for this stack.

**Remove the test instance completely**, leaving everything else on the host
alone. Four steps, in this order:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 down
```

```
sudo docker images --format '{{.Repository}}:{{.Tag}}' | grep '^filmbill-v2-' | xargs -r sudo docker rmi
```

```
sudo rm -rf /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src
```

```
sudo rm -rf /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-data
```

The `grep '^filmbill-v2-'` is anchored on purpose: it matches only images this
stack built and cannot match a `filmbill` or `oddone1/filmbill` belonging to a
v1. The last command deletes the data for good — take a backup first if you
want to keep it.

---

## When it will not come up

**`Error ... cannot assign requested address`** — `LAN_IP` is not on the host
any more (a changed DHCP lease, or a network reconfiguration). Check:

```
ip -4 addr | grep inet
```

Then set `LAN_IP` in `.env.server-test` to an address that is listed,
`down` and `up -d`.

**`port is already allocated`** — something else took the port since the
pre-flight. Find the owner:

```
sudo lsof -nP -iTCP:3100 -sTCP:LISTEN
```

**`web` stuck `(unhealthy)` but the site works** — tell me rather than
ignoring it. The probe deliberately uses `http://127.0.0.1:3000/login` and not
`localhost`, because `localhost` inside these images resolves to IPv6 first
while the server listens on IPv4 only; FilmBill's dev stack sat
`(unhealthy)` for 213 consecutive checks on exactly that.

**`postgres` exits immediately** — ownership on the data directory. Re-run the
`chown` in Step 3 and paste back:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 logs --tail=40 postgres
```

**A magic-code link says `localhost`** — `FRONTEND_URL` did not reach the API.
Paste back:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 exec api printenv FRONTEND_URL
```

---

## When the hospital search cannot reach the map service

The Hospitals section of a project's Locations tab asks OpenStreetMap's
Overpass servers for hospitals near the shooting locations, and a pasted map
link asks Nominatim for the address. Both need **outbound HTTPS** from the
`api` container. Since E-fixes the section says which of three things went
wrong, and **Settings → Admin → Services** shows "Map services: hospitals
(Overpass)" as *reachable*, *not reachable* or *not tried yet*, from the last
real search (nothing is sent just to fill that line).

**1. Can the API container reach the internet at all?** Paste back the
output:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 exec api python -c "import httpx; r = httpx.get('https://overpass-api.de/api/status', timeout=15); print(r.status_code, r.text[:200])"
```

| You see | It means |
|---|---|
| `200 Connected as: …` and a few lines about slots | The container reaches the internet and this Overpass server answers. |
| `429` or `504` | Reachable, but the free server is busy. The search tries the next server by itself. |
| `httpx.ConnectError: [Errno -3] Temporary failure in name resolution` | No DNS inside the container. Check the host's DNS and Docker's `dns` setting. |
| `httpx.ConnectError: [Errno 101] Network is unreachable` or `[Errno 111] Connection refused` | No route out, or a firewall blocks outbound HTTPS from the Docker network. |
| `httpx.ConnectTimeout` | Packets leave but nothing comes back — usually a firewall that drops instead of refusing. |

**2. The search exactly as FilmBill runs it** (every configured server, in
order, with the retry). Paste back the output:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 exec api python -c "from apps.api.services import osm_hospitals as o; print(o.urls()); print(len(o.near(48.2082, 16.3738, 2000, use_cache=False)), 'hospitals found')"
```

A number of hospitals found means the search works. Otherwise each failed
server prints one line `Overpass hospital search failed: host=… kind=…
error=… status=… elapsed=…`, then `HospitalSearchError:` with the sentence
the screen shows. `kind=cannot_connect` is step 1's network problem;
`kind=busy` a busy server; `kind=unreadable` an answer that was not Overpass
JSON (a captive portal or a proxy's error page looks like that).

**"The free map service has blocked this server's internet address."** The
public server overpass-api.de bans addresses that use an anonymous
User-Agent, ignore a "busy" answer or ask again and again; a ban does not
lift by itself. FilmBill now names itself in the User-Agent, never retries a
busy answer at once, leaves a refusing server alone for a while and keeps
answers for a day, but an address that is already banned stays banned. Check
it with `https://overpass-api.de/api/status` from the `api` container (step 1):
a body starting `Your queries are permanently banned` is the ban. The way
out is a map server of your own (`OVERPASS_URLS` can point at it) or another
public server.

### Your own map server (Austria)

Since 2026-12-10 the stack runs its own Overpass server, the service
`overpass` (image `wiktorn/overpass-api`, MIT; data from OpenStreetMap through
Geofabrik, ODbL). Only the `api` container asks it, over the compose network;
no port is published. The public servers stay behind it in `OVERPASS_URLS` as
a fallback. It holds **Austria only**: a shoot elsewhere finds "no hospital
known", and the hospital is added by hand (**New location**, use Hospital).
Search is a convenience; nothing else depends on it.

**First time** (the `.env.server-test` made earlier still lists only the
public servers, so it must be changed once). On the TrueNAS shell, one line
each:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && git pull
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sed -i 's#^OVERPASS_URLS=.*#OVERPASS_URLS=http://overpass/api/interpreter,https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter#' .env.server-test && grep '^OVERPASS_URLS' .env.server-test
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && . ./.env.server-test && sudo mkdir -p "$DATA_DIR/overpass" && echo "$DATA_DIR/overpass"
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 build --no-cache
```

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```

The first start downloads Austria (about 1 GB) and builds the database. That
takes a while (an hour or more is normal on a NAS; [Guessing]). Watch it:

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 logs --tail 30 overpass
```

It is ready when the container has stopped once and started again (or the log
shows requests being served). Then run the search test of step 2 above: the
number of hospitals found should be above zero, from `overpass`. While it is
not ready the section says it cannot reach the map service, and manual entry
works as always.

**Another region later.** Set `OVERPASS_PLANET_URL` and `OVERPASS_DIFF_URL` in
`.env.server-test` (Geofabrik's `…-latest.osm.pbf` and `…-updates/` of the
same region), stop `overpass`, empty `${DATA_DIR}/overpass`, run `up -d`. The
database is rebuilt from scratch; the disk needed grows with the region.

**Other servers.** An admin can choose the Overpass servers in
`.env.server-test` — comma-separated, tried in order:

```
OVERPASS_URLS=https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter
```

(the default; both were listed as public, global and keyless on the Overpass
wiki on 2026-12-03). `NOMINATIM_URL` sets the address lookup the same way.
After changing either, run the `up -d` command from Step 8 — no rebuild is
needed for a changed variable.

When nothing can be reached, the Hospitals section keeps working: add the
hospital by hand with **New location** and the use Hospital.

---

## Things that behave differently on plain `http://`

`http://192.168.1.100:3100` is not a "secure context" the way `https://` and
`http://localhost` are, so a few browser APIs are unavailable. What that
means here:

- **Copying an invite link** falls back to showing you the link to copy by
  hand, instead of putting it on the clipboard. Expected on this instance, not
  a bug.
- Sign-in, two-factor codes, invites, PDFs and everything else work normally:
  the session is a bearer token, and no cookie here is marked `Secure`.

---

## Through the Cloudflare Tunnel

Port 3100 is the `proxy` service (Caddy, `deploy/server-test/Caddyfile`). It
sends `/api/...` to the API and everything else to the web app, so the browser
only ever talks to the address it opened. Until 2026-12-08 the web bundle had
`http://192.168.1.100:8100` compiled in instead: on the LAN that worked, but on
`https://filmbill.yon.studio` Safari blocked every API call ("Fetch API cannot
load … due to access control checks") and the login page said "Failed to send
code".

The tunnel keeps pointing at `http://192.168.1.100:3100`; nothing changes in
Cloudflare.

**Emailed links.** They use the LAN address unless you set `PUBLIC_URL` in
`.env.server-test`, for example:

```
PUBLIC_URL=https://filmbill.yon.studio
```

Then restart (no rebuild needed):

```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```

**Check it works** — the API through the proxy, from the server shell:

```
curl -s http://192.168.1.100:3100/api/health
```

**Paste back:** that one line. It should be the same JSON as
`curl -s http://192.168.1.100:8100/health`.

**Files and PDFs.** A booking confirmation (project → Locations) and a released
call sheet PDF are downloaded through the API (`/api/files/object/...`, a link
that works for ten minutes), not straight from MinIO, so they open on the
tunnel too. Until 2026-12-10 they were presigned MinIO addresses
(`http://192.168.1.100:9100`) and only worked on the LAN.

**Where the mail goes.** This stack sends all mail to Mailpit
(`http://192.168.1.100:8125`, LAN only) unless Settings → Email says
otherwise. A sign-in code requested through the tunnel is therefore in
Mailpit, not in a real inbox.

**Be aware:** anything reachable through the tunnel is on the internet. The
login, 2FA and rate limits are the protection; Mailpit (8125) and MinIO (9100)
are not routed through the tunnel and stay LAN-only.
