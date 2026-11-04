# Independent admin portal implementation

This document describes the new Python/SQLite portal. `admin-reuse-inventory.md` and `admin-source-manifest.json` remain the historical inventory of the preserved original Next.js application. They are not claims that its framework or production data has been imported.

## Requested navigation

| Pill | Contents |
| --- | --- |
| Gross Freight | Dispatch Revenue, Active Loads, Completed Loads |
| Carrier Service Inquiry | Carrier Verification, Shortlist, Lead CRM |
| Payments | Invoice workflow, invoice details, payment-attempt records |
| Admin Controls | Customer review/restrictions, staff invitations/access, module policies, service-request inbox |

Active/Completed Loads → carrier → specific load → Rate Confirmation, BOL, POD. Documents are private, load-linked files; no standalone Documents menu exists. Load progression and stale-update checks run on the server. Another load's POD cannot satisfy completion. Calculated dispatch revenue sums each load's independently rounded 5% fee across all stored statuses; it is not a payment or payout total.

## Implementation and reuse

`admin_backend.py` ports the selected old rules into the current runtime: per-load fee rounding, status progression and POD gate; Google Script status derivation and row-level failures; shortlisted verification projection; lead statuses/follow-up flags/filtered CSV; normalized unique invoices; inquiry transitions/history; and explicit operation permissions with module/role/account overrides. It does not embed the archived React/Prisma application.

`assets/admin-modules.js` renders live database results using DOM text nodes, loading/error/empty states, dialogs, carrier/load drill-down, and a three-step invoice form. `assets/admin-modules.css` uses the current blue `#2f63ff`, paper/ink palette, responsive cards and scrollable tables. Existing truck PillNav and common sign-in continue to work. Staff use the same sign-in and resolve to `/admin/`; carriers resolve to `/carrier/`.

## Main endpoints

All `/api/admin/*` endpoints require a current verified, active, unbanned admin/staff session. Mutations require same-origin JSON. Operation permissions and module policies are enforced again for each request. Full administrators alone can edit users, staff and policies.

| Endpoint group | Operations |
| --- | --- |
| `/api/admin/bootstrap` | Resolved access, three load metrics and permitted carrier choices |
| `/api/admin/loads` and `/{id}` | List/filter, create, detail, versioned edit and progression |
| `/api/admin/loads/{id}/documents` | Private PDF/image upload with file-type and size checks |
| `/api/admin/documents/{id}/file` | Authorized attachment download, no-store |
| `/api/admin/verifications` | Add/list/notes/delete; `/verify`, `/bulk-delete`, `/cleanup` |
| `/api/admin/shortlist` | Carriers whose latest stored verification passes both statuses |
| `/api/admin/leads` | Search/status/page, note/follow-up edits; `/export` filtered CSV |
| `/api/admin/invoices` | Read/filter/create and constrained unpaid-invoice edit |
| `/api/admin/billing-carriers` | Save a separate billing contact |
| `/api/admin/users` | Customer review and ban/unban, revoking sessions |
| `/api/admin/staff` | Staff list, email invitations/resend, role/permission/active edits |
| `/api/admin/modules` | Module enablement and role/account policy overrides |
| `/api/admin/inquiries` | Inbox/summary, detail/versioned status/note, `/reply`, `/retry` |
| `/api/service-inquiries` | Public local service-request intake and business notification |
| `/api/staff/invitation`, `/api/staff/accept` | Expiring, hashed, single-use email invitation; password confirmation |

## Runtime boundaries

- The existing local SQLite account database is extended in place on startup. Accounts, sessions and SMTP settings are preserved. Back up the database and private auth key together. Files are stored in SQLite for this preview; public cloud storage is not connected.
- This portal starts with the independent database's own records. It does not import old customers, loads, documents, contacts, waitlist/testimonial submissions or payments from Polsia. The CRM currently aggregates sources created by this independent app: registrations, admin verifications and service inquiries.
- The public signup API retains its narrow DOT/name/MC/address response. Admin verification separately reads contact, DOT-status and authority-status fields from the same Google Script. Missing or inactive status never passes verification. Lookup failure is saved per record; cleanup deletes only failed lookups, not inactive carriers.
- Invoice creation is functional and records unpaid invoices. No Stripe or TriGo Flex SDK, credentials, checkout, webhook or reconciliation is connected. Payment records are displayed when stored, but no manual paid-status switch or fake successful attempt is exposed. Payment integration awaits the user's provider details.
- Existing SMTP settings are used for invitations and service-inquiry notices/replies. Failed inquiry notification leaves the saved inquiry available for retry. Tests inject a mailbox; they do not send live messages. Automatic load-assignment mail and verification-change alerts from the archived application are not ported in this iteration.
- Invite tokens expire after 24 hours and are stored as SHA-256 hashes. Existing account invitations require that account's current password. Invitations cannot reassign a full admin. The local `manage_admin.py` command remains the way to create/promote full administrators.
- Six controlled operational modules are loads (including nested documents), verification, shortlist, CRM, invoices and service requests. A disabled module removes read and mutation permissions. Per-account policy overrides role defaults; an allow grants read only. Staff do not acquire account-management powers from operation permissions.
- The carrier dashboard remains the earlier protected shell. This task implements the admin modules; it does not create carrier-side document submission or load acceptance workflows.

## Verification

Run `python -m unittest discover -s tests -v`. The new module tests use real temporary SQLite databases and local HTTP handlers, injected DOT responses and an injected mailbox. They cover POD linkage, transitions/concurrency, downloads/authentication, fee rounding, verification batches/cleanup, CRM export, invoices without charging, staff/permission policies, invitation expiry/replay/current-password checks, session revocation, inquiry notification failure and migration preservation. JavaScript is also checked with `node --check` during development. Browser rendering is not certified by these checks.
