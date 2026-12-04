"""Client console: everything a signed-in client does with Texuhport BI."""
from anvil import *
import anvil.server
import anvil.media

from . import state
from . import ui

TABS = [
  ("overview", "Overview"),
  ("business", "My business"),
  ("consultations", "Consultations"),
  ("requests", "Requests"),
  ("files", "Documents & data"),
  ("agreements", "Agreements"),
  ("billing", "Billing"),
]

BUSINESS_TYPES = [
  "Car dealerships", "Real estate agents & brokerages", "Restaurants, bars, cafes & bakeries",
  "Event spaces, arenas & churches", "Retail stores", "Makers, manufacturers & industry",
  "Mechanics, tailors, drycleaners, landscapers & contractors", "Gyms, yoga, pilates & fitness studios",
  "Salons & spas", "Health & wellness clinics", "Professional services", "Logistics, warehousing & wholesale",
  "Hotels & hospitality", "Daycares, tutoring, music & dance schools", "Other",
]

SYSTEMS = ["Point of sale (POS)", "Booking or scheduling", "E-commerce / online store", "Accounting",
           "CRM / customer list", "HR or payroll", "Inventory", "Spreadsheets", "Social media", "Website analytics"]

# Must match client_api.HEARD_ABOUT on the server.
HEARD_ABOUT = ["Instagram", "Facebook", "LinkedIn", "TikTok", "Google search", "Google Maps", "Poster or flyer",
               "Referral from a client or friend", "Event or networking", "Walked by", "Other"]
GOOGLE_PROFILE = ["Yes", "No", "Not sure"]


def google_value(v):
  """True/False/None as the Yes/No/Not sure choice."""
  return "Yes" if v is True else "No" if v is False else None


REQUEST_KINDS = ["Question", "Service enquiry", "Change to my service", "Update my store information", "Billing", "Other"]
UPLOAD_KINDS = ["Data export / CSV", "Report or document", "Contract or form", "Other"]
MEETING_TYPES = ["Video call", "Phone call", "In person"]


def console_page(tab="overview", **kw):
  u = state.refresh_user()
  page = ColumnPanel()
  if not u:
    page.add_component(ui.card(ui.text("Your session has ended. Please sign in again."),
                               ui.button("Sign in", lambda: state.sign_in())))
    return page
  page.add_component(ui.account_bar("console"))
  page.add_component(ui.h1("Welcome{}".format(", " + u["name"] if u.get("name") else "")))
  if u.get("business_name"):
    page.add_component(ui.muted(u["business_name"]))
  banner = _status_banner(u)
  if banner is not None:
    page.add_component(banner)
  page.add_component(ui.tabs(TABS, tab, lambda k: state.go("console", tab=k)))
  builder = {
    "overview": overview_tab, "business": business_tab, "consultations": consultations_tab,
    "requests": requests_tab, "files": files_tab, "agreements": agreements_tab, "billing": billing_tab,
  }.get(tab, overview_tab)
  page.add_component(builder())
  return page


def _status_banner(u):
  status = (u or {}).get("status")
  if u.get("is_admin"):
    return ui.card(ui.text("You're signed in as the administrator. This is how the console looks to clients."),
                   ui.link("Go to the admin portal", lambda: state.go("admin")), role="banner-ok")
  if status == "pending":
    return ui.card(
      ui.text("Your account is waiting for approval.", bold=True),
      ui.text("While you wait, fill in your business profile, sign the agreements and request a consultation. "
              "Uploads and billing open once you're approved."), role="banner-warn")
  if status == "rejected":
    return ui.card(ui.text("Your account couldn't be approved yet.", bold=True),
                   ui.text("Check your email for details, update your business profile, and it will be reviewed again."),
                   role="banner-warn")
  return None


def _locked(message="This section opens once your account is approved."):
  return ui.card(ui.text(message), ui.link("Complete your business profile", lambda: state.go("console", tab="business")))


# ---------- overview ----------

