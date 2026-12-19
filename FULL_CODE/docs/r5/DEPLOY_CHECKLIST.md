# Put Feedback Engine online: your checklist (free, about 20 minutes)

Target: `https://feedbackengine.perfectionists.me`, Render free plan, Singapore. Everything is free. Render deploys
from the branch **`deploy/render-prep`**, so `main` stays exactly as submitted. Details and limits:
[../../deploy/README.md](../../deploy/README.md).

## A. Put the data file somewhere private (free)

The app needs the organiser CSVs, but they must never go in this public repository. The zip is already built on
your Mac:

- File: `dist/hosting/r5data.zip` in the repo folder (2.5 MB, the six organiser CSVs, git-ignored)
- Its SHA-256: run `shasum -a 256 dist/hosting/r5data.zip` from the repo folder. It prints
  `65c8135f148f861f6f193ebf675bc63235f8a51d563557d4e0dda63e07da31ee`.
  (Use this exact file. Re-zipping changes the checksum; if you ever rebuild it, re-run the command and paste the
  new value in step B4.)

1. On GitHub create a **private** repository, for example `Feedback_engine_data`, and upload `r5data.zip` to it.
2. GitHub > Settings > Developer settings > Fine-grained tokens > Generate new token: only that repository,
   permission **Contents: Read-only**, expiry as you like. Copy the token.
3. Your data link is `https://raw.githubusercontent.com/AdhityaSreenivas/Feedback_engine_data/main/r5data.zip`
   (change the repository name if you chose another).

## B. Render: create the site

1. Go to <https://dashboard.render.com> and sign in with GitHub. Allow Render to read the `Feedback_engine`
   repository.
2. **New > Blueprint**. Pick `AdhityaSreenivas/Feedback_engine`, branch **`deploy/render-prep`**, Blueprint Path
   **`FULL_CODE/deploy/render.yaml`**.
3. Render lists two items: web service `feedback-engine` (plan **Free**, region **Singapore**) and database
   `feedback-engine-db` (plan **Free**, region **Singapore**). If either says a paid plan, stop and pick Free.
4. Render asks for four values. Paste:

   | Name | What to paste |
   |---|---|
   | `R5_DATA_URL` | the data link from A3 |
   | `R5_DATA_SHA256` | `65c8135f148f861f6f193ebf675bc63235f8a51d563557d4e0dda63e07da31ee` |
   | `R5_DATA_AUTH_HEADER` | `Authorization: token ` followed by the token from A2 |
   | `R5_DEMO_PASSWORD` | leave empty (demo accounts then work by one click only), or 10+ characters |

   The rest is set by the Blueprint: `ENABLE_PERSONAS=1`, `ENABLE_DEMO_LOGIN=1`, `DEMO_READONLY=1`,
   `DATABASE_URL` (from the free database), Python 3.11, and the working folders. No session secret is needed:
   sign-in sessions are random server-side tokens stored in the database.
5. Click **Apply**. The first build takes about 3 to 5 minutes. Watch **Logs**; it is ready at
   "You can now view your Streamlit app".
6. Check `https://feedback-engine.onrender.com/_stcore/health` (Render shows the exact name) prints `ok`, then
   open `https://feedback-engine.onrender.com`: the sign-in page loads; **Sign in as the judge** opens Home.

## C. Render: add your domain

1. Open the `feedback-engine` service > **Settings > Custom Domains**. `feedbackengine.perfectionists.me` is
   listed from the Blueprint (if not, **Add Custom Domain** and type it).
2. Render shows the record to create, normally a CNAME to `feedback-engine.onrender.com`.

## D. Your domain registrar (where `perfectionists.me` is managed)

1. DNS settings for `perfectionists.me`: **add a record**

   | Type | Host / Name | Points to / Value | TTL |
   |---|---|---|---|
   | CNAME | `feedbackengine` | `feedback-engine.onrender.com` (exactly what Render showed) | default |

2. Delete any other A, AAAA or CNAME record whose host is `feedbackengine`. If the domain is on Cloudflare, set
   this record to **DNS only** (grey cloud) until Render has verified it.
3. Back in Render, click **Verify**. It turns to *Verified* and then *Certificate issued*, usually within minutes,
   sometimes up to an hour.

## E. Final checks

1. `https://feedbackengine.perfectionists.me/_stcore/health` prints `ok`.
2. `https://feedbackengine.perfectionists.me` shows the sign-in page with a padlock (HTTPS).
3. Sign in as the judge; open Home, Operational overview and Regional brief; download one PDF brief.
4. Sign in as a Function Owner demo account: the sidebar says "View-only demo" and save buttons are greyed out.
5. Wait a minute, reload, sign in again: users and the audit log are still there (they live in the database).

## Know before you share the link

- **The free site sleeps** after about 15 minutes without visitors. The next visit waits about 30 to 60 seconds
  while it wakes and re-downloads the data. Open it yourself a minute before a demo.
- **With demo sign-in on, the organiser data is effectively public**: anyone with the link can read every page.
  `DEMO_READONLY=1` stops visitors changing anything, but they can still read. Make sure the organisers allow
  this. To close it, set `ENABLE_DEMO_LOGIN=0` in Render > Environment and give people real accounts.
- **The free database expires** after Render's free period (30 days when written); check the date in the Render
  dashboard. Only sign-ins, statuses and the audit log are in it; the app itself and the data file are unaffected.
- To stop the site: suspend the service in Render and delete the CNAME at the registrar.
