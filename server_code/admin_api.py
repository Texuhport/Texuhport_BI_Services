"""Server functions for the admin portal. Every function starts with access.require_admin()."""
import anvil.server
import anvil.users
import anvil.tables as tables
from anvil.tables import app_tables

from . import access
from . import catalog
from . import client_api


def _user(user_id):
  u = app_tables.users.get_by_id(user_id)
  if u is None:
    raise Exception("That client no longer exists.")
  return u


def _client_summary(p):
  u = p["user"]
  return {"user_id": u.get_id() if u else None, "email": u["email"] if u else "",
          "business_name": p["business_name"] or "", "business_type": p["business_type"] or "",
          "contact_name": p["contact_name"] or "", "city": p["city"] or "", "status": p["status"],
          "created": p["created"]}


def _activity_dict(a):
  u = a["user"]
  return {"id": a.get_id(), "user_id": u.get_id() if u else None,
          "who": access.client_label(u) if u else "Admin", "action": a["action"], "detail": a["detail"] or "",
          "by_admin": bool(a["by_admin"]), "seen": bool(a["seen"]), "created": a["created"]}


# ---------- dashboard ----------

@anvil.server.callable
def admin_dashboard():
  access.require_admin()
  catalog.ensure_seeded()
  return {
    "pending": len(app_tables.profiles.search(status=access.PENDING)),
    "open_requests": len([r for r in app_tables.requests.search() if r["status"] != "Done"]),
    "consult_requests": len(app_tables.consultations.search(status="Requested")),
    "unseen": len(app_tables.activity.search(seen=False)),
    "unpaid": len([i for i in app_tables.invoices.search() if i["status"] in ("Sent", "Overdue")]),
    "recent": [_activity_dict(a) for a in app_tables.activity.search(tables.order_by("created", ascending=False))[:15]],
  }


# ---------- clients ----------

@anvil.server.callable
def admin_list_clients(status=None):
  access.require_admin()
  rows = app_tables.profiles.search(tables.order_by("created", ascending=False))
  return [_client_summary(p) for p in rows if not status or p["status"] == status]


@anvil.server.callable
def admin_get_client(user_id):
  access.require_admin()
  u = _user(user_id)
  p = access.get_profile(u)
  profile = client_api.profile_dict(p) if p else {}
  if p:
    profile["admin_notes"] = p["admin_notes"] or ""
    profile["created"] = p["created"]
    profile["approved_at"] = p["approved_at"]
    ref = p["referred_by"]
    profile["referred_by_id"] = ref.get_id() if ref else None
    profile["referred_by_label"] = access.client_label(ref) if ref else ""
  referrals = [{"user_id": x["user"].get_id(), "label": access.client_label(x["user"])}
               for x in app_tables.profiles.search(referred_by=u) if x["user"]]
  acceptances = [{"title": a["agreement"]["title"] if a["agreement"] else "(deleted)", "version": a["version"],
                  "signed_name": a["signed_name"], "accepted_at": a["accepted_at"]}
                 for a in app_tables.acceptances.search(tables.order_by("accepted_at", ascending=False), user=u)]
  return {
    "user_id": user_id, "email": u["email"], "signed_up": u["signed_up"], "last_login": u["last_login"],
    "profile": profile,
    "consultations": [client_api._consult_dict(c) for c in app_tables.consultations.search(tables.order_by("created", ascending=False), user=u)],
    "requests": [client_api._request_dict(r) for r in app_tables.requests.search(tables.order_by("created", ascending=False), user=u)],
    "uploads": [client_api._upload_dict(x) for x in app_tables.uploads.search(tables.order_by("created", ascending=False), user=u)],
    "acceptances": acceptances,
    "subscriptions": [client_api._sub_dict(s) for s in app_tables.subscriptions.search(tables.order_by("started", ascending=False), user=u)],
    "invoices": [client_api._invoice_dict(i) for i in app_tables.invoices.search(tables.order_by("issued", ascending=False), user=u)],
    "activity": [_activity_dict(a) for a in app_tables.activity.search(tables.order_by("created", ascending=False), user=u)[:30]],
    "referrals": referrals,
    "testimonials": [catalog.testimonial_dict(t) for t in app_tables.testimonials.search(user=u)],
  }


