# TV Subscription Auto-Updater

Automatically refreshes and validates standalone TV-direct VOD sources and China-direct IPTV mirrors daily via GitHub Actions, distributed through jsDelivr CDN (`gcore.jsdelivr.net`) for direct access without a PC or proxy.

## Subscription Endpoints (via `gcore.jsdelivr.net`)

Replace `<OWNER>/<REPO>` with your GitHub repository path:

- **Selene TV (TV-direct standalone, recommended)**:
  `https://gcore.jsdelivr.net/gh/<OWNER>/<REPO>@main/sub-direct.txt`
- **Full Fast VOD List**:
  `https://gcore.jsdelivr.net/gh/<OWNER>/<REPO>@main/sub.txt`
- **TVBox JSON**:
  `https://gcore.jsdelivr.net/gh/<OWNER>/<REPO>@main/tvbox.json`

## How It Works

1. Runs daily at `04:00` Beijing Time (`20:00 UTC`) via [`.github/workflows/update.yml`](.github/workflows/update.yml) (also triggerable manually via **Actions → Update TV Subscriptions → Run workflow**).
2. Fetches upstream VOD list, verifies every site's search API returns valid JSON with results (automatically dropping dead or search-disabled sites), verifies IPTV M3U mirrors, and preserves previous files if a widespread CI network error occurs.
3. Commits updated `sub-direct.txt`, `sub.txt`, `tvbox.json`, and [`status.md`](status.md), then purges the jsDelivr CDN cache immediately.
