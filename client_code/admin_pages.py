"""Admin portal: approve clients, answer requests, schedule consultations, bill, and edit the catalogue."""
from anvil import *
import anvil.server
import anvil.media
from datetime import date

from . import state
from . import ui
from . import context_pages
from .console_pages import BUSINESS_TYPES, SYSTEMS, HEARD_ABOUT, GOOGLE_PROFILE, MEETING_TYPES, google_value

TABS = [
  ("dashboard", "Dashboard"),
  ("clients", "Clients"),
  ("requests", "Requests"),
  ("consultations", "Consultations"),
  ("invoices", "Invoices"),
  ("activity", "Activity"),
  ("catalogue", "Catalogue"),
  ("context", "Outside data"),
  ("agreements", "Agreements"),
  ("settings", "Settings"),
]

REQUEST_STATUSES = ["Open", "In progress", "Done"]
CONSULT_STATUSES = ["Requested", "Confirmed", "Completed", "Cancelled"]
INVOICE_STATUSES = ["Draft", "Sent", "Paid", "Overdue", "Void"]
SUB_STATUSES = ["Active", "Paused", "Cancelled"]
FREQUENCIES = ["Monthly", "Quarterly", "Yearly", "One-time"]
PAY_METHODS = ["Interac e-Transfer", "Credit card", "Cheque", "Cash", "Other"]
SENTIMENTS = [("Very positive (1)", 1.0), ("Positive (0.5)", 0.5), ("Neutral (0)", 0.0), ("Negative (-0.5)", -0.5),
              ("Very negative (-1)", -1.0)]


def _yes_no(v):
  return "Yes" if v is True else "No" if v is False else "Not known"


def admin_page(tab="dashboard", **kw):
  page = ColumnPanel()
  page.add_component(ui.account_bar("admin"))
  page.add_component(ui.h1("Admin"))
  page.add_component(ui.tabs(TABS, "clients" if tab == "client" else tab, lambda k: state.go("admin", tab=k)))
  builders = {
    "dashboard": dashboard_tab, "clients": clients_tab, "client": client_detail, "requests": requests_tab,
    "consultations": consultations_tab, "invoices": invoices_tab, "activity": activity_tab,
    "catalogue": catalogue_tab, "agreements": agreements_tab, "settings": settings_tab,
    "context": context_pages.context_tab,
  }
  page.add_component(builders.get(tab, dashboard_tab)(**kw))
  return page


def _open_client(user_id):
  state.go("admin", tab="client", user_id=user_id)


# ---------- dashboard ----------

def dashboard_tab(**kw):
  ok, d = ui.call("admin_dashboard")
  if not ok:
    return ColumnPanel()

  def stat(n, label, tab, **extra):
    return ui.card(ui.text(str(n), role="price-big"), ui.text(label),
                   ui.link("Open", lambda: state.go("admin", tab=tab, **extra)), role="stat")

  page = ColumnPanel()
  page.add_component(ui.grid([
    stat(d["pending"], "Profiles waiting for approval", "clients", status="pending"),
    stat(d["open_requests"], "Open requests", "requests"),
    stat(d["consult_requests"], "Consultation requests", "consultations", status="Requested"),
    stat(d["unpaid"], "Unpaid invoices", "invoices"),
    stat(d["unseen"], "New client actions", "activity"),
  ], width=190, fill=True))
  page.add_component(ui.h2("Recent activity"))
  page.add_component(_activity_list(d["recent"]))
  return page


def _activity_list(items):
  c = ColumnPanel()
  if not items:
    c.add_component(ui.muted("Nothing yet."))
  for a in items:
    line = ui.row(ui.muted(ui.fmt_dt(a["created"])),
                  ui.link(a["who"], lambda a=a: _open_client(a["user_id"])) if a["user_id"] else ui.text(a["who"]),
                  ui.text(a["action"], bold=not a["seen"]),
                  ui.muted(a["detail"]) if a["detail"] else None)
    c.add_component(line)
  return c


# ---------- clients ----------

def clients_tab(status=None, **kw):
  page = ColumnPanel()
  page.add_component(ui.chips([(None, "All"), ("pending", "Waiting for approval"), ("approved", "Approved"),
                               ("rejected", "Not approved")], status, lambda k: state.go("admin", tab="clients", status=k)))
  ok, items = ui.call("admin_list_clients", status)
  if ok and not items:
    page.add_component(ui.muted("No clients here yet."))
  for c in items or []:
    page.add_component(ui.card(
      ui.row(ui.text(c["business_name"] or "(no business name yet)", bold=True), ui.status_pill(c["status"])),
      ui.muted("{} · {} · {}".format(c["contact_name"] or "—", c["email"], c["business_type"] or "type not set")),
      ui.muted("Signed up {}".format(ui.fmt_date(c["created"]))),
      ui.button("Open", lambda c=c: _open_client(c["user_id"]), role="raised")))
  return page