def overview_tab():
  ok, d = ui.call("get_overview")
  if not ok:
    return ColumnPanel()
  cards = []
  if d["consultations"]:
    c = d["consultations"][0]
    when = ui.fmt_dt(c["scheduled_at"]) if c["scheduled_at"] else "Waiting for confirmation"
    cards.append(ui.card(ui.text("Next consultation", role="section-title"), ui.text(c["topic"]),
                         ui.time_label(when), ui.link("View consultations", lambda: state.go("console", tab="consultations"))))
  else:
    cards.append(ui.card(ui.text("Consultations", role="section-title"), ui.text("Nothing booked yet."),
                         ui.button("Book a consultation", lambda: state.go("console", tab="consultations"))))
  cards.append(ui.card(ui.text("Requests", role="section-title"),
                       ui.text("{} open".format(d["open_requests"])),
                       ui.link("Send a request", lambda: state.go("console", tab="requests"))))
  sign = d["to_sign"]
  cards.append(ui.card(ui.text("Agreements", role="section-title"),
                       ui.text("{} to sign".format(len(sign)) if sign else "All signed"),
                       ui.link("View agreements", lambda: state.go("console", tab="agreements"))))
  unpaid = d["unpaid"]
  total = sum((i["amount"] or 0) + (i["tax"] or 0) for i in unpaid)
  cards.append(ui.card(ui.text("Billing", role="section-title"),
                       ui.money_label(ui.fmt_money(total) + " due") if unpaid else ui.text("Nothing due"),
                       ui.link("View billing", lambda: state.go("console", tab="billing"))))
  return ui.grid(cards, width=250)


# ---------- my business ----------

def business_tab():
  ok, p = ui.call("get_profile")
  if not ok:
    return ColumnPanel()
  f = {
    "business_name": ui.textbox(p.get("business_name"), "Your business name"),
    "business_type": ui.dropdown(BUSINESS_TYPES, p.get("business_type")),
    "contact_name": ui.textbox(p.get("contact_name"), "Your full name"),
    "phone": ui.textbox(p.get("phone"), "Phone number", "tel"),
    "address": ui.textbox(p.get("address"), "Street address"),
    "city": ui.textbox(p.get("city"), "e.g. Etobicoke"),
    "website": ui.textbox(p.get("website"), "Optional"),
    "has_google_profile": ui.dropdown(GOOGLE_PROFILE, google_value(p.get("has_google_profile")), "Choose…"),
  }
  employees = ui.numberbox(p.get("employees"), "Number of employees")
  locations = ui.numberbox(p.get("locations"), "Number of locations")
  boxes = [CheckBox(text=s, checked=s in (p.get("systems") or [])) for s in SYSTEMS]
  other_systems = ui.textbox(p.get("other_systems"), "Anything else, e.g. the names of your POS or booking software")
  goals = ui.textarea(p.get("goals"), "What would you most like to learn from your data?")

  page = ColumnPanel()
  page.add_component(ui.card(
    ui.h2("Business details"),
    ui.field("Business name", f["business_name"]),
    ui.field("Type of business", f["business_type"]),
    ui.field("Your name", f["contact_name"]),
    ui.field("Phone", f["phone"]),
    ui.field("Address", f["address"]),
    ui.field("City", f["city"]),
    ui.field("Website (optional)", f["website"]),
    ui.field("Google Business Profile", f["has_google_profile"],
             "The listing that shows your business on Google Maps and in search.")))
  sys_panel = ColumnPanel()
  for b in boxes:
    sys_panel.add_component(b)
  page.add_component(ui.card(
    ui.h2("About your data"),
    ui.field("Employees", employees), ui.field("Locations", locations),
    ui.field("Systems you use", sys_panel), ui.field("Other systems", other_systems),
    ui.field("Your goals", goals)))

  def save():
    data = {k: ui.value_of(c) for k, c in f.items()}
    data.update(employees=employees.text, locations=locations.text, systems=[b.text for b in boxes if b.checked],
                other_systems=other_systems.text, goals=goals.text)
    ok, _ = ui.call("save_profile", data)
    if ok:
      state.refresh_user()
      ui.notify("Saved.")

  page.add_component(ui.button("Save business profile", save))
  return page


# ---------- consultations ----------

