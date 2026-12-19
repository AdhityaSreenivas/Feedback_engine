# Hosting Feedback Engine on Render (free plan)

The hosted dashboard is the same app as `streamlit run FULL_CODE/r5_app.py`, with role-based sign-in on, a
shared PostgreSQL database, and the organiser data fetched at start from a private link. The RT-05 submission
(`submission/`, `detect.py`, the zip) never depends on Render or on the internet.

Target: `https://feedbackengine.perfectionists.me`, Render region Singapore, free plan only.

> Status: the repository is ready and was tested locally in production mode (below). The site is live only once
> you have done the Render and DNS steps in section 6 and Render shows the domain as verified.

## 1. What runs where

| Piece | Hosted (Render) | Local / offline |
|---|---|---|
| App entry | `FULL_CODE/r5_app.py` (Streamlit) | same |
| Python | 3.11 (`PYTHON_VERSION`) | 3.11 |
| Packages | `FULL_CODE/requirements-render.txt` (no LightGBM, Polars, DuckDB or PyTorch: the app does not use them) | `pip install -e "FULL_CODE[dev,dashboard]"` |
| Users, sessions, statuses, assignments, reroutes, reviews, audit log | PostgreSQL (`DATABASE_URL`) | SQLite files in `.r5_workspace/` |
| Organiser CSVs | downloaded at start from `R5_DATA_URL`, checked against `R5_DATA_SHA256`, kept in `/tmp/r5_data` | `data/` (git-ignored) |
| Custom-dataset lab uploads | `/tmp/r5_workspace` (temporary: lost on restart or redeploy) | `.r5_workspace/` |
| Health check | `/_stcore/health` (Streamlit's own) | same |

## 2. Files

- `FULL_CODE/deploy/render.yaml`: the Render Blueprint (web service + PostgreSQL, both `plan: free`,
  `region: singapore`, custom domain listed). It holds no secret.
- `FULL_CODE/requirements-render.txt`: pinned hosted packages (the versions the tests passed with).
- `FULL_CODE/src/feedback_engine/r5/db.py`: one database layer; SQLite by default, PostgreSQL when
  `DATABASE_URL` is set. Each write is one transaction; schema migrations run at start, once, under a
  PostgreSQL advisory lock.
- `FULL_CODE/src/feedback_engine/r5/hosting.py`: the private data download (https only, SHA-256 required,
  only the six known CSV names are written, no paths taken from the zip, URL and token never logged).

## 3. Commands

- Build: `pip install -r FULL_CODE/requirements-render.txt`
- Start: `streamlit run FULL_CODE/r5_app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
- Health check path: `/_stcore/health`

## 4. Environment variables

| Name | Value | Secret | Notes |
|---|---|---|---|
| `PYTHON_VERSION` | `3.11.11` | no | set by the Blueprint |
| `ENABLE_PERSONAS` | `1` | no | sign-in required; nothing is shown before sign-in |
| `ENABLE_DEMO_LOGIN` | `1` | no | one-click demo accounts on the sign-in page (your choice: "demo on"). Set `0` to turn them off |
| `DEMO_READONLY` | `1` | no | demo accounts see everything their role sees but cannot save, assign, reroute, review or manage users (buttons greyed out, server refuses). Set `0` to let visitors try changes |
| `DATABASE_URL` | from the Render database | yes | filled in by the Blueprint; never printed (only `user:***@host`) |
| `R5_DATA_URL` | https link to `r5data.zip` | yes | see section 5 |
| `R5_DATA_SHA256` | `65c8135f148f861f6f193ebf675bc63235f8a51d563557d4e0dda63e07da31ee` | no | SHA-256 of the zip built on 2026-12-19; a different zip is refused |
| `R5_DATA_AUTH_HEADER` | e.g. `Authorization: token <read-only token>` | yes | only for a private link |
| `R5_DEMO_PASSWORD` | 10+ characters, or empty | yes | password for the demo accounts; empty = random, one-click only |
| `R5_DATA_DIR` | `/tmp/r5_data` | no | set by the Blueprint |
| `R5_WORKSPACE_DIR` | `/tmp/r5_workspace` | no | set by the Blueprint |
| `R5_DB_POOL_MAX` | `10` (default) | no | optional: database connections per process |

**With demo sign-in on, anyone who opens the site can sign in as any role, including Admin and the judge,
and see the organiser data.** With `DEMO_READONLY=1` (set by the Blueprint) they cannot change anything; with
`0` they could also change shared statuses and users. Confirm the organisers allow their data on a
public site. To restrict it later, set `ENABLE_DEMO_LOGIN=0` and give people real accounts from the Users page.

## 5. The private data file (free)

The zip is built on your Mac in `dist/hosting/r5data.zip` (git-ignored, 2.5 MB, SHA-256 above). It holds
the six organiser CSVs. Simplest free private host:

1. Create a **private** GitHub repository (e.g. `Feedback_engine_data`) and upload `r5data.zip` to it.
2. Create a fine-grained personal access token with read-only *Contents* access to that one repository.
3. In Render set
   - `R5_DATA_URL` = `https://raw.githubusercontent.com/<you>/Feedback_engine_data/main/r5data.zip`
   - `R5_DATA_AUTH_HEADER` = `Authorization: token <the token>`

(An unlisted Dropbox link ending in `?dl=1` also works without a header, but anyone with the link can download
the file.)

## 6. What you do in Render and at your registrar

1. Render dashboard: **New > Blueprint**, connect GitHub repository `AdhityaSreenivas/Feedback_engine`, branch
   `deploy/render-prep` (main stays as submitted), **Blueprint Path** `FULL_CODE/deploy/render.yaml`. Render lists a free web service
   `feedback-engine` and a free PostgreSQL `feedback-engine-db`, both in Singapore.
2. When it asks for the `sync: false` values, enter `R5_DATA_URL`, `R5_DATA_SHA256`,
   `R5_DATA_AUTH_HEADER` and `R5_DEMO_PASSWORD` (or leave the last empty). Click **Apply**.
3. Wait for the first deploy (about 3 to 5 minutes). Open `https://feedback-engine.onrender.com` (Render shows
   the exact name) and check the sign-in page loads.
4. Service > **Settings > Custom Domains**: `feedbackengine.perfectionists.me` is listed from the Blueprint
   (add it if not). Render shows the DNS record to create.
5. At your domain registrar for `perfectionists.me`, add:

   | Type | Name / Host | Value / Target | TTL |
   |---|---|---|---|
   | CNAME | `feedbackengine` | `feedback-engine.onrender.com` (use the exact value Render shows) | Auto or 300 |

   Remove any other A, AAAA or CNAME record for `feedbackengine`. If you use Cloudflare, set the record to
   "DNS only" (grey cloud) until Render verifies it.
6. In Render click **Verify**. When it shows *Verified* and *Certificate issued*, the site is live at
   `https://feedbackengine.perfectionists.me`.

## 7. Free-plan limits (Render, as of this writing; check Render's pricing page)

- The free web service sleeps after about 15 minutes without visitors; the next visit waits about a minute
  while it starts (it then downloads the data again, a few seconds).
- 512 MB memory: the app used 313 to 344 MB after every page was opened (measured locally, two runs).
- The free PostgreSQL database expires after a limited period (30 days at the time of writing) unless upgraded;
  export it before then if you need the records (`pg_dump` with the external URL Render shows).
- Lab uploads live in `/tmp` and are lost on sleep, restart or redeploy. Everything in the database persists.

## 8. Deploy, migrate and roll back

- **Deploy:** push to `deploy/render-prep` (auto-deploy is on; switch the service to `main` once hosting is merged), or **Manual Deploy** in Render.
- **Migrations:** run automatically at start; they only add tables or columns and are recorded in
  `schema_migrations`. Nothing to run by hand.
- **Roll back:** Render > service > **Events**, pick the previous deploy, **Rollback**. Migrations are additive,
  so an older version still runs on the newer database. Or `git revert` the merge on `main` and push.
- **Take it down:** suspend the service in Render, and remove the CNAME at the registrar.

## 9. Tests run before declaring it ready (2026-12-19)

| Check | Result |
|---|---|
| Stores on SQLite and on PostgreSQL 15 (throwaway local database): data survives a new store object (restart) | pass |
| 8 users writing statuses and reviews at once (40 each) | pass, none lost |
| Two admins deciding the same reroute at once (6 tries) | exactly 1 wins, 5 get "already decided" |
| Same username created 4 times at once | 1 created, 3 get "taken" |
| Sessions: two users, one user in two browsers, sign-out, forged token | isolated; sign-out ends only that session |
| Private data zip: wrong or missing SHA-256, missing file, `../` paths, http link | refused / ignored |
| Production mode: fresh clone, clean Python 3.11 venv from `requirements-render.txt`, no `data/` folder, PostgreSQL, data downloaded from a link and checked | all 26 pages open as the judge, no errors in the log, 313 to 344 MB memory |
| Signed-out visit to `/admin_console` | sign-in page; no admin content |
| View-only demo (`DEMO_READONLY=1`) | write buttons disabled, sidebar says so; the server refuses demo writes (unit test) |
| Audit log | append-only on SQLite and PostgreSQL (update and delete refused by triggers) |
| SQLite fallback (no `DATABASE_URL`) | starts and signs in the judge |
| Restart of the production-mode app (3 restarts) | 11 users and all audit rows kept, no duplicate demo users; judge signs in again |
| Logs | no password, token, data URL or checksum printed |
| Full test suite in a fresh clone of `deploy/render-prep`, with the PostgreSQL cases on | 461 passed, 1 skipped (needs the organiser pack folder beside the repository) |

Unverified until you deploy: Render's build itself, the custom domain and its certificate, cold-start time on
the free plan.