def client_detail(user_id=None, **kw):
  ok, d = ui.call("admin_get_client", user_id)
  if not ok:
    return ColumnPanel()
  p = d["profile"] or {}
  page = ColumnPanel()
  page.add_component(ui.link("← All clients", lambda: state.go("admin", tab="clients")))
  page.add_component(ui.h2(p.get("business_name") or d["email"]))
  page.add_component(ui.row(ui.status_pill(p.get("status") or "no profile"),
                            ui.muted("{} · signed up {} · last sign-in {}".format(
                              d["email"], ui.fmt_date(d["signed_up"]), ui.fmt_dt(d["last_login"])))))

  # approval
  note = ui.textarea("", "Optional note to include in the email to the client", 70)

  def set_status(status):
    ok, _ = ui.call("admin_set_status", user_id, status, note.text)
    if ok:
      ui.notify("Profile {}.".format(status))
      _open_client(user_id)

  page.add_component(ui.card(ui.text("Approval", role="section-title"), note,
                             ui.row(ui.button("Approve", lambda: set_status("approved")),
                                    ui.button("Not approved", lambda: set_status("rejected"), role="danger"),
                                    ui.button("Back to pending", lambda: set_status("pending"), role="raised"))))

  # profile
  referred = p.get("referred_by_label") or p.get("referred_by_name") or "—"
  page.add_component(ui.card(
    ui.text("Business profile", role="section-title"),
    ui.text("{} · {}".format(p.get("business_type") or "Type not set", p.get("city") or "City not set")),
    ui.text("Contact: {} · {}".format(p.get("contact_name") or "—", p.get("phone") or "—")),
    ui.text("Address: {}".format(p.get("address") or "—")),
    ui.text("Website: {} · Google Business Profile: {}".format(p.get("website") or "—",
                                                               _yes_no(p.get("has_google_profile")))),
    ui.text("Employees: {} · Locations: {}".format(p.get("employees") or "—", p.get("locations") or "—")),
    ui.text("Systems: {}".format(", ".join(p.get("systems") or []) or "—")),
    ui.text("Other systems: {}".format(p.get("other_systems") or "—")),
    ui.text("Goals: {}".format(p.get("goals") or "—")),
    ui.text("Heard about us: {} · Referred by: {}".format(p.get("heard_about") or "—", referred)),
    ui.text("Approved on: {}".format(ui.fmt_date(p.get("approved_at")) if p.get("approved_at") else "not yet")),
    ui.text("Clients they referred: {}".format(", ".join(r["label"] for r in d.get("referrals") or []) or "none")),
    ui.text("Private notes: {}".format(p.get("admin_notes") or "—"), role="muted"),
    ui.row(ui.button("Edit profile, systems & goals", lambda: _edit_profile(user_id, p), role="raised"),
           ui.button("Edit private notes", lambda: _edit_notes(user_id, p), role="raised"))))

  # consultations
  sec = ui.card(ui.text("Consultations", role="section-title"))
  for c in d["consultations"]:
    sec.add_component(_consult_row(c, back=lambda: _open_client(user_id)))
  if not d["consultations"]:
    sec.add_component(ui.muted("None."))
  page.add_component(sec)

  # requests
  sec = ui.card(ui.text("Requests", role="section-title"))
  for r in d["requests"]:
    sec.add_component(_request_row(r, back=lambda: _open_client(user_id)))
  if not d["requests"]:
    sec.add_component(ui.muted("None."))
  page.add_component(sec)

  # files
  sec = ui.card(ui.text("Files", role="section-title"))
  for u in d["uploads"]:
    sec.add_component(_file_row(u, back=lambda: _open_client(user_id)))
  if not d["uploads"]:
    sec.add_component(ui.muted("No files yet."))
  sec.add_component(ui.button("Share files with this client", lambda: _share_files(user_id), role="raised"))
  page.add_component(sec)

  # agreements
  sec = ui.card(ui.text("Agreements signed", role="section-title"))
  for a in d["acceptances"]:
    sec.add_component(ui.text("{} v{} · signed by {} on {}".format(a["title"], a["version"], a["signed_name"],
                                                                     ui.fmt_dt(a["accepted_at"]))))
  if not d["acceptances"]:
    sec.add_component(ui.muted("Nothing signed yet."))
  page.add_component(sec)

  # testimonials
  if d.get("testimonials"):
    sec = ui.card(ui.text("Testimonials", role="section-title"))
    for q in d["testimonials"]:
      sec.add_component(ui.row(ui.text("\u201c{}\u201d".format(q["quote"])),
                               ui.muted("{} · sentiment {}".format(
                                 ui.fmt_date(q["given_on"]) if q.get("given_on") else "no date",
                                 "{:g}".format(q["sentiment"]) if q.get("sentiment") is not None else "not scored"))))
    page.add_component(sec)

  # subscriptions
  sec = ui.card(ui.text("Subscriptions", role="section-title"))
  for s in d["subscriptions"]:
    sec.add_component(ui.row(ui.text(s["name"], bold=True), ui.money_label(ui.fmt_money(s["amount"])),
                             ui.text(s["frequency"]), ui.status_pill(s["status"]),
                             ui.link("Edit", lambda s=s: _edit_subscription(user_id, s))))
  if not d["subscriptions"]:
    sec.add_component(ui.muted("None."))
  sec.add_component(ui.button("Add subscription", lambda: _edit_subscription(user_id, None), role="raised"))
  page.add_component(sec)

  # invoices
  sec = ui.card(ui.text("Invoices", role="section-title"))
  for i in d["invoices"]:
    sec.add_component(_invoice_row(i, user_id))
  if not d["invoices"]:
    sec.add_component(ui.muted("None."))
  sec.add_component(ui.button("Add invoice", lambda: _edit_invoice(user_id, None), role="raised"))
  page.add_component(sec)

  page.add_component(ui.card(ui.text("Activity", role="section-title"), _activity_list(d["activity"])))
  return page


