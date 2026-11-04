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
- Create Account requires the customer's email and a 12–128 character password. The password is stored as a salted PBKDF2-SHA256 hash with 600,000 iterations. The server sends a six-digit email code and stores a pending registration; no active account or session exists at this stage.
- The code expires in 10 minutes, allows five incorrect attempts, and is tied to this browser's HttpOnly registration cookie. Resend has a 60-second cooldown, invalidates the previous code and is limited to five emails per hour per email address. Only an HMAC digest of the code is stored.
- A correct code atomically creates the account, marks its email verified and opens a 24-hour HttpOnly session. Replay of the code fails. Public DOT data does not prove ownership of a carrier; it does not grant administrative privileges.
- Accounts are persisted to `.gas-data/gas.sqlite3` on the computer running the server. This data is ignored by Git and is not served over HTTP. It is independent of the existing Polsia database.
- Existing email-only records from the earlier preview stay inactive. Completing email-code verification is required before one can receive a password and session. Existing active accounts cannot be claimed through the registration form. The shared returning-user sign-in is available at /sign-in/. Password reset and carrier dashboard features remain separate work.

## Configure verification emails

The selected Gmail sender is `boltandbeamconnect@gmail.com`. To configure it, enable Google 2-Step Verification and create a dedicated App Password in your Google Account. Then run:

```bash
git pull
python configure_email.py --gmail
python server.py
```

The Gmail setup preselects `smtp.gmail.com`, port `587` (STARTTLS), and the sender/username above. Enter only the 16-character App Password in the hidden Termux prompt. Spaces in the displayed App Password are removed automatically. Do not enter your regular Google password or share the App Password in chat. Delivery is not active until this local configuration is completed and tested.

Google instructions: https://support.google.com/accounts/answer/185833

For another existing email service, use its SMTP settings and verified sender:

```bash
python configure_email.py
python server.py
```

The setup prompts locally for the SMTP host, port, username, verified sender email and hidden SMTP/app password. It saves settings with file mode 0600 under the ignored `.gas-data/` directory. Never put these credentials in Git or chat. SMTP port 587 uses STARTTLS; port 465 uses implicit TLS. The setup itself does not send an email.

Alternatively set `GAS_SMTP_HOST`, `GAS_SMTP_PORT`, `GAS_SMTP_USER`, `GAS_SMTP_PASSWORD` and `GAS_EMAIL_FROM` in the server environment. Environment values override local settings. Without working sender configuration, registration reports an error and does not claim that a code was sent or activate an account. No codes are printed to the terminal or returned by the API.

The existing Polsia site's email proxy requires private Polsia configuration that is not supplied in this independent repository. It is not silently reused here. Real email delivery must be checked after the sender is configured.

Internet access is required for the lookup, external video and fonts. Lookup outages and missing records show errors; no sample carrier records or fake successful account messages are used.

## Deployment configuration

This is a local preview backend. Before production deployment, configure durable storage, account recovery and the sender; run behind a production HTTPS server and set `GAS_PUBLIC_ORIGIN` to the exact HTTPS website origin. This also enables Secure cookies. `GAS_DATABASE_PATH` can select the persistent SQLite location. The default bind address is loopback. Keep the database and `auth.key` private and back them up together.

## Common sign-in and portal navigation

- Website header and footer Sign in links open `/sign-in/` for both carriers and admins.
- Verified accounts sign in with email and password through `/api/auth/login`. The server reads the stored role and returns `/admin/` or `/carrier/`; browser-submitted role fields are ignored.
- Account roles default to `carrier`, including existing local accounts. The Gmail sender is not automatically made an admin. Original Polsia admin credentials/database are not imported.
- To set up admin access, stop the server and run `python manage_admin.py`. It offers the selected Gmail address as a default. If the email already has a verified local account/password, it promotes that account. Otherwise it creates a dedicated admin identity: choose and confirm a new admin LOGIN password, then enter the six-digit code sent to that email. Carrier registration and a DOT number are not required. The sender configuration must already work. This local owner command invalidates old sessions; restart `python server.py` and sign in with the account password. The admin login password is separate from the Gmail SMTP App Password.
- `/admin/` and `/carrier/` are protected on the server. `/api/auth/me` checks the persisted session and current role. Sign out invalidates the server session and clears its cookie.
- The admin portal adapts the supplied PillNav to native HTML/CSS/JavaScript so the existing Termux/Python runtime remains usable. It has the requested truck logo and four sections: **Gross Freight**, **Service Inquiries**, **Payments**, **Admin Controls**.
- The menu uses the site's blue `#2f63ff`, dark/white pill containers, rising hover circles, label movement, logo rotation, mobile dropdown, active section highlighting and reduced-motion handling.
- These sections are navigation shells only. No admin metrics, charts, tables, old module actions or carrier dashboard widgets have been integrated. Their design/behavior awaits the next prompt.

## Checks

```bash
python -m unittest discover -s tests -v
```

These tests exercise the real HTTP handlers and database with a mocked lookup and mailbox, including password hashing, activation gates, incorrect/expired/replayed codes, resend, delivery failure, sessions, legacy migration, data filtering and lookup failures. They do not create live accounts or send real emails. Live Google Script and SMTP delivery still need checks on the device/network running the preview.
