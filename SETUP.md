# Setup guide

Only `README.md` shows on your profile. The cards it displays are SVG files in `assets/`, stored in the repo
itself, so they load instantly with no outside services. One workflow redraws them with your real data.

## 1. Push it

The repo must be **public** and named exactly `KhushiChandak04`, the same as your username.

```bash
git clone https://github.com/KhushiChandak04/KhushiChandak04.git
cd KhushiChandak04
# copy everything from the zip into this folder, including the hidden .github folder
git add .
git commit -m "feat: barbie dreamhouse profile"
git push origin main
```

Your old README is kept at `old-version/README.old.md`. If your default branch is `master`, run `git branch -M main` first.
The first push already shows starter cards, so nothing looks broken.

## 2. Let the workflow write to your repo

Repo **Settings > Actions > General > Workflow permissions**: pick **Read and write permissions**, then Save.

## 3. Run it once

Repo **Actions** tab > **Refresh profile** > **Run workflow**. In about a minute your real commits, streaks, trophies,
contribution graph, projects and recent repos replace the starter numbers. After that it refreshes itself every 30 minutes.
Hard refresh your profile (Ctrl+Shift+R) to see it.

## Spotify (optional, one-time)

1. Create an app at https://developer.spotify.com/dashboard.
2. Add the Redirect URI `http://127.0.0.1:8888/callback` (exactly that).
3. On your computer run `python scripts/get_spotify_token.py`, approve in the browser, copy the refresh token.
4. Repo **Settings > Secrets and variables > Actions**, add three secrets:
   `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `SPOTIFY_REFRESH_TOKEN`.
5. Run **Refresh profile** again.

Without them the card says "Not connected yet" and nothing else is affected.

## Private contributions (optional)

Create a personal access token with the `read:user` scope and save it as the secret `PROFILE_TOKEN`.
Commit and contribution counts then include private work.

## Make it yours

Edit `config.json` (projects, wins, links, LeetCode username). Push, and the workflow redraws everything.
Set a project's `repo` field to get live stars and update dates on its card.

## If something looks wrong

| Problem | Fix |
|---|---|
| Workflow fails with 403 or "permission denied" | Redo step 2, Read and write permissions. |
| Numbers still show starter values | Run **Refresh profile** once from the Actions tab. |
| Spotify says "Not connected yet" | Add the three secrets, rerun the workflow. |
| Spotify says "Taking a quick break" | Spotify hiccup. The next run fixes it. |
| Counts look low | Add `PROFILE_TOKEN`. GitHub hides private work from the default token. |
| Email says scheduled workflows were disabled | GitHub pauses schedules after 60 days of repo inactivity. Re-enable in the Actions tab. |
| Edited a WINS, PROJECTS or RECENT block in README | The workflow rewrites those. Edit `config.json` instead. |

A failed run never breaks your profile. Every card keeps its last good version until a run succeeds.
The bot adds a commit whenever a card changes (the Spotify card changes with each song). Those commits do not
count as your contributions, and you can slow the schedule by editing the cron line in `.github/workflows/refresh.yml`.