def _edit_profile(user_id, p):
  boxes = [CheckBox(text=x, checked=x in (p.get("systems") or [])) for x in SYSTEMS]
  systems_panel = ColumnPanel()
  for b in boxes:
    systems_panel.add_component(b)
  ok, choices = ui.call("admin_client_choices")
  choices = [c for c in (choices or []) if c[1] != user_id]
  vals = ui.form_dialog("Edit profile", [
    ("business_name", "Business name", ui.textbox(p.get("business_name"))),
    ("business_type", "Type of business", ui.dropdown(BUSINESS_TYPES, p.get("business_type"))),
    ("contact_name", "Contact name", ui.textbox(p.get("contact_name"))),
    ("phone", "Phone", ui.textbox(p.get("phone"))),
    ("address", "Address", ui.textbox(p.get("address"))),
    ("city", "City", ui.textbox(p.get("city"))),
    ("website", "Website", ui.textbox(p.get("website"))),
    ("has_google_profile", "Google Business Profile",
     ui.dropdown(GOOGLE_PROFILE, google_value(p.get("has_google_profile")))),
    ("employees", "Employees", ui.numberbox(p.get("employees"))),
    ("locations", "Locations", ui.numberbox(p.get("locations"))),
    ("systems", "Systems they use", systems_panel),
    ("other_systems", "Other systems", ui.textbox(p.get("other_systems"))),
    ("goals", "Their goals", ui.textarea(p.get("goals"), "", 90)),
    ("heard_about", "How they heard about Texuhport BI", ui.dropdown(HEARD_ABOUT, p.get("heard_about"))),
    ("referred_by_name", "Referred by (as they typed it)", ui.textbox(p.get("referred_by_name"))),
    ("referred_by_id", "Referring client", ui.dropdown(choices, p.get("referred_by_id"), "Not a client referral"),
     "Counts toward that client's referrals."),
    ("admin_notes", "Private notes (never shown to the client)", ui.textarea(p.get("admin_notes"), "", 120)),
  ])
  if vals is None:
    return
  vals["systems"] = [b.text for b in boxes if b.checked]
  ok, _ = ui.call("admin_save_profile", user_id, vals)
  if ok:
    ui.notify("Profile saved.")
    _open_client(user_id)


def _edit_notes(user_id, p):
  vals = ui.form_dialog("Private notes", [
    ("admin_notes", "Never shown to the client", ui.textarea(p.get("admin_notes"), "", 200)),
  ])
  if vals is None:
    return
  ok, _ = ui.call("admin_save_profile", user_id, {"admin_notes": vals["admin_notes"]})
  if ok:
    _open_client(user_id)


# ---------- requests ----------

def _request_row(r, back):
  def respond():
    vals = ui.form_dialog("Reply: " + r["subject"], [
      ("status", "Status", ui.dropdown(REQUEST_STATUSES, r["status"])),
      ("response", "Reply to the client (emailed to them)", ui.textarea(r["response"], "", 160)),
    ], save_label="Save and send")
    if vals is None:
      return
    ok, _ = ui.call("admin_update_request", r["id"], vals["status"] or r["status"], vals["response"])
    if ok:
      back()
  who = r.get("who")
  return ui.stack(
    ui.row(ui.text(r["subject"], bold=True), ui.status_pill(r["status"]), ui.muted(r["kind"]),
           ui.link(who, lambda: _open_client(r["user_id"])) if who else None),
    ui.muted(ui.fmt_dt(r["created"]) + (" · closed " + ui.fmt_dt(r["closed_at"]) if r.get("closed_at") else "")),
    ui.text(r["message"]),
    ui.text("Your reply: " + r["response"], role="muted") if r["response"] else None,
    ui.link("Reply / update", respond))