@anvil.server.callable
def admin_client_choices():
  """Every client as (label, user_id), for pickers such as 'referred by' or a testimonial's client."""
  access.require_admin()
  return sorted([(access.client_label(p["user"]), p["user"].get_id())
                 for p in app_tables.profiles.search() if p["user"] is not None])


@anvil.server.callable
def admin_set_status(user_id, status, note=""):
  access.require_admin()
  u = _user(user_id)
  p = access.get_profile(u)
  if p is None:
    p = app_tables.profiles.add_row(user=u, created=access.now(), intake={})
  p["status"] = status
  p["reviewed_at"] = access.now()
  if status == access.APPROVED and p["approved_at"] is None:
    p["approved_at"] = access.now()  # the first approval only; used for 'days since approved'

  access.log(u, "Profile " + status, note, by_admin=True)
  if status == access.APPROVED:
    access.notify_client(u, "Your Texuhport BI account is approved",
                         "Good news: your account is approved. You can now upload files, view billing and use your full console."
                         + ("\n\n" + note if note else ""))
  elif status == access.REJECTED:
    access.notify_client(u, "About your Texuhport BI account",
                         "Your account couldn't be approved yet." + ("\n\n" + note if note else ""))


@anvil.server.callable
def admin_save_profile(user_id, data):
  access.require_admin()
  u = _user(user_id)
  p = access.get_profile(u)
  if p is None:
    p = app_tables.profiles.add_row(user=u, status=access.PENDING, created=access.now(), intake={})
  data = dict(data or {})
  client_api.apply_profile(p, {k: v for k, v in data.items()
                               if k in client_api.PROFILE_FIELDS + client_api.DATA_FIELDS + ["goals"]})
  if "admin_notes" in data:
    p["admin_notes"] = data["admin_notes"] or ""
  if "heard_about" in data:
    p["heard_about"] = data["heard_about"] or ""
  if "referred_by_name" in data:
    p["referred_by_name"] = str(data["referred_by_name"] or "").strip()
  if "referred_by_id" in data:
    ref = app_tables.users.get_by_id(data["referred_by_id"]) if data["referred_by_id"] else None
    if ref == u:
      raise Exception("A client can't refer themselves.")
    p["referred_by"] = ref
  access.log(u, "Profile edited by admin", "", by_admin=True)


# ---------- requests ----------

@anvil.server.callable
def admin_list_requests(status=None):
  access.require_admin()
  out = []
  for r in app_tables.requests.search(tables.order_by("created", ascending=False)):
    if status == "Not done" and r["status"] == "Done":
      continue
    if status and status != "Not done" and r["status"] != status:
      continue
    d = client_api._request_dict(r)
    d["user_id"] = r["user"].get_id() if r["user"] else None
    d["who"] = access.client_label(r["user"]) if r["user"] else ""
    out.append(d)
  return out


@anvil.server.callable
def admin_update_request(request_id, status, response):
  access.require_admin()
  r = access.must(app_tables.requests.get_by_id(request_id))
  changed = (response or "") != (r["response"] or "")
  if status == "Done" and r["status"] != "Done":
    r["closed_at"] = access.now()
  elif status != "Done":
    r["closed_at"] = None
  r.update(status=status, response=response or "", updated=access.now())
  access.log(r["user"], "Request updated", "{} → {}".format(r["subject"], status), by_admin=True)
  if changed and response:
    access.notify_client(r["user"], "Reply to your request: " + r["subject"], response)


# ---------- consultations ----------

@anvil.server.callable
def admin_list_consultations(status=None):
  access.require_admin()
  out = []
  for c in app_tables.consultations.search(tables.order_by("created", ascending=False)):
    if status and c["status"] != status:
      continue
    d = client_api._consult_dict(c)
    d["user_id"] = c["user"].get_id() if c["user"] else None
    d["who"] = access.client_label(c["user"]) if c["user"] else ""
    out.append(d)
  return out


@anvil.server.callable
def admin_update_consultation(consult_id, status, scheduled_at, location, admin_note, meeting_type=None,
                              duration_min=None):
  access.require_admin()
  c = access.must(app_tables.consultations.get_by_id(consult_id))
  was = c["status"]
  was_time = c["scheduled_at"]
  c.update(status=status, scheduled_at=scheduled_at, location=location or "", admin_note=admin_note or "")
  if meeting_type:
    c["meeting_type"] = meeting_type
  if duration_min not in (None, ""):
    c["duration_min"] = client_api._int_or_none(duration_min)
  access.log(c["user"], "Consultation " + status.lower(), c["topic"], by_admin=True)
  if status == "Confirmed" and scheduled_at and (was != "Confirmed" or was_time != scheduled_at):
    access.notify_client(c["user"], "Consultation confirmed: " + c["topic"],
                         "Your consultation is booked for {}.\n{}\n{}".format(
                           scheduled_at.strftime("%A %d %B %Y at %I:%M %p"), location or "", admin_note or ""))


