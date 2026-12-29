# Paper accounts dashboard

Return to the [README](../README.md).

One local page that shows both paper accounts side by side: the
[fixed portfolio](paper-trading.md) and the [dip + ETF mix](paper-mix.md). For each account
it shows only:

- total return since the close before its first open, against SPY's price return over the
  same days (Alpaca's paper accounts are not paid dividends, so SPY's are left out too);
- the equity curve against SPY, as return since that close;
- the current drawdown from the account's peak, against the backtest's worst drawdown and,
  for the mix, the stop-and-review line. The fixed portfolio's figure is in `dashboard.py`.
  The mix's come from `BACKTEST_WORST_DRAWDOWN` and `REVIEW_DRAWDOWN` in
  `intraday_research/paper_mix.py`, and a test checks that [paper-mix.md](paper-mix.md) states
  the same two figures;
- open positions with value, weight and unrealized P/L;
- fills from the last five sessions with a fill, one line per day, expandable to each order.

Below the two accounts, a **Ledger books** panel lists every book registered in the
[paper ledger](paper-ledger.md), how many are running, and for each its equity, return, return
at stress costs, drawdown and positions, with its pass rule one click away. It reads the
ledger's local files and makes no request. The last row is the X3 watch book
(`noise_band_x3_watch`, see [noise-band round 2](protocols/noise-band-round2.md#x3-watch-book--registered-27-october-2026)),
labelled "Failed development, watching", with SPY's return over the same sessions and the
number of skipped sessions.

`intraday_research/dashboard.py` only makes GET requests, to the paper host and to the data
host for SPY's daily closes. It reads the same key files as the runners (`.env` for the fixed
portfolio, `.env.paper-mix` for the mix) and never sends, changes or cancels an order. If one
account cannot be read, the page still shows the other and says what failed. When Alpaca
cannot be reached at all, for example during a dark wake on battery with no DNS, the card says
"Network unavailable" with the time of its last good read (kept in
`runs/dashboard/last-good.json`) instead of the raw error.

## Noise band tab

A second tab, **Noise band**, shows the
[noise-band study](protocols/noise-band.md). **Paper accounts** stays the default tab. The page
remembers the chosen tab in the browser, where the browser allows it.

- **Status.** It passed development and failed the held-out gates (June 2024 to December 2025,
  at stress costs), so it is not trading and has no paper account.
- **Costs.** The measured friction per side, from `config/noise_band_costs.json`.
- **Charts.** Return since the start of each window for N1 (SPY) and N2 (QQQ) at base costs,
  against SPY, for development and for the held-out window. A bar chart shows the held-out
  monthly alpha against SPY, which turns negative from March 2025.
- **Tables.** For each variant:
  - the held-out gates, each marked pass or fail with its number
  - annual return, Sharpe, max drawdown, alpha and alpha t for every cost scenario, held out
    and in development

The tab reads only local files and makes no request:

- `runs/noise-band/development.json`, `development-fixed.json` and `heldout.json`
- `config/noise_band.json` and `config/noise_band_costs.json`
- `runs/noise-band/series.json`, for the charts

`series.json` holds the daily returns behind the saved results. It is written by
`uv run python -m intraday_research.noise_band series`, which replays the registered code on
the same inputs. It refuses to write unless every replayed summary equals the saved one, and it
never reads or writes the held-out receipt. If a file is missing, the tab names it and the rest
of the page still builds. Without `series.json` only the charts are left out.

## Use

```sh
uv run python -m intraday_research.dashboard          # writes runs/dashboard/index.html
uv run python -m intraday_research.dashboard --open   # and opens it in the browser
```

The page is a single self-contained file with no external scripts, so it opens offline. It
reloads itself every 15 minutes while it is open. It lives under `runs/` because it holds
account data, which git ignores.

## Hourly refresh

A launchd agent, separate from the trading job, rebuilds the page every hour and at login.
It leaves `com.zk.paper-mix` and the monthly rebalance untouched.

```sh
cp runs/dashboard/com.zk.paper-dashboard.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.zk.paper-dashboard.plist
```

Each run first books the X3 watch book's completed sessions (market data only, no orders;
a failure is logged and the page is still built), then the page. Each build appends one
line to `runs/dashboard/build.log`. To stop it, run
`launchctl unload ~/Library/LaunchAgents/com.zk.paper-dashboard.plist`.

## Refresh button

Open **http://127.0.0.1:8777/** to get the page with a working **Refresh** button. It is
served by `intraday_research/dashboard_server.py`, a small local server (standard library
only, bound to 127.0.0.1). The page header shows when it was last refreshed. Refresh runs, in
order, with nothing taken from the request:

1. the paper ledger's catch-up, `paper_ledger run --catch-up`, which advances the books to the
   latest final close and checks the copy book, **but never makes a plan**, so a Refresh
   between 15:30 and 15:49 New York never makes the ledger's close plan;
2. the X3 watch book (`noise_band_watch run`);
3. the page build (`dashboard`).

The page reloads when they finish, and any step that failed is named.

**Refresh never trades.** The server never imports `paper_mix`, and none of its steps can
send an order; a test checks both. It answers only requests whose Host is 127.0.0.1 or
localhost on port 8777. A refresh also needs a same-host Origin and a random token that the
server puts in the page it serves, so another website cannot trigger one. One refresh runs at
a time. The hourly job, the ledger's own runs and a Refresh share one lock file
(`runs/dashboard/jobs.lock`), so they never write the books or the page at once; a Refresh
that finds the lock taken says so instead of waiting.

Opened as a file (`runs/dashboard/index.html`), the page still shows everything, but its
Refresh button only explains how to start the server.

To start the server at login and keep it running, install its launchd agent once:

```sh
cp runs/dashboard/com.zk.dashboard-server.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.zk.dashboard-server.plist
```

To start it now without the agent: `uv run python -m intraday_research.dashboard_server`.
To stop the agent: `launchctl unload ~/Library/LaunchAgents/com.zk.dashboard-server.plist`.
Its log is `runs/dashboard/server.log`.