def requests_tab(status="Not done", **kw):
  page = ColumnPanel()
  page.add_component(ui.chips([("Not done", "Open & in progress")] + [(s, s) for s in REQUEST_STATUSES] + [(None, "All")],
                              status, lambda k: state.go("admin", tab="requests", status=k)))
  ok, items = ui.call("admin_list_requests", status)
  if ok and not items:
    page.add_component(ui.muted("No requests here."))
  for r in items or []:
    page.add_component(ui.card(_request_row(r, back=lambda: state.go("admin", tab="requests", status=status))))
  return page


# ---------- consultations ----------

def _consult_row(c, back):
  def edit():
    vals = ui.form_dialog("Consultation: " + c["topic"], [
      ("status", "Status", ui.dropdown(CONSULT_STATUSES, c["status"])),
      ("scheduled_at", "Date and time", ui.datebox(c["scheduled_at"], with_time=True),
       "They suggested: " + ("; ".join(c["preferred_times"]) or "no times")),
      ("meeting_type", "Method", ui.dropdown(MEETING_TYPES + ["Other"], c["meeting_type"])),
      ("duration_min", "Length (minutes)", ui.numberbox(c.get("duration_min"))),
      ("location", "Where (video link, phone number or address)", ui.textbox(c["location"])),
      ("admin_note", "Note to the client", ui.textarea(c["admin_note"])),
    ], save_label="Save")
    if vals is None:
      return
    ok, _ = ui.call("admin_update_consultation", c["id"], vals["status"] or c["status"], vals["scheduled_at"],
                    vals["location"], vals["admin_note"], vals["meeting_type"], vals["duration_min"])
    if ok:
      ui.notify("Saved. The client is emailed when a consultation is confirmed.")
      back()
  who = c.get("who")
  return ui.stack(
    ui.row(ui.text(c["topic"], bold=True), ui.status_pill(c["status"]),
           ui.muted((c["meeting_type"] or "") + (" · {} min".format(c["duration_min"]) if c.get("duration_min") else "")),
           ui.link(who, lambda: _open_client(c["user_id"])) if who else None),
    ui.row(ui.text("Booked:"), ui.time_label(ui.fmt_dt(c["scheduled_at"]))) if c["scheduled_at"]
    else ui.muted("Booked on Calendly (sync to see the time)") if c.get("calendly")
    else ui.muted("Suggested: " + ("; ".join(c["preferred_times"]) or "—")),
    ui.text("Where: " + c["location"]) if c["location"] else None,
    ui.text(c["notes"]) if c["notes"] else None,
    ui.link("Schedule / update", edit))


def consultations_tab(status=None, **kw):
  page = ColumnPanel()
  page.add_component(ui.chips([(None, "All")] + [(s, s) for s in CONSULT_STATUSES], status,
                              lambda k: state.go("admin", tab="consultations", status=k)))
  def sync():
    with Notification("Checking Calendly…"):
      ok, r = ui.call("admin_sync_calendly")
    if ok:
      ui.notify("Calendly: {} updated, {} new booking(s) imported.".format(r["updated"], r["imported"]))
      state.go("admin", tab="consultations", status=status)

  page.add_component(ui.row(
    ui.muted("Calendly bookings appear here automatically. Sync to pick up new times, meeting links, cancellations "
             "and bookings made straight from your Calendly link."),
    ui.button("Sync with Calendly", sync, role="raised")))
  ok, items = ui.call("admin_list_consultations", status)
  if ok and not items:
    page.add_component(ui.muted("No consultations here."))
  for c in items or []:
    page.add_component(ui.card(_consult_row(c, back=lambda: state.go("admin", tab="consultations", status=status))))
  return page


# ---------- files ----------

def _file_row(u, back):
  def download():
    ok, media = ui.call("admin_download_upload", u["id"])
    if ok and media:
      anvil.media.download(media)

  def delete():
    if confirm("Delete {}? This can't be undone.".format(u["filename"])):
      ok, _ = ui.call("admin_delete_upload", u["id"])
      if ok:
        back()
  return ui.row(ui.text(u["filename"], bold=True), ui.status_pill("Shared by you" if u["shared_by_admin"] else u["category"]),
                ui.muted("{} · {} KB · {}".format(u["description"] or "—", u["size_kb"], ui.fmt_dt(u["created"]))),
                ui.link("Download", download), ui.link("Delete", delete))