# ---------- files ----------

@anvil.server.callable
def admin_download_upload(upload_id):
  access.require_admin()
  return access.must(app_tables.uploads.get_by_id(upload_id))["file"]


@anvil.server.callable
def admin_share_files(user_id, files, description):
  access.require_admin()
  u = _user(user_id)
  names = []
  for f in files or []:
    app_tables.uploads.add_row(user=u, file=f, filename=f.name, category="From Texuhport BI",
                               description=description or "", size_kb=round(len(f.get_bytes()) / 1024.0, 1),
                               shared_by_admin=True, created=access.now())
    names.append(f.name)
  if names:
    access.log(u, "Files shared with client", ", ".join(names), by_admin=True)
    access.notify_client(u, "New files in your console", "I've shared: " + ", ".join(names))


@anvil.server.callable
def admin_delete_upload(upload_id):
  access.require_admin()
  x = app_tables.uploads.get_by_id(upload_id)
  if x:
    access.log(x["user"], "File deleted by admin", x["filename"], by_admin=True)
    x.delete()


# ---------- subscriptions & invoices ----------

SUB_FIELDS = ["name", "amount", "frequency", "status", "started", "ends", "notes"]
INV_FIELDS = ["number", "description", "amount", "tax", "issued", "due", "status", "paid_on", "payment_method",
              "item_type", "item_key", "item_name", "discount", "discount_reason"]
ITEM_TYPES = ["Package", "Service", "Subscription", "Other"]


@anvil.server.callable
def admin_invoice_items(user_id=None):
  """What an invoice can be for: the catalogue's packages and services, plus the client's subscriptions.
  Each option's value is 'Type|key|name'."""
  access.require_admin()
  catalog.ensure_seeded()
  out = []
  for r in app_tables.packages.search(tables.order_by("sort")):
    out.append(("Package: " + (r["name"] or ""), "Package|{}|{}".format(r["key"] or "", r["name"] or "")))
  for r in app_tables.services.search(tables.order_by("sort")):
    out.append(("Service: " + (r["name"] or ""), "Service|{}|{}".format(r["key"] or "", r["name"] or "")))
  if user_id:
    u = app_tables.users.get_by_id(user_id)
    if u is not None:
      for r in app_tables.subscriptions.search(user=u):
        out.append(("Subscription: " + (r["name"] or ""), "Subscription|{}|{}".format(r.get_id(), r["name"] or "")))
  out.append(("Something else", "Other||"))
  return out


@anvil.server.callable
def admin_save_subscription(user_id, sub_id, data):
  access.require_admin()
  u = _user(user_id)
  clean = {k: data.get(k) for k in SUB_FIELDS if k in data}
  if sub_id:
    s = access.must(app_tables.subscriptions.get_by_id(sub_id))
    s.update(**clean)
  else:
    s = app_tables.subscriptions.add_row(user=u, **clean)
  access.log(u, "Subscription saved", "{} ({})".format(s["name"], s["status"]), by_admin=True)


@anvil.server.callable
def admin_delete_subscription(sub_id):
  access.require_admin()
  s = app_tables.subscriptions.get_by_id(sub_id)
  if s:
    access.log(s["user"], "Subscription deleted", s["name"], by_admin=True)
    s.delete()


def _next_invoice_number():
  nums = []
  for i in app_tables.invoices.search():
    n = (i["number"] or "").replace("TBI-", "")
    if n.isdigit():
      nums.append(int(n))
  return "TBI-{:04d}".format((max(nums) if nums else 0) + 1)