def consultations_tab():
  ok, items = ui.call("list_my_consultations")
  ok2, settings = ui.call("get_contact_settings")
  page = ColumnPanel()

  topic = ui.dropdown(["Data Readiness Assessment", "A specific service", "A package", "General question"])
  detail = ui.textbox("", "Which service or package? (optional)")
  mtype = ui.dropdown(MEETING_TYPES, "Video call")
  times = [ui.datebox(None, with_time=True) for _ in range(3)]
  notes = ui.textarea("", "Anything I should know before we talk?")

  def submit():
    t = topic.selected_value
    if detail.text:
      t = "{}: {}".format(t or "Consultation", detail.text)
    ok, _ = ui.call("request_consultation", t, mtype.selected_value, [x.date for x in times if x.date], notes.text)
    if ok:
      ui.notify("Request sent. I'll confirm a time by email.")
      state.go("console", tab="consultations")

  calendly_url = (settings or {}).get("calendly_url") if ok2 else ""
  if calendly_url:
    from . import calendly_embed

    def booked(info):
      when = ui.fmt_dt(info["scheduled_at"]) if info.get("scheduled_at") else "the time you chose"
      alert("You're booked for {}. Calendly has emailed you the details.".format(when), title="Consultation booked")
      state.go("console", tab="consultations")

    u = state.user or {}
    page.add_component(ui.card(
      ui.h2("Book a consultation"),
      ui.muted("Pick a time that suits you. Your name and email are filled in for you."),
      calendly_embed.calendar(calendly_url, u.get("name"), u.get("email"), booked)))

  form = ui.card(ui.h2("Can't find a time that works?" if calendly_url else "Request a consultation"))
  if calendly_url:
    form.add_component(ui.muted("Suggest up to three times instead and I'll confirm one by email."))
  elif ok2 and settings.get("consultation_note"):
    form.add_component(ui.muted(settings["consultation_note"]))
  form.add_component(ui.field("What would you like to talk about?", topic))
  form.add_component(ui.field("Details", detail))
  form.add_component(ui.field("How should we meet?", mtype))
  for i, t in enumerate(times):
    form.add_component(ui.field("Preferred time {}".format(i + 1), t, "Optional" if i else None))
  form.add_component(ui.field("Notes", notes))
  form.add_component(ui.button("Send request", submit))
  page.add_component(form)

  page.add_component(ui.h2("Your consultations"))
  if not ok or not items:
    page.add_component(ui.muted("No consultations yet."))
  for c in items or []:
    card = ui.card(ui.row(ui.text(c["topic"], bold=True), ui.status_pill(c["status"])),
                   ui.muted("{} · requested {}".format(c["meeting_type"], ui.fmt_date(c["created"]))))
    if c["scheduled_at"]:
      card.add_component(ui.row(ui.text("Booked for:"), ui.time_label(ui.fmt_dt(c["scheduled_at"]))))
    elif c.get("calendly"):
      card.add_component(ui.muted("Booked on Calendly. Check your email for the time and meeting link."))
    elif c["preferred_times"]:
      card.add_component(ui.muted("You suggested: " + "; ".join(str(t) for t in c["preferred_times"])))
    if c["location"]:
      card.add_component(ui.text("Where: " + c["location"]))
    if c["admin_note"]:
      card.add_component(ui.text(c["admin_note"]))
    if c["status"] in ("Requested", "Confirmed"):
      card.add_component(ui.link("Cancel this consultation", lambda c=c: _cancel(c)))
    page.add_component(card)
  return page


def _cancel(c):
  if confirm("Cancel this consultation?"):
    ok, _ = ui.call("cancel_consultation", c["id"])
    if ok:
      state.go("console", tab="consultations")


# ---------- requests ----------