def _share_files(user_id):
  loader = FileLoader(text="Choose files", multiple=True, role="raised")
  vals = ui.form_dialog("Share files with this client", [
    ("files", "Files (reports, dashboards, deliverables)", loader),
    ("description", "Description", ui.textbox("", "e.g. Data Readiness roadmap")),
  ], save_label="Share")
  if vals is None or not vals["files"]:
    return
  ok, _ = ui.call("admin_share_files", user_id, vals["files"], vals["description"])
  if ok:
    ui.notify("Shared. The client has been emailed.")
    _open_client(user_id)


# ---------- subscriptions & invoices ----------

def _num(v):
  try:
    return float(v) if v not in (None, "") else 0.0
  except Exception:
    return 0.0


def _edit_subscription(user_id, s):
  s = s or {}
  vals = ui.form_dialog("Subscription", [
    ("name", "Service", ui.textbox(s.get("name"), "e.g. BI Professional Retainer: Growth")),
    ("amount", "Amount (CAD, before HST)", ui.numberbox(s.get("amount"))),
    ("frequency", "Billed", ui.dropdown(FREQUENCIES, s.get("frequency") or "Monthly")),
    ("status", "Status", ui.dropdown(SUB_STATUSES, s.get("status") or "Active")),
    ("started", "Start date", ui.datebox(s.get("started") or date.today())),
    ("ends", "End date (optional)", ui.datebox(s.get("ends"))),
    ("notes", "Notes shown to the client", ui.textarea(s.get("notes"), "", 70)),
  ])
  if vals is None:
    return
  vals["amount"] = _num(vals["amount"])
  ok, _ = ui.call("admin_save_subscription", user_id, s.get("id"), vals)
  if ok:
    _open_client(user_id)


def _invoice_row(i, user_id, show_client=False):
  def download():
    ok, media = ui.call("download_invoice", i["id"])
    if ok and media:
      anvil.media.download(media)

  def mark_paid():
    vals = ui.form_dialog("Mark {} as paid".format(i["number"]), [
      ("paid_on", "Paid on", ui.datebox(date.today())),
      ("payment_method", "Payment method", ui.dropdown(PAY_METHODS, "Interac e-Transfer")),
    ], save_label="Mark paid")
    if vals is None:
      return
    data = dict(i)
    data.update(status="Paid", paid_on=vals["paid_on"], payment_method=vals["payment_method"])
    ok, _ = ui.call("admin_save_invoice", i.get("user_id") or user_id, i["id"], data)
    if ok:
      _back(user_id, show_client)

  total = (i["amount"] or 0) + (i["tax"] or 0)
  return ui.row(
    ui.text(i["number"], bold=True),
    ui.link(i.get("who"), lambda: _open_client(i["user_id"])) if show_client and i.get("who") else None,
    ui.money_label(ui.fmt_money(total)), ui.status_pill(i["status"]),
    ui.muted("issued {} · due {}".format(ui.fmt_date(i["issued"]), ui.fmt_date(i["due"]))),
    ui.link("PDF", download) if i["has_file"] else None,
    ui.link("Mark paid", mark_paid) if i["status"] in ("Sent", "Overdue") else None,
    ui.link("Edit", lambda: _edit_invoice(i.get("user_id") or user_id, i, show_client)))


def _back(user_id, show_client):
  if show_client:
    state.go("admin", tab="invoices")
  else:
    _open_client(user_id)


def _edit_invoice(user_id, i, show_client=False):
  i = i or {}
  loader = FileLoader(text="Attach PDF", multiple=False, role="raised")
  ok, items = ui.call("admin_invoice_items", user_id)
  current = "{}|{}|{}".format(i.get("item_type"), i.get("item_key"), i.get("item_name")) if i.get("item_type") else None
  items = list(items or [])
  if current and current not in [x[1] for x in items]:
    items.append(("{}: {}".format(i.get("item_type"), i.get("item_name")), current))
  vals = ui.form_dialog("Invoice " + (i.get("number") or "(new)"), [
    ("number", "Invoice number", ui.textbox(i.get("number"), "Leave blank to number it automatically")),
    ("item", "What it's for", ui.dropdown(items, current, "Choose a package, service or subscription…"),
     "Used for sales per package and service."),
    ("description", "Description", ui.textbox(i.get("description"), "e.g. Data Readiness Assessment")),
    ("amount", "Amount before tax (CAD)", ui.numberbox(i.get("amount")), "After any discount."),
    ("discount", "Discount given (CAD)", ui.numberbox(i.get("discount") or None), "Leave blank if none."),
    ("discount_reason", "Discount reason", ui.textbox(i.get("discount_reason"), "e.g. Assessment credit, referral")),
    ("tax", "HST (CAD)", ui.numberbox(i.get("tax")), "Ontario HST is 13% if you're registered"),
    ("issued", "Issued", ui.datebox(i.get("issued") or date.today())),
    ("due", "Due", ui.datebox(i.get("due"))),
    ("status", "Status", ui.dropdown(INVOICE_STATUSES, i.get("status") or "Draft"),
     "Clients only see invoices once they're Sent. Setting Sent emails the client."),
    ("paid_on", "Paid on", ui.datebox(i.get("paid_on"))),
    ("payment_method", "Payment method", ui.dropdown(PAY_METHODS, i.get("payment_method"))),
    ("file", "Invoice PDF", loader, "Already attached" if i.get("has_file") else None),
  ])
  if vals is None:
    return
  f = vals.pop("file")
  vals["amount"] = _num(vals["amount"])
  vals["tax"] = _num(vals["tax"])
  vals["discount"] = _num(vals["discount"])
  ok, _ = ui.call("admin_save_invoice", user_id, i.get("id"), vals, f[0] if f else None)
  if ok:
    _back(user_id, show_client)


