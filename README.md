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
- Consultations: request a consultation with up to 3 preferred times (online booking calendar to come)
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

## Free plan notes
- Anvil shows its banner on the site and doesn't allow a custom domain until you upgrade.
- Outgoing email has a small monthly quota. If it runs out, actions still work and only the notification emails are skipped.
- File uploads count toward the plan's data storage (max 20 MB per file in the app).
- Not built yet: card payments (Stripe), online booking calendar, automatic reminders (needs Scheduled Tasks on a paid plan).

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
server_code/
  access.py                sign-in and permission checks, activity log, email
  catalog.py               catalogue (public + admin editing)
  catalog_seed.py          starting catalogue from the services doc
  client_api.py            client console functions (own data only)
  admin_api.py             admin functions (admin only)
```

All tables are server-only (`client: none`). Clients can only reach their own rows through `client_api.py`, and every function in `admin_api.py` checks the admin role first.