def requests_tab():
  ok, items = ui.call("list_my_requests")
  page = ColumnPanel()
  kind = ui.dropdown(REQUEST_KINDS, "Question")
  subject = ui.textbox("", "Subject")
  message = ui.textarea("", "Your message", 140)

  def send():
    ok, _ = ui.call("create_request", kind.selected_value, subject.text, message.text)
    if ok:
      ui.notify("Sent. You'll get a reply here and by email.")
      state.go("console", tab="requests")

  page.add_component(ui.card(ui.h2("Send a request"),
                             ui.muted("Questions, changes to a service, updates to your store information, anything."),
                             ui.field("Type", kind), ui.field("Subject", subject), ui.field("Message", message),
                             ui.button("Send", send)))
  page.add_component(ui.h2("Your requests"))
  if not ok or not items:
    page.add_component(ui.muted("No requests yet."))
  for r in items or []:
    card = ui.card(ui.row(ui.text(r["subject"], bold=True), ui.status_pill(r["status"])),
                   ui.muted("{} · {}".format(r["kind"], ui.fmt_dt(r["created"]))), ui.text(r["message"]))
    if r["response"]:
      card.add_component(ui.card(ui.text("Reply", bold=True), ui.text(r["response"]), role="banner-ok"))
    page.add_component(card)
  return page


# ---------- documents & data ----------

def files_tab():
  if not state.is_approved():
    return _locked("Uploading files opens once your account is approved.")
  ok, items = ui.call("list_my_uploads")
  page = ColumnPanel()
  category = ui.dropdown(UPLOAD_KINDS, "Data export / CSV")
  desc = ui.textbox("", "What is this? e.g. 'POS sales Jan–Dec 2026'")
  loader = FileLoader(text="Choose files", multiple=True, role="raised")
  chosen = ui.muted("No files chosen")
  loader.set_event_handler("change", lambda **e: setattr(chosen, "text", ", ".join(str(f.name) for f in loader.files) or "No files chosen"))

  def upload():
    files = list(loader.files or [])
    if not files:
      alert("Choose at least one file first.")
      return
    with Notification("Uploading…"):
      ok, n = ui.call("upload_files", files, category.selected_value, desc.text)
    if ok:
      ui.notify("{} file(s) uploaded.".format(n))
      state.go("console", tab="files")

  page.add_component(ui.card(
    ui.h2("Upload documents and data"),
    ui.text("CSV and Excel exports, reports, contracts or anything else I need for your project. Up to 20 MB per file."),
    ui.card(ui.text("Before uploading customer or employee information", bold=True),
            ui.text("Please remove names, emails and phone numbers where you can, or tell me first so I can set up "
                    "de-identification. Only you and I can see these files."), role="banner-warn"),
    ui.field("Type of file", category), ui.field("Description", desc), loader, chosen,
    ui.button("Upload", upload)))

  mine = [u for u in items or [] if not u["shared_by_admin"]]
  shared = [u for u in items or [] if u["shared_by_admin"]]
  page.add_component(ui.h2("Shared with you"))
  if not shared:
    page.add_component(ui.muted("Reports and deliverables I share with you will appear here."))
  for u in shared:
    page.add_component(_file_row(u, can_delete=False))
  page.add_component(ui.h2("Your uploads"))
  if not mine:
    page.add_component(ui.muted("Nothing uploaded yet."))
  for u in mine:
    page.add_component(_file_row(u, can_delete=True))
  return page


def _file_row(u, can_delete):
  def download():
    ok, media = ui.call("download_upload", u["id"])
    if ok and media:
      anvil.media.download(media)

  def delete():
    if confirm("Delete {}? This can't be undone.".format(u["filename"])):
      ok, _ = ui.call("delete_upload", u["id"])
      if ok:
        state.go("console", tab="files")

  return ui.card(
    ui.row(ui.text(u["filename"], bold=True), ui.status_pill(u["category"])),
    ui.muted("{} · {} KB · {}".format(u["description"] or "No description", u["size_kb"], ui.fmt_dt(u["created"]))),
    ui.row(ui.link("Download", download), ui.link("Delete", delete) if can_delete else None))


# ---------- agreements ----------

def agreements_tab():
  ok, items = ui.call("list_agreements")
  page = ColumnPanel()
  page.add_component(ui.text("Please read and sign these before we start work together."))
  for a in items or []:
    if a["needs_signature"]:
      status = ui.status_pill("Needs your signature" if not a["accepted_version"] else "Updated: please sign again")
    elif a["accepted_version"]:
      status = ui.status_pill("Signed {}".format(ui.fmt_date(a["accepted_at"])))
    else:
      status = ui.status_pill("Optional")
    page.add_component(ui.card(ui.row(ui.text(a["title"], bold=True), status),
                               ui.muted("Version {}".format(a["version"])),
                               ui.button("Read and sign" if a["needs_signature"] else "Read", lambda a=a: _sign(a),
                                         role="primary-color" if a["needs_signature"] else "raised")))
  return page


