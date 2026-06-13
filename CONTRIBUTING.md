# Contributing

Contributions are welcome. Please follow these guidelines:

## Reporting Issues

- Use GitHub Issues
- Include your Python version and OS
- Paste the relevant log output from `journalctl -u sudan-car-bot -n 50`

## Pull Requests

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Commit with clear messages: `git commit -m "feat: add X"`
4. Push and open a PR against `main`

## Code Style

- Follow existing patterns in each module
- No hardcoded secrets — use `.env`
- All user-facing strings in Arabic
- Log messages in English (for international debugging)

## Adding a New Data Source

1. Create `your_source_scraper.py` with at minimum:
   - `search_by_chassis(vin: str) -> List[Dict]`
   - `search_by_plate(plate: str) -> List[Dict]`
2. Import and integrate in `bot_enhanced.py` inside `search_all()`
3. Add a formatter function `_fmt_yoursource(i, doc)`
4. Add the source block in `format_results()`
