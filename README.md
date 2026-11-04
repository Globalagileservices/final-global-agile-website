# Final Global Agile Services Website

Standalone frontend with a carrier lookup and registration backend. No npm setup is required.

## Run in Termux

```bash
pkg install python git -y
cd ~/final-global-agile-website
git pull
python server.py
```

Open http://127.0.0.1:8080. Stop the previous server with Ctrl+C first. Use `python server.py` instead of `python -m http.server`; the static server cannot run the lookup or account APIs.

## Registration flow

- Get Dispatched opens the staggered menu. Start carrier verification opens `/verification/` directly.
- Company name and DOT are entered first. The backend calls the **same owner's Google Apps Script** as the original website, with only `?dot=...`. It does not send company name or email to Google.
- Only DOT, MC and address are displayed as lookup results. The returned legal business name and DOT populate the account form. Source phone, owner and email data are never sent to the browser.
- Create Account requires the customer's email. The server saves a new independent account from the stored lookup record, not client-provided business fields. A short-lived HttpOnly cookie binds this step to the lookup. Duplicate submissions from that browser are idempotent; another browser cannot claim an existing account by entering its email.
- Accounts are persisted to `.gas-data/gas.sqlite3` on the computer running the server. This data is ignored by Git and is not served over HTTP. It is independent of the existing Polsia database.
- This step creates an account record with **email unverified**. It does not sign the customer in, prove that they own the carrier, or send an email. Email confirmation, passwordless sign-in and dashboards are subsequent work. No verified identity or privileged access is granted from a public DOT lookup.

Internet access is required for the lookup, external video and fonts. Lookup outages and missing records show errors; no sample carrier records or fake successful account messages are used.

## Deployment configuration

This is a local preview backend. Do not expose the local database/server as a production authentication service. Before deployment, configure durable storage and email confirmation/sign-in, serve behind HTTPS, and set `GAS_PUBLIC_ORIGIN` to the exact HTTPS website origin. This also enables Secure cookies. `GAS_DATABASE_PATH` can select the persistent SQLite location. The default bind address is loopback.

## Checks

```bash
python -m unittest discover -s tests -v
```

These tests exercise the real HTTP handlers and database against a mocked upstream, including data filtering, invalid inputs, expiry, cross-origin requests, duplicate accounts and lookup failures. They do not create live accounts or send emails. Live Google Script availability still needs a check on the device/network running the preview.