def _sign(a):
  panel = ColumnPanel()
  panel.add_component(ui.md(a["body"]))
  if not a["needs_signature"] and a["accepted_version"]:
    panel.add_component(ui.muted("You signed version {} as {} on {}.".format(
      a["accepted_version"], a["signed_name"], ui.fmt_dt(a["accepted_at"]))))
    alert(content=panel, title=a["title"], large=True)
    return
  agree = CheckBox(text="I have read and agree to this {}".format(a["title"]))
  name = ui.textbox(state.user.get("name") if state.user else "", "Type your full name to sign")
  panel.add_component(agree)
  panel.add_component(ui.field("Signature", name))
  panel.add_component(ui.row(
    ui.button("Cancel", lambda: panel.raise_event("x-close-alert", value=False), role="raised"),
    ui.button("Sign", lambda: panel.raise_event("x-close-alert", value=True)), align="right"))
  if alert(content=panel, title=a["title"], large=True, buttons=[]):
    if not agree.checked:
      alert("Please tick the box to confirm you agree.")
      return
    ok, _ = ui.call("accept_agreement", a["id"], name.text)
    if ok:
      ui.notify("Signed. Thank you.")
      state.go("console", tab="agreements")


# ---------- billing ----------

def billing_tab():
  if not state.is_approved():
    return _locked("Billing opens once your account is approved.")
  ok, d = ui.call("get_billing")
  if not ok:
    return ColumnPanel()
  page = ColumnPanel()
  page.add_component(ui.h2("Subscriptions"))
  if not d["subscriptions"]:
    page.add_component(ui.muted("No ongoing subscriptions."))
  for s in d["subscriptions"]:
    page.add_component(ui.card(
      ui.row(ui.text(s["name"], bold=True), ui.status_pill(s["status"])),
      ui.row(ui.money_label(ui.fmt_money(s["amount"])), ui.text("/ " + (s["frequency"] or "").lower())),
      ui.muted("Started {}{}".format(ui.fmt_date(s["started"]), " · ends " + ui.fmt_date(s["ends"]) if s["ends"] else "")),
      ui.text(s["notes"]) if s["notes"] else None))

  page.add_component(ui.h2("Invoices"))
  if not d["invoices"]:
    page.add_component(ui.muted("No invoices yet."))
  for i in d["invoices"]:
    page.add_component(_invoice_card(i))

  paid = [i for i in d["invoices"] if i["status"] == "Paid"]
  page.add_component(ui.h2("Payment history"))
  if not paid:
    page.add_component(ui.muted("No payments recorded yet."))
  for i in paid:
    page.add_component(ui.row(ui.text(ui.fmt_date(i["paid_on"])), ui.text(i["number"]),
                              ui.money_label(ui.fmt_money(i["amount"] + i["tax"])),
                              ui.muted(i["payment_method"])))
  if d["payment_instructions"]:
    page.add_component(ui.card(ui.text("How to pay", bold=True), ui.md(d["payment_instructions"]), role="banner-ok"))
  return page


def _invoice_card(i):
  def download():
    ok, media = ui.call("download_invoice", i["id"])
    if ok and media:
      anvil.media.download(media)
  total = (i["amount"] or 0) + (i["tax"] or 0)
  return ui.card(
    ui.row(ui.text(i["number"], bold=True), ui.status_pill(i["status"])),
    ui.text(i["description"]) if i["description"] else None,
    ui.row(ui.money_label(ui.fmt_money(total)),
           ui.muted("incl. {} HST".format(ui.fmt_money(i["tax"]))) if i["tax"] else None),
    ui.row(ui.muted("Issued {}".format(ui.fmt_date(i["issued"]))),
           ui.time_label("Due {}".format(ui.fmt_date(i["due"]))) if i["due"] and i["status"] != "Paid" else None),
    ui.link("Download PDF", download) if i["has_file"] else None)