@anvil.server.callable
def admin_save_invoice(user_id, invoice_id, data, file=None, remove_file=False):
  access.require_admin()
  u = _user(user_id)
  clean = {k: data.get(k) for k in INV_FIELDS if k in data}
  if "item" in data:
    parts = (str(data.get("item") or "") + "||").split("|")
    clean.update(item_type=parts[0] if parts[0] in ITEM_TYPES else "", item_key=parts[1], item_name=parts[2])
  if "discount" in clean:
    try:
      clean["discount"] = float(clean["discount"] or 0)
    except (TypeError, ValueError):
      clean["discount"] = 0.0
  if not clean.get("number"):
    clean["number"] = _next_invoice_number()
  if invoice_id:
    i = access.must(app_tables.invoices.get_by_id(invoice_id))
    was = i["status"]
    i.update(**clean)
  else:
    was = None
    i = app_tables.invoices.add_row(user=u, **clean)
  if file is not None:
    i["file"] = file
  elif remove_file:
    i["file"] = None
  access.log(u, "Invoice saved", "{} · ${:,.2f} · {}".format(i["number"], i["amount"] or 0, i["status"]), by_admin=True)
  if i["status"] == "Sent" and was != "Sent":
    access.notify_client(u, "New invoice " + i["number"],
                         "Invoice {} for ${:,.2f} is ready in your console.".format(i["number"], (i["amount"] or 0) + (i["tax"] or 0)))
  return i["number"]


@anvil.server.callable
def admin_delete_invoice(invoice_id):
  access.require_admin()
  i = app_tables.invoices.get_by_id(invoice_id)
  if i:
    access.log(i["user"], "Invoice deleted", i["number"], by_admin=True)
    i.delete()


@anvil.server.callable
def admin_list_invoices(status=None):
  access.require_admin()
  out = []
  for i in app_tables.invoices.search(tables.order_by("issued", ascending=False)):
    if status and i["status"] != status:
      continue
    d = client_api._invoice_dict(i)
    d["user_id"] = i["user"].get_id() if i["user"] else None
    d["who"] = access.client_label(i["user"]) if i["user"] else ""
    out.append(d)
  return out


# ---------- activity ----------

@anvil.server.callable
def admin_list_activity(only_unseen=False):
  access.require_admin()
  rows = app_tables.activity.search(tables.order_by("created", ascending=False))
  out = []
  for a in rows:
    if only_unseen and a["seen"]:
      continue
    out.append(_activity_dict(a))
    if len(out) >= 200:
      break
  return out


@anvil.server.callable
def admin_mark_seen(activity_ids=None):
  access.require_admin()
  if activity_ids:
    for aid in activity_ids:
      a = app_tables.activity.get_by_id(aid)
      if a:
        a["seen"] = True
  else:
    for a in app_tables.activity.search(seen=False):
      a["seen"] = True


# ---------- agreements ----------

@anvil.server.callable
def admin_list_agreements():
  access.require_admin()
  catalog.ensure_seeded()
  out = []
  for a in app_tables.agreements.search(tables.order_by("sort")):
    signed = len(set(x["user"].get_id() for x in app_tables.acceptances.search(agreement=a, version=a["version"]) if x["user"]))
    out.append({"id": a.get_id(), "title": a["title"], "version": a["version"], "body": a["body"] or "",
                "required": bool(a["required"]), "updated": a["updated"], "signed_current": signed})
  return out


@anvil.server.callable
def admin_save_agreement(agreement_id, title, body, required, new_version):
  access.require_admin()
  if agreement_id:
    a = access.must(app_tables.agreements.get_by_id(agreement_id))
    a.update(title=title, body=body, required=required, updated=access.now())
    if new_version:
      a["version"] = (a["version"] or 1) + 1
  else:
    n = len(app_tables.agreements.search())
    a = app_tables.agreements.add_row(key="custom-{}".format(n + 1), title=title, body=body, required=required,
                                      version=1, updated=access.now(), sort=n)
  access.log(None, "Agreement saved", "{} (version {})".format(a["title"], a["version"]), by_admin=True)


@anvil.server.callable
def admin_delete_agreement(agreement_id):
  access.require_admin()
  a = app_tables.agreements.get_by_id(agreement_id)
  if a:
    for x in app_tables.acceptances.search(agreement=a):
      x["agreement"] = None
    a.delete()


# ---------- settings ----------

SETTING_KEYS = ["admin_email", "payment_instructions", "footer_text", "consultation_note", "calendly_url"]


@anvil.server.callable
def admin_get_settings():
  access.require_admin()
  return {k: access.setting(k) for k in SETTING_KEYS}


@anvil.server.callable
def admin_save_settings(data):
  access.require_admin()
  for k in SETTING_KEYS:
    if k in data:
      access.set_setting(k, data[k] or "")
