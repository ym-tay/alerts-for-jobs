# Note
well turns out, i need to learn scripting more effectively if I wanted to do this system thing correctly. what a suprise right???????? anyway,
I did the pic today, nothing can explain me more ten a cat in a tie.
might need to rename this as rssflux has almost nothing to do with this right now as it's more of a scraping and api project right now... thinking of this, i need to remake this whole thing too, the work and grid continue to the never ending cycle it is.

# Concours alerts (emploi-public.ma → your inbox)
aka a scraper and an email sender but sadly the site can only be accessed from morocco so i can't host it on render for it to be always there. as of now it works using the system task scheduler. i will 100% switch to linux in about a week? yeah most likely

## Files

| File | What it does |
|---|---|
| `alerts.py` | Fetches, filters, dedupes, sends. Runs on its own too. |
| `app.py` | Small web service with a `/run` URL for the daily trigger. |
| `get_token.py` | Run once on your PC to get the Gmail refresh token. |
| `render.yaml` | Render blueprint (free web service). |

## 1. Test the filter on your PC (2 min)

```bash
pip install -r requirements.txt
KEYWORDS="informatique,ingénieur" python alerts.py --dry-run
```

It prints what it found and what matched. If it says `Read 0 concours`, the
site's HTML differs from what the script expects: open the list page, look at
the address of one concours link, and set `LINK_PATTERN` (a regex) and/or
`LIST_URLS` to match. Send me the page source and I'll set them for you.

Keywords are case- and accent-insensitive (`ingenieur` matches `Ingénieur`),
work in Arabic too, and are comma-separated. `EXCLUDE_KEYWORDS` drops a
concours even if it matched.

## 2. Gmail API credentials (10 min, once)

Use the spare Gmail for all of this.

1. Open https://console.cloud.google.com/ and create a project.
2. **APIs & Services → Library** → search **Gmail API** → **Enable**.
3. **Google Auth Platform → Branding / Audience** (the OAuth consent screen):
   user type **External**, fill in the app name and your email.
   Then on **Audience**, click **Publish app** so it's "In production".
   If you leave it in "Testing", the token stops working after 7 days.
   (It will say the app is unverified; that's fine for personal use.)
4. **Clients → Create client** → type **Desktop app** → download the JSON.
5. On your PC:
   ```bash
   pip install google-auth-oauthlib
   python get_token.py path/to/client_secret_xxx.json
   ```
   Sign in with the spare Gmail. On "Google hasn't verified this app" click
   **Advanced → Go to (app)**, then allow. It prints three lines:
   `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`.

Never commit the JSON or the token (`.gitignore` already excludes the JSON).

## 3. Deploy on Render (5 min)

1. Push this folder to a GitHub repo (private is fine).
2. Render → **New → Blueprint** → pick the repo. It reads `render.yaml`.
3. Fill in the env vars it asks for:
   - `MAIL_TO`: where alerts go (can be your main email)
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`
   - `KEYWORDS`: edit the example list
   - `RUN_KEY` is generated for you; copy it from the Environment tab.
4. Open `https://<your-service>.onrender.com/` and check it says
   "concours-alerts is up".
5. Open `https://<your-service>.onrender.com/check?key=<RUN_KEY>`. It shows
   how many concours Render could read and which ones match, without sending
   anything. **Do this before anything else**: emploi-public.ma refused
   connections from the cloud server I tested from (it cut the connection
   during the HTTPS handshake), so it may block Render's servers too. If
   `/check` shows "Could not read the site", see "If the site blocks Render"
   below.

## 4. Run it every day (free)

Render's free plan has no free cron job, and a free web service sleeps after
15 minutes idle. So a free scheduler wakes it:

1. Sign up at https://cron-job.org (free).
2. Create a job: URL `https://<your-service>.onrender.com/run?key=<RUN_KEY>`,
   every day at e.g. 08:00.
3. Add a second job 5 minutes later with the same URL. The first call may time
   out while the service wakes up; the second one is then sure to run. Running
   twice never sends duplicates.

Logs (what was read, matched, sent) are in Render → your service → **Logs**.

### Prefer a real Render cron job?

Render cron jobs cost about $0.00016 a minute, so a daily one-minute run is
well under $0.01 a month (needs a card on file). Create **New → Cron Job**,
same repo, build `pip install -r requirements.txt`, command `python alerts.py`,
schedule `0 7 * * *` (UTC, = 08:00 Morocco), same env vars. Then you don't need
`app.py` or cron-job.org.

## If the site blocks Render

Some Moroccan government sites only answer visitors from Morocco or from home
connections. If `/check` fails on Render, run `alerts.py` from a computer at
home instead (the Gmail API part works the same anywhere):

- **Windows:** Task Scheduler → Create Basic Task → Daily → program
  `python`, arguments `C:\path\to\alerts.py`, and set the env vars with
  `setx KEYWORDS "informatique,ingénieur"` etc. (or put them at the top of the
  script).
- **Linux/Mac:** `crontab -e` → `0 8 * * * cd /path && KEYWORDS=... python3 alerts.py`

The PC only needs to be on at that time; a missed day is caught up the next
day since it reads the latest pages.

## Settings reference

| Variable | Default | Meaning |
|---|---|---|
| `KEYWORDS` | (empty = everything) | Comma-separated words to look for |
| `EXCLUDE_KEYWORDS` | empty | Words that drop a concours |
| `MAIL_TO` | | Recipient |
| `LIST_URLS` | `https://www.emploi-public.ma/fr/concours-liste` | List page(s), comma-separated |
| `PAGES` | 3 | List pages read per run (`?page=N`) |
| `LINK_PATTERN` | `/concours(?!-liste)[^?#]*[/=-]\w` | Regex a concours link must match |
| `FEED_URL` | empty | An RSS/Atom feed to use instead of scraping |
| `SUBJECT_TAG` | `[Concours alert]` | Email subject prefix, also used for dedupe |
| `RUN_KEY` | | Secret for the `/run` URL |
