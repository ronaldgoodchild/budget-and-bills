# Changelog

Reconstructed from the original development history (July 2026).

## [Unreleased]
- **Security:** password login. Needed whenever the app is reachable from other devices, optional on your own PC. **After updating a Docker or LAN copy, open it and choose a password.** Calendar subscriptions need the new link from Settings
- **Security:** transaction descriptions, bill names, categories and other text are now shown as plain text; HTML in an imported bank file could run code in the browser before
- **Security:** changes sent by another website open in the same browser (CSRF) are refused
- Public release built from the demo copy: fictional sample data generator, no personal data
- Third-party brand logos removed from the repo (favicons are still fetched by domain)
- Docker Compose now binds to `127.0.0.1` only; `requirements.txt` lists Flask

## [1.0] - 2026-07-31
- CSV import, recurring detection, bills, auto-reconcile, calendar, dashboard, budgets, what-if, debts, reports, bill trends
- Notifications (SMS gateway, email, ntfy), calendar export, backup, PWA install, LAN mode, Docker

## [0.x] - 2026-07-30
- First working version: import, bills, calendar
