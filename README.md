# TrendPress — automatic trending-news blog with Adsterra ads and Threads promotion

Every day:

1. **Finds trends** – reads the public Google Trends "trending now" feed for the countries in `config.yaml`.
2. **Writes articles** – Claude writes them in your Claude project, with sources, a FAQ and key takeaways. No API key is needed. See [WRITING.md](WRITING.md).
3. **Publishes the blog** – builds a fast static site (homepage, article pages, About/Privacy/Contact, sitemap, RSS) and deploys it free on **GitHub Pages**. Your **Adsterra** ad codes are injected into fixed ad slots.
4. **Promotes on Threads** – posts a short hook for each new article using the **official Threads API**, with the article link added as a reply (or attached, if you prefer).

5. **Prepares LinkedIn, Pinterest and Quora posts** – see [SOCIAL-GUIDE.md](SOCIAL-GUIDE.md).

Everything runs in the cloud. Your computer does not need to be on.

---

## What you need (one-time, about 30–45 minutes)

| Thing | Where to get it | Cost |
|---|---|---|
| GitHub account | github.com | Free |
| Adsterra publisher account + ad codes | publishers.adsterra.com | Free (they pay you) |
| Threads account + Meta developer app | developers.facebook.com | Free |

## Step 1 — Put the code on GitHub

1. Create a **new public repository** (GitHub Pages is free for public repos), e.g. `trendpress`.
2. Upload all the files from this folder (or `git push` them) to the `main` branch.
3. Repo **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. Repo **Settings → Actions → General → Workflow permissions → Read and write permissions** → Save.

This blog lives at `https://trendpress-daily.github.io`. (In a repository with any other name, the address is `https://<your-username>.github.io/<repo-name>/`, which Adsterra does not accept.)
Edit `config.yaml` → `site:` (name, tagline, `base_url`, contact link).

> **Custom domain (recommended for ad income):** buy a domain, add it under Settings → Pages → Custom domain,
> then set a repository **variable** `SITE_BASE_URL` = `https://yourdomain.com` (Settings → Secrets and variables → Actions → Variables).

## Step 2 — Nothing to do

Articles are written in your Claude project, so there is no AI key to buy or set up.

## Step 3 — Adsterra ad codes

1. Sign up at Adsterra as a **Publisher** and add your website URL from Step 1. Wait for approval.
2. Create ad units. Good starting set:
   - **Social Bar** (best earner for mobile traffic from Threads)
   - **Native Banner**
   - **Banner 300x250** (in-article), **728x90** (desktop top), **320x50** (mobile top)
   - Popunder is optional. It earns a lot but annoys readers; try the others first.
3. For each unit, save the code Adsterra gives you in a file in the `ads` folder, named after its slot in `config.yaml` (for example `ads/native.html`). Saving it as a **repository secret** also works:

| Secret name | Ad unit | Where it appears |
|---|---|---|
| `ADSTERRA_BODY_END` | Social Bar | Bottom of every page |
| `ADSTERRA_NATIVE` | Native Banner | Under each article, and in the homepage list |
| `ADSTERRA_IN_ARTICLE` | Banner 300x250 | In the middle of each article |
| `ADSTERRA_BANNER_TOP` | Banner 728x90 | Top of page on desktop |
| `ADSTERRA_BANNER_MOBILE` | Banner 320x50 | Top of page on phones |
| `ADSTERRA_SIDEBAR` | Banner 160x600 or 300x250 | Right sidebar on desktop |
| `ADSTERRA_HEAD` | Popunder (optional) | Inside `<head>` |

Any slot without a secret is simply left out. Changing ads later = update the secret, then run **Actions → Build and deploy site → Run workflow**.

## Step 4 — Threads API token

1. Go to **developers.facebook.com → My Apps → Create App** → choose the **"Access the Threads API"** use case.
2. In the app's Threads use case, enable permissions **`threads_basic`** and **`threads_content_publish`**.
3. Under **App roles → Roles**, add your Threads account as a **Threads Tester**, then accept the invite in the Threads app (Settings → Account → Website permissions → Invites).
4. Open **Graph API Explorer** (or the "User Token Generator" in the Threads use case settings), select your app, pick the Threads API, and generate a token for your account.
5. Exchange it for a **long-lived (60 day) token**:
   ```
   https://graph.threads.net/access_token?grant_type=th_exchange_token&client_secret=<APP_SECRET>&access_token=<SHORT_TOKEN>
   ```
6. Save repository secrets:
   - `THREADS_ACCESS_TOKEN` = the long-lived token
   - `THREADS_USER_ID` = optional; leave unset to use `me`

**Keeping the token alive:** the *Refresh Threads token* workflow runs twice a month. For it to save the new token automatically, create a fine-grained GitHub token (github.com → Settings → Developer settings → Fine-grained tokens) with access to this repo and **Secrets: Read and write**, and save it as the secret `GH_PAT`. Without `GH_PAT`, repeat step 5 roughly every 50 days.

## Step 5 — First run

The day's trends are collected at about 2:23 PM Pakistan time (`.github/workflows/trends.yml`). Claude writes the articles later that afternoon. Adding them starts **Publish new articles**, which updates the site and social posts.

---

## Settings (`config.yaml`)

- `trends.geos` – countries to follow, e.g. `["US", "GB"]`. US/UK/Canada/Australia visitors earn the most from ads.
- `trends.posts_per_day` – articles per run (default 2).
- `writer.*` – only used by the optional paid route, `python -m autoblog.cli generate` with your own Anthropic API key. `min_words` always applies.
- `threads.link_mode` – `reply` (link in a reply under the post, usually better reach) or `attach`.
- `threads.delay_between_posts` – seconds between Threads posts (default 90).

## Costs (rough)

- GitHub Actions + Pages: free for public repos.
- Writing: no extra charge. It uses part of your Claude plan's usage limit each day.

## Staying safe with Threads and ad networks

- This uses only the **official Threads API** from your own account. No scraping, no fake accounts.
- Keep it to a few posts a day (Meta's hard limit is 250/day, but posting near it looks spammy).
- Reply to comments yourself sometimes — real engagement is what grows a Threads account.
- Articles are original, cite their sources, and skip adult topics or topics without reliable coverage. Thin copy-paste content gets sites rejected by ad networks and ignored by Google, so don't turn those rules off.
- Read a few articles each week. AI can still make mistakes; fix or delete any post by editing/removing its file in `content/posts/` (the site redeploys on every push).

## Run locally (optional)

```bash
pip install -r requirements.txt
python -m autoblog.cli trends
python -m autoblog.cli build --base-url http://localhost:8000
python -m http.server -d _site 8000          # open http://localhost:8000
python -m autoblog.cli promote --dry-run     # see what would go to Threads
python -m pytest -q tests                    # offline tests
```

## Project layout

```
autoblog/trends.py    Google Trends feed reader and topic picker
autoblog/writer.py    Claude article writer (research, sources, Threads hook)
autoblog/site.py      static site builder + Adsterra slot injection
autoblog/images.py    1200x630 title card per post (link preview image)
autoblog/threads.py   official Threads API client
autoblog/cli.py       generate / build / promote / refresh-threads-token
templates/ static/ pages/   look and feel, About/Privacy/Contact
content/posts/        the articles (one Markdown file each)
data/state.json       what's been written and posted (prevents duplicates)
.github/workflows/    trends, publish, deploy, LinkedIn, token refresh
```