def invoices_tab(status=None, **kw):
  page = ColumnPanel()
  page.add_component(ui.chips([(None, "All")] + [(s, s) for s in INVOICE_STATUSES], status,
                              lambda k: state.go("admin", tab="invoices", status=k)))
  page.add_component(ui.muted("To add an invoice, open the client and use Add invoice."))
  ok, items = ui.call("admin_list_invoices", status)
  if ok and not items:
    page.add_component(ui.muted("No invoices here."))
  for i in items or []:
    page.add_component(ui.card(_invoice_row(i, i["user_id"], show_client=True)))
  return page


# ---------- activity ----------

def activity_tab(only_unseen=False, **kw):
  page = ColumnPanel()

  def mark_all():
    ok, _ = ui.call("admin_mark_seen")
    if ok:
      state.go("admin", tab="activity")

  page.add_component(ui.row(
    ui.chips([(False, "All"), (True, "New only")], only_unseen, lambda k: state.go("admin", tab="activity", only_unseen=k)),
    ui.button("Mark all as seen", mark_all, role="raised")))
  ok, items = ui.call("admin_list_activity", only_unseen)
  page.add_component(_activity_list(items or []))
  return page


# ---------- catalogue ----------

def catalogue_tab(section="services", **kw):
  ok, cat = ui.call("admin_get_catalog")
  if not ok:
    return ColumnPanel()
  page = ColumnPanel()
  page.add_component(ui.chips([("services", "Services"), ("packages", "Packages"), ("sections", "Section text"),
                               ("text", "Page text"), ("testimonials", "Testimonials")], section,
                              lambda k: state.go("admin", tab="catalogue", section=k)))
  back = lambda: (setattr(state, "catalog", None), state.go("admin", tab="catalogue", section=section))
  cats = [(c["title"], c["key"]) for c in cat["categories"]]

  if section == "services":
    page.add_component(ui.button("Add a service", lambda: _edit_service(None, cats, back)))
    for c in cat["categories"]:
      page.add_component(ui.h2(c["title"]))
      for s in [x for x in cat["services"] if x["category"] == c["key"]]:
        page.add_component(ui.row(ui.text(s["name"], bold=True), ui.money_label(s["price_text"]),
                                  ui.status_pill("Shown" if s["visible"] else "Hidden"),
                                  ui.link("Edit", lambda s=s: _edit_service(s, cats, back))))
  elif section == "packages":
    page.add_component(ui.button("Add a package", lambda: _edit_package(None, back)))
    for p in cat["packages"]:
      page.add_component(ui.row(ui.text(p["name"], bold=True), ui.money_label(p["package_price"]),
                                ui.status_pill("Shown" if p["visible"] else "Hidden"),
                                ui.link("Edit", lambda p=p: _edit_package(p, back))))
  elif section == "testimonials":
    page.add_component(ui.muted("Only add real quotes from real clients, with their permission. "
                                "The section appears on the home page once at least one is shown."))
    page.add_component(ui.button("Add a testimonial", lambda: _edit_testimonial(None, back)))
    for q in cat.get("testimonials") or []:
      page.add_component(ui.card(ui.text("\u201c{}\u201d".format(q["quote"])),
                                 ui.row(ui.muted(", ".join(x for x in [q["name"], q["business"]] if x)),
                                        ui.status_pill("Shown" if q["visible"] else "Hidden"),
                                        ui.muted("sentiment {:g}".format(q["sentiment"])
                                                 if q.get("sentiment") is not None else "not scored"),
                                        ui.link("Edit", lambda q=q: _edit_testimonial(q, back)),
                                        ui.link("Delete", lambda q=q: _delete_testimonial(q, back)))))
  elif section == "sections":
    for c in cat["categories"]:
      page.add_component(ui.card(ui.text(c["title"], bold=True), ui.text(c["intro"]),
                                 ui.link("Edit", lambda c=c: _edit_section(c, back))))
  else:
    for t in cat["text"]:
      page.add_component(ui.card(ui.text(t["title"], bold=True), ui.md(t["body"]),
                                 ui.link("Edit", lambda t=t: _edit_text(t, back))))

  def apply_seed():
    if confirm("Copy everything in catalog_seed.py onto the live site? Services, packages and text that are in the "
               "file are overwritten with the file's version. Show/hide settings, testimonials and anything you "
               "added here are kept."):
      ok, n = ui.call("admin_apply_seed")
      if ok:
        ui.notify("Applied {} items from catalog_seed.py.".format(n))
        back()

  def restore():
    if confirm("Delete the whole catalogue and rebuild it from catalog_seed.py? Everything added or hidden here "
               "is lost (testimonials are kept)."):
      ok, _ = ui.call("admin_restore_catalog")
      if ok:
        back()
  page.add_component(ui.spacer(24))
  page.add_component(ui.card(
    ui.text("Editing catalog_seed.py in the code?", bold=True),
    ui.text("Edits to that file are copied onto the site automatically the next time a page loads. "
            "This button does it straight away."),
    ui.row(ui.button("Apply changes from catalog_seed.py", apply_seed),
           ui.link("Rebuild the whole catalogue from the file", restore, role="muted"))))
  return page


