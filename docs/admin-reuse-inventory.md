# Admin portal reuse inventory

Prepared: 5 November 2026. Source: `Globalagileservices/global-agile-services-website`, branch `main`, commit `80766e46b180f7a66c69120ce06791225bcdf199`.

This is a source-code inventory, not a reading of live business metrics or a runtime verification of the live portal. No customer records were exported, no notifications were sent, and no live admin actions were performed.

## Preserved code

The complete original repository is preserved on [archive/admin-portal-before-redesign-2026-11-05](https://github.com/Globalagileservices/global-agile-services-website/tree/archive/admin-portal-before-redesign-2026-11-05). The exact [source commit](https://github.com/Globalagileservices/global-agile-services-website/tree/80766e46b180f7a66c69120ce06791225bcdf199) is the immutable reference even if a branch later moves.

The accompanying `admin-source-manifest.json` maps 98 reviewed source files, 302 named function declarations, exported contracts, imports/dependencies, 29 admin API paths, schema/migration references, and 27 related test files to the source snapshot. Function indexing is mechanical: arrow callbacks, object methods and framework-generated functions remain in the archived files rather than being presented as a complete language-level symbol graph.

No old application code has been mounted in the new website. The new design and feature-selection prompt is still pending.

## Metrics currently implemented

| Display label | Contract key | Actual calculation | Existing source |
| --- | --- | --- | --- |
| Gross freight / Gross freight volume | grossFreightVolumeCents | Sum of gross freight amounts, in integer cents | admin-metrics.ts; load-revenue.ts |
| Revenue / Earned dispatch fees | dispatchFeeCents | Sum of each load's rounded 5% dispatch fee | admin-metrics.ts; load-revenue.ts |
| Active loads | activeLoads | Count recorded, in_transit and delivered loads | load-revenue.ts |
| Completed loads | completedLoads | Count completed loads; completion flow requires linked POD | load-revenue.ts; admin loads PATCH |

The Revenue label means **calculated dispatch fees**, not confirmed Stripe receipts, payouts, net profit or money collected. Gross and fees include all statuses supplied to the aggregate; fees are not restricted to completed or paid loads.

- Overview: [buildAdminMetricCatalog](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/admin-metrics.ts) and [aggregateLoadRevenue / calculateDispatchFeeCents](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/load-revenue.ts).
- `GET /api/admin/metrics` reads at most 5,000 load records. Its current query has no date filter or explicit ordering. Preserve this limitation in any comparison; changing visuals alone cannot make it an unlimited lifetime total.
- `GET /api/admin/loads` calculates the same four metrics across **all matching filters**, independently of the current 25-row page.
- `PUT /api/admin/metrics` saves a shared/global choice of metric cards. Operators can choose, clear, save, reload and retry the metric selection. This is not a per-admin preference today.
- The primary metrics overview is on `/dashboard`; `/admin` currently redirects to carrier verifications.

### Service inquiry reporting

| Existing measure | Meaning |
| --- | --- |
| submittedInquiryCount | Count of saved service inquiries in authorized scopes |
| state groups | Counts by self-reported state |
| campaignSource groups | Counts by saved utm_source |
| campaignName groups | Counts by saved utm_campaign |

This summary is independent of the displayed inquiry page and its filters. Empty labels become Unknown. These are submission counts, **not advertising clicks, visits, impressions or location tracking**. Sources: [summary contract](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/contracts/service-intake-summary.ts) and [summaryAdminRequests](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/service-intake-config/server.ts).

Module screens also show queue counts, matched counts, pagination totals, per-invoice payment-attempt counts, timestamps and status badges. They do not define additional global financial KPIs. The customer overview's Account=Active, Plan=Starter, Activity=0 and Support=Open cards are static placeholders, not admin metrics.

## Feature catalog

### 1. Overview, navigation and session

- Overview cards, selectable metrics and formatted USD/count values.
- Retry/empty/loading states for missing or unavailable metrics.
- Permission-aware dashboard navigation and active route highlighting.
- View site, signed-in identity/role and sign out.
- Full-admin, owner, sub-admin and employee access are distinguished.
- Reuse [DashboardPage](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/app/(dashboard)/dashboard/page.tsx), [DashboardShell](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/dashboard/dashboard-shell.tsx), [DashboardNav](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/dashboard/dashboard-nav.tsx) and [AdminMetricsWorkflow](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/dashboard/admin-metrics-workflow.tsx).
- The separate legacy AdminShell/AdminNav components are not the layout mounted by the current admin pages. Reuse the actual DashboardShell access behavior.

### 2. Carrier verifications

- Bulk paste/import name, DOT and optional MC; parse rows, show malformed rows and upload more. Up to 100 rows per create request.
- Live DOT/company-name search without saving a new row.
- List/filter raw, pending and passing records; search within the UI.
- Select rows/select all; verify or reverify up to 100 unique row IDs per request.
- Show returned carrier facts, verification status, source labels, reasons, last verification time and notes.
- Data includes legal/owner names, MC, authority/insurance fields, MCS-150/UCR/legacy Motus fields where present. Several legacy fields can legitimately be null.
- Edit notes; delete a row; delete selected rows; clean up previously attempted records with no source data under a strict predicate. Cleanup is not a blanket delete of all failed carriers.
- Verification failures are handled per row; one failed row does not cancel the whole batch.
- A transition into unverified can email the owner; this is a backend side effect to preserve intentionally when the feature is selected.
- Actual verification source is **the owner's Google Apps Script**, through applyAppsScriptResult. A record passes when DOT and authority statuses are Active (case-insensitive); other/missing statuses remain unverified. Retired SAFER/Motus UI wording does not describe the current lookup implementation.
- Reuse [CarrierVerificationsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/carrier-verifications-view.tsx), [CarrierVerificationUploader](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/carrier-verification-uploader.tsx), [applyAppsScriptResult](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/apply-carrier-verification.ts) and `src/app/api/admin/carrier-verification/**`.

### 3. Shortlisted carriers

- Read verified/passing carriers, newest verification first (currently limited to 500).
- Display operator/legal name, DOT/MC, owner contact, phone, email, verification date and source labels.
- Multi-word client-side search; first matching row can scroll into view and highlight.
- Phone/email contact links and source/record presentation.
- This is a projection of existing passing verification records and stored snapshots, not a separate verification engine.
- Reuse [ShortlistedLeadsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/shortlisted-leads-view.tsx) and [GET shortlisted-leads](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/app/api/admin/shortlisted-leads/route.ts).

### 4. Carrier documents

- Read operational BOL, POD and signed rate-confirmation submissions.
- Search by carrier, filename, MIME type or document label.
- Group records by carrier; show document type, file details/size, upload time and links to stored files.
- Refresh/retry and loading/empty states.
- This screen is a review feed; no admin document approval/rejection/delete workflow is exposed here.
- Reuse [CarrierDocumentsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/carrier-documents-view.tsx) and [GET carrier-documents](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/app/api/admin/carrier-documents/route.ts).

### 5. Carrier lead CRM

- Aggregate submissions from carrier leads, contacts, waitlist, testimonials and document uploads.
- Search, filter by status, sort by carrier/company/source/date/status and paginate (25 per page).
- Statuses: new, contacted, onboarded, archived.
- Detail view with identity/contact information and combined submission history.
- Motus and FMCSA follow-up flags; operator notes.
- Patch lead status, follow-up flags or notes.
- Export matching leads to CSV; export applies filters, not just the visible page.
- Reuse [CarrierLeadsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/carrier-leads-view.tsx), [aggregation helpers](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/admin-lead-aggregation.ts) and [lead contracts](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/contracts/admin-carrier-leads.ts).

### 6. Load management and POD lifecycle

- Record a load: number, commodity, carrier and gross amount.
- Calculate 5% fee in integer cents; show the four load metrics.
- Edit load details and permitted carrier assignments.
- Filter by carrier, lifecycle status, load number and commodity; clear filters, refresh and paginate.
- Lifecycle: recorded → in_transit → delivered → completed. Backward/skipped transitions are rejected.
- Upload/link POD evidence; view attached files; select a carrier/load-matching POD to complete a delivered load.
- Store delivered/completed/POD-confirmed timestamps and confirming user.
- Reject carrier reassignment when linked document evidence exists; detect conflicting status changes.
- Carrier assignment notification email reports sent/failed separately from successful load persistence.
- Filtered CSV export.
- POD accepted formats: PDF, JPEG, PNG, GIF, WebP. Current limits: 50 MB PDF, 20 MB images.
- Reuse [LoadsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/loads-view.tsx), [load contracts](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/contracts/loads.ts), [load-revenue rules](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/load-revenue.ts) and `src/app/api/admin/loads/**`.

### 7. Invoices and payment attempts

- Record invoice against an existing carrier account or a saved billing carrier.
- Add saved carrier with name, address and email.
- Normalize invoice numbers and enforce uniqueness; store amounts as integer cents.
- Edit invoice fields/carrier association through the existing constrained PATCH.
- Filter all, unpaid, paid or failed; select invoice; review amount, currency, date, status and payment attempts.
- Attempts expose payer-entered carrier name, amount, Stripe session reference, status, failure reason and paid timestamp.
- Existing all-status listing can reconcile the platform payment feed. Explicit status-filter requests avoid this reconciliation side effect.
- Backend helpers also create/attach/verify attempts, mark failures and reconcile events.
- No global payout/balance/net-profit dashboard is implemented by this module.
- Reuse [InvoicePaymentsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/invoice-payments-view.tsx), [invoice business logic](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/invoice-payments.ts) and [invoice contracts](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/contracts/invoice-payments.ts).
- Payment integration currently depends on the original Stripe/Polsia billing modules. It needs an explicit adapter/configuration decision before reuse on the independent backend.

### 8. Service inquiries

- Paginated inbox with reference/contact search and status, self-reported state, campaign source and campaign name filters.
- Show request/contact/status, received timestamp and notification delivery state.
- Full submitted-answer detail, stored form snapshot and campaign context.
- Update workflow status with an optimistic version/concurrency check; store private administrator notes and status history.
- States: received, in_progress, processed, declined. Supported transitions are encoded in service-intake/contracts.ts.
- Retry failed/timed-out business notifications.
- Compose subject/message and reply to the inquiry's stored visitor email; report delivery errors while retaining the draft.
- Show aggregate inquiry/state/campaign reporting as described above.
- Reuse [RequestList](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/service-intake/request-list.tsx), [RequestDetail](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/service-intake/request-detail.tsx), [intake handlers](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/modules/service-intake/handlers.ts), [store](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/modules/service-intake/store.ts) and [adapters](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/service-intake-config/server.ts).

### 9. Customer account review

- List customer users and their name/email, email verification, restriction status/reason and created/updated dates.
- Search name/email; filter verified/unverified and banned/not banned; paginate at 25.
- Ban with required reason; unban; enforce authorization and protected-account rules.
- The customer list excludes staff accounts and the configured owner.
- Reuse [AdminUsersView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/users-view.tsx), [user review query helpers](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/admin-user-review.ts) and `/api/admin/users`.

### 10. Employee and sub-admin accounts

- Owner-only staff list and invite/create flow with name, email, employee/sub-admin type and allowed actions.
- Save account type and explicit permissions.
- Activate/deactivate staff access.
- Send/resend invitation; show pending/sent/failed/accepted state and timestamps.
- Staff permissions do not automatically grant owner-level account management.
- Reuse [AdminAccountsView](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/accounts-view.tsx), [admin account access helpers](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/admin-accounts.ts) and `/api/admin/accounts/**`.

### 11. Data modules and access policy

- Owner-controlled enable/disable for six modules: carrier verifications, carrier documents, carrier leads, shortlisted leads, loads and invoice payments.
- Per-role employee/sub-admin defaults: inherit, allow or deny.
- Per-account overrides take priority over role settings.
- A disabled module removes its read and operation permissions. Allow policies grant read access; write/export permissions still need explicit grants.
- Save/retry settings and use the resolved access map in navigation/API guards.
- Reuse [DataModulesWorkflow](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/components/custom/admin/data-modules-workflow.tsx), [policy resolution](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/business/admin-data-modules.ts) and [module catalog/contracts](https://github.com/Globalagileservices/global-agile-services-website/blob/80766e46b180f7a66c69120ce06791225bcdf199/src/lib/contracts/admin-data-modules.ts).

## Existing permissions

The source defines 15 operation keys:

`carrier_verifications.read/create/verify/delete`; `carrier_documents.read`; `carrier_leads.read/update/export`; `shortlisted_leads.read`; `loads.read/create/update`; `invoice_payments.read/create/update`.

These are the literal groups of explicit keys, not wildcard permissions. Customer-user review and service inquiries currently require the full admin role; staff/account module management requires the owner. Preserve server enforcement when replacing visuals.

## Shared code needed behind the new visuals

| Area | Preserve/reuse |
| --- | --- |
| Data contracts | Zod contracts, response field names, statuses, input validation and error handling |
| Database | Prisma schemas and migrations; relationships among users, carriers, applicants/verifications, documents, leads, loads, invoices, attempts, staff and intake records |
| Authorization | Better Auth sessions, persisted roles, owner checks, 15 operation permissions, module policies, origin checks and throttling |
| Files | Upload/confirmation policy, storage URL/key validation and R2 adapter; POD ownership checks |
| Emails | Carrier load assignments, staff invitations, inquiry notifications/replies, owner verification alerts |
| CSV | Sources, column serialization, authorization, filtered exports and limits (10,000 records / 10 MiB) |
| Payments | Stripe-billing client/fulfillment and payment reconciliation helpers |
| Verification | Google Apps Script client, mapping, status derivation and per-row failure behavior |
| Tests | 27 related test-file references are cataloged; they are archived, not rerun in this inventory task |

## Reuse boundary for the new website

The original portal is Next.js + React + TypeScript + Prisma/PostgreSQL + Better Auth. The new `final-global-agile-website` currently runs static HTML/CSS/JavaScript + a Python/SQLite backend.

The archived UI components cannot simply be pasted into that runtime. Reuse the field definitions, business rules, status transitions and test cases; then either port selected handlers to Python or explicitly adopt a React/Next runtime after the design prompt. No backend/framework migration is selected or implemented here.

The existing live database and new local account database are separate. Reusing old portal code does not automatically import old customers, create admin privileges, or connect production payments/storage/email credentials. Those integrations must be wired for each selected feature.

## Routes and operations

The following table contains all 29 admin API route files inspected, including methods re-exported by the service-intake wrappers. Supporting routes outside /api/admin (CSV, uploads, invoice checkout/verification) remain in the archived full source and dependency map.

| API route | Methods |
| --- | --- |
| /api/admin/access | GET |
| /api/admin/accounts/[id]/invite | POST |
| /api/admin/accounts/[id] | PATCH |
| /api/admin/accounts | GET, POST |
| /api/admin/carrier-documents | GET |
| /api/admin/carrier-leads/[id] | GET |
| /api/admin/carrier-leads/export | GET |
| /api/admin/carrier-leads | GET, PATCH |
| /api/admin/carrier-verification/[id] | PATCH, DELETE |
| /api/admin/carrier-verification/bulk-delete | POST |
| /api/admin/carrier-verification/delete-unverifiable | POST |
| /api/admin/carrier-verification | GET, POST |
| /api/admin/carrier-verification/verify | POST |
| /api/admin/data-modules | GET, PUT |
| /api/admin/invoice-payments/[id] | PATCH |
| /api/admin/invoice-payments/carriers | POST |
| /api/admin/invoice-payments | GET, POST |
| /api/admin/loads/[id]/pod | POST |
| /api/admin/loads/[id] | PATCH |
| /api/admin/loads | GET, POST |
| /api/admin/metrics | GET, PUT |
| /api/admin/service-intake/[id]/reply | POST |
| /api/admin/service-intake/[id]/retry | POST |
| /api/admin/service-intake/[id] | GET, PATCH |
| /api/admin/service-intake | GET |
| /api/admin/service-intake/summary | GET |
| /api/admin/shortlisted-leads | GET |
| /api/admin/users/[id] | PATCH |
| /api/admin/users | GET |

## Review status

Source inspection complete for the catalog above. Archive ref and documentation are the preserved outputs. No old backend tests, live database calls, payment operations, email sends or new admin implementation were executed as part of this task. Next step: apply the user's visual/behavior prompt and select the features to carry over.
