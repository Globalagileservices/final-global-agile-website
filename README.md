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

## Homepage scroll workflow

The original forklift/container/truck sequence and its nine animated services are preserved. After that hero scrolls out, the repeated nine-service grid is replaced by the approved eight-step workflow: broker negotiation, carrier approval, booking/Rate Con, pickup/BOL, delivery/POD, factoring route, carrier payment, and the separate GAS dispatch-fee invoice.

Normal vertical page scrolling moves the cards from left to right; scrolling upward reverses them. The workflow panel stays pinned through its finite card sequence, then scrolls away into the existing fees and remaining page sections. There are no Previous/Next buttons, horizontal drag handlers, nested scroll panels or automatic scroll resets. The existing Services links still target `#services`.

Styles and behavior are isolated in `assets/workflow.css` and `assets/workflow.js`, both served by `server.py`. No additional packages are required to preview the website.

## Registration flow

- Get Dispatched opens the staggered menu. Start carrier verification opens `/verification/` directly.
- Company name and DOT are entered first. The backend calls the **same owner's Google Apps Script** as the original website, with only `?dot=...`. It does not send company name or email to Google.
- Only DOT, MC and address are displayed as public signup lookup results. The returned legal business name and DOT populate the account form. Source phone, owner and email data are not sent to the public signup browser. Authorized admin verification may separately show source contact and authority-status fields.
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
- The admin portal adapts the supplied PillNav to native HTML/CSS/JavaScript so the existing Termux/Python runtime remains usable. It has the requested truck logo and four sections: **Gross Freight**, **Carrier Service Inquiry**, **Payments**, **Admin Controls**.
- The menu uses the site's blue `#2f63ff`, dark/white pill containers, rising hover circles, label movement, logo rotation, mobile dropdown, active section highlighting and reduced-motion handling.
- Gross Freight shows exactly three metrics: **Dispatch Revenue**, **Active Loads**, **Completed Loads**. Revenue is the sum of each load's rounded 5% dispatch fee, not collected payments. Active and completed loads open a carrier list, then that carrier's loads, then the selected load's documents. Record/edit loads, advance recorded → in transit → delivered → completed, and upload private Rate Confirmation, BOL or POD documents there. Completion requires a POD attached to that exact load. There is no separate Documents section.
- Carrier Service Inquiry has **Carrier Verification**, **Shortlist**, **Lead CRM**. Add up to 100 verification rows, verify/reverify with the same DOT-only Google Script, read results/notes, delete selected records or clean failed lookups. Shortlist contains only carriers with active DOT and authority statuses. CRM merges new local registrations, verification contacts and service inquiries, with search, status filters, notes, follow-up flags, pagination and filtered CSV export.
- Payments contains invoices and payment-attempt records. Invoice creation follows carrier selection → invoice number/amount → review → unpaid invoice. Registered carriers and separate saved billing contacts are supported. Invoice numbers are unique after normalization; only unpaid invoices can be edited. **Stripe is not connected. TriGo Flex details are pending.** No charge, checkout or simulated successful payment is created.
- Admin Controls contains customer review/ban/unban, employee/sub-admin invitations and access, module enable/disable, role/account permission overrides, and the service-request inbox with status history, private notes, notification retry and email replies. Full admins alone manage staff, customer restrictions and policies. Staff receive only explicit permissions; an allow policy grants read access, while write/export still need their own grants. Revoked, inactive and banned sessions stop working.
- The site's Service Inquiry buttons now open `/request-service/`. Submissions are saved locally and appear in Admin Controls → Service Requests and Lead CRM. The existing SMTP configuration handles staff invitations, business inquiry notices and replies. An SMTP failure does not discard a submitted inquiry. Optional `GAS_NOTIFICATION_EMAIL` overrides the business notification recipient; the default is the selected Gmail address above.
- Restarting `python server.py` creates the new tables automatically while preserving existing local accounts, email configuration and sessions. No database reset or repeated admin setup is needed. Original Polsia records are not imported. The original source remains preserved in `docs/admin-reuse-inventory.md`; the current port and its boundaries are documented in `docs/admin-implementation.md`.

## Checks

```bash
python -m unittest discover -s tests -v
```

When Node.js is available, run the dependency-free animation checks:

```bash
node tests/hero-scroll.cjs
node tests/workflow-scroll.cjs
```

These tests exercise the real HTTP handlers and database with a mocked lookup and mailbox: signup, password hashing, email codes, sessions and migration, plus load/POD ownership, private downloads, revenue rounding, verification/shortlist, CRM exports, invoice validation, disconnected payments, staff invitation replay/expiry, permission policies, bans and inquiry workflows. They do not create live accounts or send real emails. Live Google Script and SMTP delivery still need checks on the device/network running the preview.


### Invoice policy acceptance receipts

Public invoice lookup returns an opaque 15-minute session, not the checkout URL. The Pay Invoice action requires explicit checkbox consent and saves it through `/api/invoices/accept-policy` before redirecting to GoFlex. Changes to the invoice or policy require a fresh lookup. Retrying the same session does not duplicate the acceptance.

Admin → Payments → invoice details → **View acceptance records / PDF** lists receipts and downloads an authenticated PDF. Each receipt includes “Accepted via checkbox”, the invoice number, a content-based policy version, server UTC timestamp, unique acceptance ID, policy hash and archived policy text. Cardholder first and last names are required before checkbox consent. Names are self-declared; initials are generated by the server from the first letter of each entered name. No cardholder verification, handwritten signature or customer account is created. Records do not verify identity or confirm payment. PDFs are generated from stored snapshots, using Python’s standard library.

Records are in `invoice_acceptances` in the configured SQLite database (`.gas-data/gas.sqlite3` by default, or `GAS_DATABASE_PATH`). Back up and retain that database on persistent storage; restarting preserves records, but losing or resetting the database loses them. No historical acceptance is invented for earlier checkouts.

Acceptance receipts now store the request IP, including IPv4 or IPv6, without attempting to identify the person. Admin invoice acceptance history has **Download latest acceptance PDF**: it uses the newest acceptance timestamp and includes each distinct recorded IP once, numbered in first-seen order. Individual historical PDFs retain their own timestamp and IP. Old records with no captured IP show “Not recorded”; no historical IP is invented.

Direct requests use the socket peer IP and ignore visitor-supplied IP fields/headers. Behind a proxy, explicitly configure `GAS_TRUSTED_PROXY_CIDRS` with the actual proxy networks and `GAS_CLIENT_IP_HEADER` as `X-Forwarded-For` (default) or `CF-Connecting-IP`. Forwarded headers are accepted only from a trusted immediate peer. X-Forwarded-For is resolved from the right, skipping trusted proxy hops. Configure the edge to overwrite the chosen header; do not trust arbitrary public networks. Without proxy configuration, the recorded IP is the direct peer (which may be the proxy). These settings do not distinguish a VPN/shared address from any other observed address.

The acceptance receipt includes the normalized entered cardholder full name and generated initials (for example John Smith → J.S.), along with its timestamp, policy version and IP. Changing a name in the UI clears consent. Retrying a saved session with a different name is rejected; fetch again for a new acceptance. Older records show “Not recorded” for missing names/initials. These fields do not constitute card-network verification or a handwritten signature. The PDF supports Western European text directly; characters outside its font encoding are retained as Unicode escape notation rather than silently discarded.