def _edit_service(s, cats, back):
  s = s or {"visible": True, "sort": 999}
  vis = CheckBox(text="Show on the website", checked=bool(s.get("visible", True)))
  vals = ui.form_dialog(s.get("name") or "New service", [
    ("name", "Name", ui.textbox(s.get("name"))),
    ("category", "Section", ui.dropdown(cats, s.get("category"))),
    ("summary", "Summary (what you get / the question it answers)", ui.textarea(s.get("summary"), "", 80)),
    ("good_for", "Good fit for", ui.textbox(s.get("good_for"))),
    ("price_text", "Price", ui.textbox(s.get("price_text"), "e.g. Starting at $500")),
    ("timeline", "Typical timeline", ui.textbox(s.get("timeline"), "e.g. 1–3 weeks")),
    ("details", "More details (markdown, shown in the Details window)", ui.textarea(s.get("details"), "", 160)),
    ("sort", "Order", ui.numberbox(s.get("sort"))),
    ("visible", "", vis),
  ])
  if vals is None:
    return
  ok, _ = ui.call("admin_save_service", s.get("id"), vals)
  if ok:
    back()


def _edit_package(p, back):
  p = p or {"visible": True, "sort": 999, "items": ["Data Readiness Assessment"]}
  items = p.get("items")
  items_text = "\n".join(str(x) for x in items) if isinstance(items, list) else ""
  vis = CheckBox(text="Show on the website", checked=bool(p.get("visible", True)))
  vals = ui.form_dialog(p.get("name") or "New package", [
    ("name", "Name", ui.textbox(p.get("name"))),
    ("best_for", "Best for", ui.textbox(p.get("best_for"))),
    ("items", "What's included (one per line)", ui.textarea(items_text, "", 160)),
    ("individual_price", "Booked individually", ui.textbox(p.get("individual_price"), "e.g. $2,300 + $100/ month")),
    ("package_price", "Package cost", ui.textbox(p.get("package_price"), "e.g. $2,050 + $100/ month")),
    ("sort", "Order", ui.numberbox(p.get("sort"))),
    ("visible", "", vis),
  ])
  if vals is None:
    return
  vals["items"] = (vals["items"] or "").split("\n")
  ok, _ = ui.call("admin_save_package", p.get("id"), vals)
  if ok:
    back()


def _edit_testimonial(q, back):
  q = q or {"visible": True}
  vis = CheckBox(text="Show on the home page", checked=bool(q.get("visible", True)))
  ok, choices = ui.call("admin_client_choices")
  vals = ui.form_dialog("Testimonial", [
    ("quote", "Quote (the client's own words)", ui.textarea(q.get("quote"), "", 120)),
    ("user_id", "Client", ui.dropdown(choices or [], q.get("user_id"), "Not linked to a client account"),
     "Links the quote to the client for analysis. Only use quotes the client gave permission to share."),
    ("given_on", "Date given", ui.datebox(q.get("given_on") or date.today())),
    ("sentiment", "Sentiment", ui.dropdown(SENTIMENTS, q.get("sentiment"), "Not scored")),
    ("name", "Name shown", ui.textbox(q.get("name"), "e.g. Maria S.")),
    ("business", "Business shown", ui.textbox(q.get("business"), "e.g. Café on the Queensway")),
    ("sort", "Order", ui.numberbox(q.get("sort"))),
    ("visible", "", vis),
  ])
  if vals is None:
    return
  ok, _ = ui.call("admin_save_testimonial", q.get("id"), vals["quote"], vals["name"], vals["business"],
                  vals["visible"], vals["sort"], vals["user_id"], vals["given_on"], vals["sentiment"])
  if ok:
    back()


