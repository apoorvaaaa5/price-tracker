# Price Tracker (Amazon.in & Flipkart -> Telegram)

A lightweight, 24/7 price tracker for **Amazon.in** and **Flipkart**. Tracks shortlisted product URLs and optional keyword/spec discovery queries, sending instant **Telegram** alerts with a **Buy Now** button—even while your laptop is asleep.

## Features
- **Watchlist + Optional Discovery**: Track exact product links at any price, plus configurable search discovery in `config.yaml`.
- **Smart Alert Rules**:
  - **Target Price**: Alerts when listed price or effective price drops at or below your target.
  - **Bank & Coupon Offers**: Parses instant bank/coupon discounts to calculate effective checkout price.
  - **Flash-Drop Detection**: Tracks rolling price history in `data/state.json` to catch sudden 1-day dips (`>= 5%` or `>= ₹3,000`), highlighted with a `FLASH SALE DROP` banner.
  - **Sweet-Spot Tag & Back-in-Stock**: Highlights deals under your sweet-spot threshold and alerts when out-of-stock items return.
  - **Health & Daily Digest**: Warns if requests are blocked and sends a daily 9 AM IST summary.
- **Flexible Store Split (`--stores`)**:
  - Run JS-heavy stores (`--stores flipkart`) on **GitHub Actions** via Playwright.
  - Run `--stores amazon` on a residential IP (**Termux** on Android or a Raspberry Pi) to avoid datacenter IP blocks.

## Project Checklist

### Implemented
- [x] Multi-store watchlist & configurable discovery in `config.yaml`
- [x] Multi-store parsers (Playwright + lightweight `html.parser` fallback)
- [x] Bank offer & coupon effective-price calculation
- [x] Flash-drop, new-low, sweet-spot, and back-in-stock Telegram alerts with cooldown
- [x] Block health warning & daily 9 AM IST digest
- [x] `--stores` split for GitHub Actions + Termux (`amazon`)
- [x] `start_termux.sh` loop with optional Healthchecks.io dead-man's switch
- [x] Unit test suite (`21/21` passing)

### Optional / Future
- [ ] External price-tracker extension/app (e.g., Keepa / Buyhatke) as an independent backup
- [ ] Per-item custom thresholds for premium items
- [ ] Raspberry Pi Zero 2 W migration if moving off Termux

---

## Setup

### 1. Telegram Bot
1. Message [@BotFather](https://t.me/BotFather) -> `/newbot` -> copy your **Bot Token**.
2. Open your new bot and tap **Start** (or send `hi`).
3. Open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` and copy `"chat":{"id": ...}` as your **Chat ID**.

### 2. GitHub Actions (`flipkart`)
1. Push this repo to GitHub (`git@github.com:apoorvaaaa5/price-tracker.git`).
2. Add repository secrets in **Settings -> Secrets and variables -> Actions**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. Under **Settings -> Actions -> General -> Workflow permissions**, enable **Read and write permissions**.
4. *(Optional)* Trigger `.github/workflows/track.yml` reliably via `workflow_dispatch` using an external cron (e.g., `cron-job.org`).

### 3. Termux on Android (`amazon`)
1. Install **Termux** from F-Droid or [GitHub Releases](https://github.com/termux/termux-app/releases).
2. Set up the repo and lightweight dependencies:
   ```bash
   pkg update && pkg install -y git python curl
   git clone https://github.com/apoorvaaaa5/price-tracker.git
   cd price-tracker
   python -m venv .venv
   .venv/bin/pip install requests beautifulsoup4 pyyaml
   ```
3. Create `.env` with `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and optional `HEALTHCHECK_URL` (e.g., from [healthchecks.io](https://healthchecks.io) with Telegram notifications enabled).
4. Enable unrestricted background battery, acquire Termux wake lock, lock Termux in Recents, and run:
   ```bash
   ./start_termux.sh
   ```

## Local Testing
```bash
cd /home/apoorva/Workspace/price-tracker

# Dry-run without sending Telegram messages
.venv/bin/python main.py --dry-run --state /tmp/test_state.json

# Run unit tests
.venv/bin/python -m unittest discover -s tests -v
```
