<div align="center">

# 🚗 Sudan Car Finder Bot

**AI-powered Telegram bot for locating stolen and missing vehicles in Sudan**

[![Telegram](https://img.shields.io/badge/Telegram-Start%20Searching-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)](https://t.me/SudaCarsBot)

[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![Telegram Bot API](https://img.shields.io/badge/Telegram%20Bot%20API-20.6-26A5E4?style=flat-square&logo=telegram)](https://python-telegram-bot.org)
[![Version](https://img.shields.io/badge/Version-1.0.2-orange?style=flat-square)](CHANGELOG.md)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)
[![Powered by 1621](https://img.shields.io/badge/Powered%20by-1621%20Security%20Group-cc0000?style=flat-square)](https://github.com/1621)

-----

*Built to help Sudanese families locate stolen and missing vehicles during the ongoing conflict.*

</div>

-----

## Overview

Sudan Car Finder Bot searches **three independent data sources simultaneously** to give users the best possible chance of locating a missing vehicle. A single query by chassis number or plate number returns results from across the entire ecosystem of Sudan vehicle tracking platforms.

The bot was built and is maintained by **1621 Security Group**.

-----

## Data Sources

|Source                      |Type                 |Records  |Update Frequency|
|----------------------------|---------------------|---------|----------------|
|🌐 **محرك بحث السودان**      |Firebase Firestore   |Live     |Real-time       |
|📘 **Facebook Group Scraper**|Web scraping         |Live     |On-demand       |
|📱 **مفقود/موجود App**       |Supabase (local sync)|~130,000+|Every 10 minutes|

-----

## Features

- 🔍 **Dual search** — search by chassis number (last 6 digits) or plate number simultaneously
- 🌐 **Multi-source** — queries 3 independent databases in a single request
- 📱 **130,000+ records** from the مفقود/موجود app, synced locally every 10 minutes
- 🔄 **Always fresh** — incremental Supabase sync runs in the background automatically
- 🇸🇩 **Arabic-first** — full Arabic UI, handles Arabic-Indic numerals and Sudanese plate formats
- 📞 **Contact info** — shows both the vehicle owner’s number and the finder’s number where available
- 📅 **Timestamps** — every result includes the report date
- ⚡ **Fast** — Supabase results are served from a local SQLite database (no network call)
- 🛡️ **Resilient** — Facebook timeouts never block the bot; all sources fail gracefully

-----

## Project Structure

```
sudan_car_bot/
│
├── bot_enhanced.py        # Main Telegram bot — handlers, UI, search orchestration
├── scraper.py             # Source 1: Firebase / محرك بحث السودان
├── fb_scraper.py          # Source 2: Facebook group scraper
├── supabase_scraper.py    # Source 3: Supabase sync + local SQLite search
│
├── sudan-car-bot.service  # systemd service unit
├── requirements.txt       # Python dependencies
├── .env.example           # Environment variable template
└── .gitignore
```

-----

## Quick Start

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/sudan-car-bot.git
cd sudan-car-bot
```

### 2. Create virtual environment and install dependencies

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
nano .env
```

Fill in your `TELEGRAM_BOT_TOKEN` (get one from [@BotFather](https://t.me/BotFather)).

### 4. Run the bot

```bash
python bot_enhanced.py
```

On first run, the bot will automatically:

- Start the Telegram polling loop (ready to respond immediately)
- Begin a full sync of ~130,000 records from the Supabase database in the background
- Create `sudan_cars.db` locally
- Switch to incremental sync (every 10 min) once the initial sync completes

-----

## How Search Works

```
User inputs chassis (last 6 digits) + plate number
              │
    ┌─────────┼──────────────┐
    ▼         ▼              ▼
Firebase   Facebook      Supabase
(live)     (scraper)    (local DB)
    │         │              │
    └─────────┴──────────────┘
              │
         Merged results
         displayed in bot
```

### Plate Normalization

The bot handles all Sudanese plate formats, including Arabic-Indic numerals and Arabic state letters:

|Input       |Normalized |
|------------|-----------|
|`خ١٠ ٤١٤١٠` |`KH1041410`|
|`٥ 124673 خ`|`KH5124673`|
|`KH10 41410`|`KH1041410`|

-----

## Resetting the Local Database

If you need to re-sync all Supabase records from scratch:

```bash
sudo systemctl stop sudan-car-bot
rm sudan_cars.db
sudo systemctl start sudan-car-bot
```

The full sync will restart automatically on the next launch.

-----

## Bot Commands

|Command  |Description                                |
|---------|-------------------------------------------|
|`/start` |Start the bot and begin a search           |
|`/help`  |Show usage instructions                    |
|`/stats` |Show database statistics and last sync time|
|`/cancel`|Cancel current search                      |

-----

## License

MIT License — see <LICENSE> for details.

-----

<div align="center">

**Built with ❤️ for Sudan**

[![Telegram](https://img.shields.io/badge/Telegram-Start%20Searching-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)](https://t.me/SudaCarsBot)

*Powered by [1621 Security Group](https://github.com/1621)*

</div>