def _delete_testimonial(q, back):
  if confirm("Delete this testimonial?"):
    ok, _ = ui.call("admin_delete_testimonial", q["id"])
    if ok:
      back()


def _edit_section(c, back):
  vals = ui.form_dialog(c["title"], [
    ("title", "Title", ui.textbox(c["title"])),
    ("intro", "Intro", ui.textarea(c["intro"], "", 80)),
    ("note", "Note (shown under the intro)", ui.textarea(c["note"], "", 80)),
    ("how", "How it works (markdown, shown in every service's Details window)", ui.textarea(c["how"], "", 220)),
  ])
  if vals is None:
    return
  ok, _ = ui.call("admin_save_category", c["id"], vals["title"], vals["intro"], vals["note"], vals["how"])
  if ok:
    back()


def _edit_text(t, back):
  vals = ui.form_dialog(t["title"], [
    ("title", "Title", ui.textbox(t["title"])),
    ("body", "Text (markdown)", ui.textarea(t["body"], "", 200)),
  ])
  if vals is None:
    return
  ok, _ = ui.call("admin_save_text", t["id"], vals["title"], vals["body"])
  if ok:
    back()


# ---------- agreements ----------

def agreements_tab(**kw):
  ok, items = ui.call("admin_list_agreements")
  page = ColumnPanel()
  page.add_component(ui.card(
    ui.text("These are drafts. Have a lawyer review them before you launch.", bold=True), role="banner-warn"))
  page.add_component(ui.button("Add an agreement", lambda: _edit_agreement(None)))
  for a in items or []:
    page.add_component(ui.card(
      ui.row(ui.text(a["title"], bold=True), ui.status_pill("Version {}".format(a["version"])),
             ui.status_pill("Required" if a["required"] else "Optional")),
      ui.muted("{} client(s) have signed the current version · updated {}".format(a["signed_current"], ui.fmt_date(a["updated"]))),
      ui.link("Edit", lambda a=a: _edit_agreement(a))))
  return page


def _edit_agreement(a):
  a = a or {}
  req = CheckBox(text="Clients must sign this", checked=bool(a.get("required", True)))
  bump = CheckBox(text="This is a real change: ask every client to sign the new version", checked=False)
  fields = [
    ("title", "Title", ui.textbox(a.get("title"))),
    ("body", "Text (markdown)", ui.textarea(a.get("body"), "", 320)),
    ("required", "", req),
  ]
  if a.get("id"):
    fields.append(("bump", "", bump))
  vals = ui.form_dialog(a.get("title") or "New agreement", fields)
  if vals is None:
    return
  ok, _ = ui.call("admin_save_agreement", a.get("id"), vals["title"], vals["body"], vals["required"], vals.get("bump", False))
  if ok:
    state.go("admin", tab="agreements")


# ---------- settings ----------

def settings_tab(**kw):
  ok, s = ui.call("admin_get_settings")
  if not ok:
    return ColumnPanel()
  f = {
    "admin_email": ui.textbox(s["admin_email"], "Where client notifications are sent"),
    "payment_instructions": ui.textarea(s["payment_instructions"], "", 100),
    "consultation_note": ui.textarea(s["consultation_note"], "", 80),
    "footer_text": ui.textbox(s["footer_text"]),
    "calendly_url": ui.textbox(s.get("calendly_url"), "https://calendly.com/your-name/consultation"),
  }

  def save():
    ok, _ = ui.call("admin_save_settings", {k: ui.value_of(c) for k, c in f.items()})
    if ok:
      state.catalog = None
      ui.notify("Settings saved.")

  return ui.card(
    ui.field("Notification email", f["admin_email"], "New sign-ups, requests, uploads and consultation requests are emailed here."),
    ui.field("Payment instructions (shown on the client's Billing page)", f["payment_instructions"]),
    ui.field("Note above the consultation request form", f["consultation_note"]),
    ui.field("Website footer", f["footer_text"]),
    ui.field("Calendly booking link", f["calendly_url"],
             "Clients book from this calendar in their console. Leave blank to use the 'suggest times' form only. "
             "For meeting times, links and cancellations in this portal, add your Calendly personal access token "
             "in the Anvil editor under App Secrets, named calendly_token, then use Sync with Calendly on the "
             "Consultations tab."),
    ui.button("Save settings", save))
