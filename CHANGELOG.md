# Changelog

All notable changes to Sudan Car Finder Bot are documented here.

## [1.0.2] — 2026-06-14

### Added
- **Supabase source** — مفقود/موجود app integration (~130,000 records)
- Local SQLite database for instant offline search
- Incremental sync every 10 minutes (no full re-download)
- Sudanese plate normalization (Arabic letters + Arabic-Indic digits)
- Chassis field parsing — strips `-PersonName` suffix from Supabase records
- Plate field parsing — strips `-person-age` suffix from Supabase records
- `/stats` command showing live database counts
- Both phone numbers shown in results (owner + finder)
- Report date shown in all results
- Facebook search wrapped in 15s timeout (prevents bot freezing)
- Increased Telegram polling timeouts (30s) to handle slow connections
- 1621 Security Group branding throughout

### Changed
- Source label: `sudancarsfinder.vercel.app` → `محرك بحث السودان`
- Removed example text from search prompts
- Simplified no-results message
- Searching message now shows `Supabase` instead of `مفقود/موجود`

### Fixed
- Bot freeze caused by Facebook scraper blocking the async event loop
- Supabase records storing NULL for vin/plate due to wrong field parsing
- Plate search failing due to unnormalized Arabic plate formats

## [1.0.0] — 2026-06-01

### Added
- Initial release
- Firebase search (محرك بحث السودان)
- Facebook group scraper
- Telegram bot with conversation flow
- systemd service configuration
