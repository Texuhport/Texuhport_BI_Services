# Texuhport BI Services

Website, client console and admin portal for Texuhport Business Intelligence Services, built on [Anvil](https://anvil.works) (Free plan).

## What's in it

**Public website**
- Home page with the 5 phases and the Data Readiness Assessment
- Services: all 54 services from the services menu, grouped by section, each with a Details window (what you get, how it works, price, timeline, and the packages it's part of)
- Packages: all 23 packages, with "booked individually" vs package cost
- Find your package: pick a business type (the same 14 as the posters) to see its three packages
- "Ask about this" on every service and package

**Client console** (after sign-up)
- Overview
- My business: store information and an intake questionnaire
- Consultations: book a time on the embedded Calendly calendar, or suggest up to 3 times
- Requests: questions, service changes, store-information updates, billing questions
- Documents & data: upload CSVs and documents, download files you share with them *(after approval)*
- Agreements: read and sign the Terms and Privacy agreements, with name, date and version recorded
- Billing: subscriptions, invoices (PDF download) and payment history *(after approval)*

**Admin portal**
- Dashboard: approvals waiting, open requests, consultation requests, unpaid invoices, new client actions
- Clients: approve or decline profiles, edit details and private notes, see everything for one client
- Requests and consultations: reply, schedule, confirm (clients are emailed)
- Invoices and subscriptions: add, edit, attach PDF, mark paid
- Share files (reports, deliverables) with a client
- Activity feed of every client action
- Catalogue: edit services, packages, section text and page text without code
- Agreements: edit the agreements and ask clients to sign a new version
- Settings: notification email, payment instructions, consultation note, footer

## First-time setup

1. **Get the code into Anvil.** The app is linked to this repo's `master` branch, so Anvil pulls pushes automatically. If it doesn't appear, open Version History in the Anvil editor and click *Sync Git Remotes*.
2. **Create the data tables.** If Anvil asks to apply database schema changes, accept them. The tables are defined in `anvil.yaml`.
3. **Run the app** (Run button in the editor). The first visit fills the catalogue from the services doc.
4. **Make yourself the admin.** Create an account on the site with your email, then in the Anvil editor go to *Data → users*, find your row and type `admin` in the `role` column. Sign out and back in: an **Admin** link appears in the top bar.
5. **Check Admin → Settings**: notification email and payment instructions.
6. **Have a lawyer review the agreements** (Admin → Agreements). They're marked as drafts.

## Calendly booking
1. **Admin → Settings → Calendly booking link**: paste your event link (e.g. `https://calendly.com/your-name/consultation`). Clients then book from the calendar in **Console → Consultations**, with their name and email filled in, and each booking is recorded against their account.
2. **Optional, for times, meeting links and cancellations in the admin portal**: in Calendly go to *Integrations & apps → API & Webhooks* and create a personal access token. In the Anvil editor open **App Secrets**, add a secret named `calendly_token` and paste the token there (never into the code). Then use **Sync with Calendly** on Admin → Consultations. Sync also imports bookings clients made straight from your Calendly link, matched to their account by email.

## Data pipeline (December 2026)
The plan is in the "Texuhport BI Data Pipeline Plan" doc. What's built so far:

**Phase 1: capture.** New fields are recorded as you work:
- Sign-up asks how the client heard about you, who referred them, and whether they have a Google Business Profile. Website is optional.
- Employees, locations and systems are stored in their own columns (older answers are moved over automatically).
- A profile's first approval date is kept. Requests get a closed date when marked Done.
- Consultations record the method and length (from Calendly when the token is set, or entered on Admin → Consultations).
- Invoices record what they're for (package, service or subscription) and any discount.
- Testimonials have their own table, linked to the client, with a date and a sentiment score from -1 to 1.

**Phase 3 (Anvil side): outside data.** Admin → Outside data collects one row per day into `daily_context`: holidays, cultural days, Toronto sports, tax season, weather, industry and commodity prices, USD/CAD, Bank of Canada rates, unemployment and your own totals. Google Trends CSV exports are imported there too.
1. In the Anvil editor open **App Secrets** and add `alphavantage_key` (free from alphavantage.co) and `fred_key` (free from fred.stlouisfed.org). Never put keys in the code.
2. Admin → Outside data → **Collect now** runs every step from the browser (about 3 minutes, because Alpha Vantage's free key allows 5 requests a minute).
3. Add each year's religious and cultural days and each team's schedule under **Culture & sport dates**.
4. Later: an Uplink script on your computer calls `context_plan()` and then `context_run_step(day, step_id)` for each step, waiting `wait` seconds where a step says to. It must connect with the app's **server** Uplink key; client Uplink keys are refused.

## Free plan notes
- Anvil shows its banner on the site and doesn't allow a custom domain until you upgrade.
- Outgoing email has a small monthly quota. If it runs out, actions still work and only the notification emails are skipped.
- File uploads count toward the plan's data storage (max 20 MB per file in the app).
- Not built yet: card payments (Stripe), automatic reminders (needs Scheduled Tasks on a paid plan).

## Code map
```
anvil.yaml                 services (Users, Data Tables, Email) and the database schema
theme/                     brand colours and styles (navy, gold links, green money, blue time)
client_code/
  MainForm/                page frame and navigation
  ui.py                    shared building blocks (cards, buttons, form dialogs, formatting)
  state.py                 signed-in user, cached catalogue, sign in/out
  public_pages.py          home, services, packages, package finder
  console_pages.py         client console
  admin_pages.py           admin portal
  calendly_embed.py        embedded Calendly calendar
  signup.py                the Create account form
  context_pages.py         Admin → Outside data (daily collection, dates, Google Trends, sources)
server_code/
  access.py                sign-in and permission checks, activity log, email
  catalog.py               catalogue (public + admin editing)
  catalog_seed.py          starting catalogue from the services doc
  client_api.py            client console functions (own data only)
  admin_api.py             admin functions (admin only)
  calendly.py              Calendly bookings and sync
  context.py               daily outside data collector (callable from the admin portal or a server Uplink)
  migrate.py               one-time data upgrades (runs automatically)
```

All tables are server-only (`client: none`). Clients can only reach their own rows through `client_api.py`, and every function in `admin_api.py` checks the admin role first.
