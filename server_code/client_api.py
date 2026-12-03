"""Server functions for signed-in clients. Every function only ever touches the caller's own rows."""
import anvil.server
import anvil.users
import anvil.tables as tables
from anvil.tables import app_tables

from . import access
from . import catalog

MAX_FILE_MB = 20

PROFILE_FIELDS = ["business_name", "business_type", "contact_name", "phone", "address", "city", "website", "intake"]


# ---------- account ----------

def _whoami(user):
  if user is None:
    return None
  profile = access.get_profile(user)
  return {
    "email": user["email"],
    "name": (profile["contact_name"] if profile and profile["contact_name"] else "") or user["name"] or "",
    "role": user["role"] or access.CLIENT,
    "is_admin": access.is_admin(user),
    "status": profile["status"] if profile else None,
    "business_name": profile["business_name"] if profile else "",
  }


@anvil.server.callable
def whoami():
  return _whoami(anvil.users.get_user())


@anvil.server.callable
def get_signup_agreements():
  """The agreements a new client accepts when they create an account (readable without signing in)."""
  catalog.ensure_seeded()
  return [{"id": a.get_id(), "title": a["title"], "version": a["version"], "body": a["body"] or ""}
          for a in app_tables.agreements.search(tables.order_by("sort")) if a["required"]]


SIGNUP_REQUIRED = [("business_name", "business name"), ("business_type", "type of business"),
                   ("contact_name", "name"), ("city", "city"), ("website", "website")]


@anvil.server.callable
def sign_up(email, password, details, agreed):
  """Creates the account, signs the person in, saves their business profile and records the agreements."""
  email = (email or "").strip().lower()
  details = details or {}
  if "@" not in email or "." not in email.split("@")[-1]:
    raise Exception("Please enter a valid email address.")
  if len(password or "") < 8:
    raise Exception("Please choose a password of at least 8 characters.")
  for key, label in SIGNUP_REQUIRED:
    if not str(details.get(key) or "").strip():
      raise Exception("Please enter your {}.".format(label))
  if not agreed:
    raise Exception("Please agree to the Terms of Service and the Privacy & Data Handling policy.")

  try:
    user = anvil.users.signup_with_email(email, password, remember=True)
  except anvil.users.UserExists:
    raise Exception("There's already an account for {}. Please sign in instead.".format(email))
  except anvil.users.PasswordNotAcceptable as e:
    raise Exception("That password can't be used: {}".format(e))
  if user is None:
    raise Exception("Your account couldn't be created. Please try again.")

  user["role"] = access.CLIENT
  user["name"] = str(details.get("contact_name") or "").strip()
  catalog.ensure_seeded()
  profile = access.get_profile(user)
  if profile is None:
    profile = app_tables.profiles.add_row(user=user, status=access.PENDING, created=access.now(), intake={})
  profile.update(business_name=str(details.get("business_name") or "").strip(),
                 business_type=str(details.get("business_type") or ""),
                 contact_name=str(details.get("contact_name") or "").strip(),
                 city=str(details.get("city") or "").strip(),
                 phone=str(details.get("phone") or "").strip(),
                 address=str(details.get("address") or "").strip(),
                 website=str(details.get("website") or "").strip())

  signed_name = profile["contact_name"]
  titles = []
  for a in app_tables.agreements.search(required=True):
    app_tables.acceptances.add_row(user=user, agreement=a, version=a["version"], signed_name=signed_name,
                                   accepted_at=access.now())
    titles.append("{} (version {})".format(a["title"], a["version"]))
  access.log(user, "Signed up", "{} · {}".format(profile["business_name"], profile["business_type"]))
  if titles:
    access.log(user, "Agreed at sign-up", ", ".join(titles))
  access.notify_admin("New sign-up: " + profile["business_name"],
                      "{} ({}) from {} created an account and is waiting for approval.\n"
                      "Business type: {}\nPhone: {}\nWebsite: {}".format(
                        profile["business_name"], email, profile["city"], profile["business_type"],
                        profile["phone"] or "not given", profile["website"]))
  return _whoami(user)


@anvil.server.callable(require_user=True)
def ensure_profile():
  """Called after every sign-in. Creates the business profile the first time."""
  user = access.current_user()
  catalog.ensure_seeded()
  if not access.is_admin(user) and access.get_profile(user) is None:
    app_tables.profiles.add_row(user=user, status=access.PENDING, created=access.now(), intake={})
    access.log(user, "Signed up", user["email"])
    access.notify_admin("New sign-up", "{} created an account and is waiting for approval.".format(user["email"]))
  return _whoami(user)


@anvil.server.callable(require_user=True)
def get_profile():
  user = access.current_user()
  p = access.get_profile(user)
  if p is None:
    return {}
  d = {k: p[k] for k in PROFILE_FIELDS}
  d["intake"] = dict(p["intake"] or {})
  d["status"] = p["status"]
  return d


@anvil.server.callable(require_user=True)
def save_profile(data):
  user = access.current_user()
  p = access.get_profile(user)
  if p is None:
    p = app_tables.profiles.add_row(user=user, status=access.PENDING, created=access.now(), intake={})
  clean = {k: data.get(k) for k in PROFILE_FIELDS if k in data}
  if not (clean.get("business_name") or "").strip():
    raise Exception("Please enter your business name.")
  p.update(**clean)
  if p["status"] == access.REJECTED:
    p["status"] = access.PENDING
  access.log(user, "Updated business profile", clean.get("business_name", ""))
  return get_profile()


# ---------- overview ----------

@anvil.server.callable(require_user=True)
def get_overview():
  user = access.current_user()
  upcoming = [c for c in app_tables.consultations.search(tables.order_by("created", ascending=False), user=user)
              if c["status"] in ("Requested", "Confirmed")]
  open_requests = [r for r in app_tables.requests.search(user=user) if r["status"] != "Done"]
  unpaid = [i for i in app_tables.invoices.search(user=user) if i["status"] in ("Sent", "Overdue")]
  to_sign = [a for a in list_agreements() if a["needs_signature"]]
  return {
    "consultations": [_consult_dict(c) for c in upcoming[:3]],
    "open_requests": len(open_requests),
    "unpaid": [_invoice_dict(i) for i in unpaid],
    "to_sign": to_sign,
  }


# ---------- consultations ----------

def _fmt_time(t):
  # Times arrive in the client's own time zone, so they are stored as they were chosen.
  return t.strftime("%a %d %b %Y, %I:%M %p")


def _consult_dict(c):
  p = c["preferred_times"]
  return {"id": c.get_id(), "topic": c["topic"], "meeting_type": c["meeting_type"],
          "preferred_times": [str(t) for t in p] if isinstance(p, list) else [],
          "calendly": isinstance(p, dict) and bool(p.get("calendly_event")), "notes": c["notes"] or "",
          "status": c["status"], "scheduled_at": c["scheduled_at"], "location": c["location"] or "",
          "admin_note": c["admin_note"] or "", "created": c["created"]}


@anvil.server.callable(require_user=True)
def list_my_consultations():
  user = access.current_user()
  return [_consult_dict(c) for c in app_tables.consultations.search(tables.order_by("created", ascending=False), user=user)]


@anvil.server.callable(require_user=True)
def request_consultation(topic, meeting_type, preferred_times, notes):
  user = access.current_user()
  times = [t for t in (preferred_times or []) if t]
  if not topic:
    raise Exception("Please choose what you'd like to talk about.")
  if not times:
    raise Exception("Please suggest at least one time.")
  app_tables.consultations.add_row(user=user, topic=topic, meeting_type=meeting_type or "Video call",
                                   preferred_times=[_fmt_time(t) for t in times], notes=notes or "",
                                   status="Requested", created=access.now())
  access.log(user, "Requested a consultation", topic)
  access.notify_admin("Consultation request", "{} asked for a consultation about: {}\nPreferred times: {}".format(
    access.client_label(user), topic, ", ".join(_fmt_time(t) for t in times)))


@anvil.server.callable(require_user=True)
def cancel_consultation(consult_id):
  user = access.current_user()
  c = access.owned_row(app_tables.consultations, consult_id, user)
  c["status"] = "Cancelled"
  access.log(user, "Cancelled a consultation", c["topic"])
  access.notify_admin("Consultation cancelled", "{} cancelled: {}".format(access.client_label(user), c["topic"]))


# ---------- requests ----------

def _request_dict(r):
  return {"id": r.get_id(), "kind": r["kind"], "subject": r["subject"], "message": r["message"] or "",
          "status": r["status"], "response": r["response"] or "", "created": r["created"], "updated": r["updated"]}


@anvil.server.callable(require_user=True)
def list_my_requests():
  user = access.current_user()
  return [_request_dict(r) for r in app_tables.requests.search(tables.order_by("created", ascending=False), user=user)]


@anvil.server.callable(require_user=True)
def create_request(kind, subject, message):
  user = access.current_user()
  if not (subject or "").strip():
    raise Exception("Please add a subject.")
  app_tables.requests.add_row(user=user, kind=kind or "Question", subject=subject.strip(), message=message or "",
                              status="Open", created=access.now(), updated=access.now())
  access.log(user, "Sent a request", "{}: {}".format(kind, subject))
  access.notify_admin("New request: " + subject, "{} sent a {} request.\n\n{}".format(
    access.client_label(user), (kind or "").lower(), message or ""))


# ---------- documents & data ----------

def _upload_dict(u):
  return {"id": u.get_id(), "filename": u["filename"], "category": u["category"], "description": u["description"] or "",
          "size_kb": u["size_kb"] or 0, "shared_by_admin": bool(u["shared_by_admin"]), "created": u["created"]}


@anvil.server.callable(require_user=True)
def list_my_uploads():
  user = access.current_user()
  return [_upload_dict(u) for u in app_tables.uploads.search(tables.order_by("created", ascending=False), user=user)]


@anvil.server.callable(require_user=True)
def upload_files(files, category, description):
  user = access.current_user()
  access.require_approved(user)
  names = []
  for f in files or []:
    size_kb = round(len(f.get_bytes()) / 1024.0, 1)
    if size_kb > MAX_FILE_MB * 1024:
      raise Exception("{} is larger than {} MB. Please split it or contact me.".format(f.name, MAX_FILE_MB))
    app_tables.uploads.add_row(user=user, file=f, filename=f.name, category=category or "Other",
                               description=description or "", size_kb=size_kb, shared_by_admin=False,
                               created=access.now())
    names.append(f.name)
  if names:
    access.log(user, "Uploaded files", ", ".join(names))
    access.notify_admin("New files uploaded", "{} uploaded: {}".format(access.client_label(user), ", ".join(names)))
  return len(names)


@anvil.server.callable(require_user=True)
def download_upload(upload_id):
  user = access.current_user()
  u = access.owned_row(app_tables.uploads, upload_id, user)
  return u["file"]


@anvil.server.callable(require_user=True)
def delete_upload(upload_id):
  user = access.current_user()
  u = access.owned_row(app_tables.uploads, upload_id, user)
  if u["shared_by_admin"] and not access.is_admin(user):
    raise Exception("Files shared with you can't be deleted here.")
  name = u["filename"]
  u.delete()
  access.log(user, "Deleted a file", name)


# ---------- agreements ----------

@anvil.server.callable(require_user=True)
def list_agreements():
  user = access.current_user()
  catalog.ensure_seeded()
  out = []
  for a in app_tables.agreements.search(tables.order_by("sort")):
    accepted = [x for x in app_tables.acceptances.search(tables.order_by("accepted_at", ascending=False),
                                                       user=user, agreement=a)]
    last = accepted[0] if accepted else None
    current = last is not None and last["version"] == a["version"]
    out.append({"id": a.get_id(), "title": a["title"], "version": a["version"], "body": a["body"] or "",
                "required": bool(a["required"]),
                "accepted_version": last["version"] if last else None,
                "accepted_at": last["accepted_at"] if last else None,
                "signed_name": last["signed_name"] if last else "",
                "needs_signature": bool(a["required"]) and not current})
  return out


@anvil.server.callable(require_user=True)
def accept_agreement(agreement_id, signed_name):
  user = access.current_user()
  a = app_tables.agreements.get_by_id(agreement_id)
  if a is None:
    raise Exception("That agreement no longer exists.")
  if not (signed_name or "").strip():
    raise Exception("Please type your full name to sign.")
  app_tables.acceptances.add_row(user=user, agreement=a, version=a["version"], signed_name=signed_name.strip(),
                                 accepted_at=access.now())
  access.log(user, "Signed an agreement", "{} (version {})".format(a["title"], a["version"]))


# ---------- billing ----------

def _invoice_dict(i):
  return {"id": i.get_id(), "number": i["number"] or "", "description": i["description"] or "",
          "amount": i["amount"] or 0, "tax": i["tax"] or 0, "issued": i["issued"], "due": i["due"],
          "status": i["status"] or "", "paid_on": i["paid_on"], "payment_method": i["payment_method"] or "",
          "has_file": i["file"] is not None}


def _sub_dict(s):
  return {"id": s.get_id(), "name": s["name"], "amount": s["amount"] or 0, "frequency": s["frequency"] or "",
          "status": s["status"] or "", "started": s["started"], "ends": s["ends"], "notes": s["notes"] or ""}


@anvil.server.callable(require_user=True)
def get_billing():
  user = access.current_user()
  return {
    "subscriptions": [_sub_dict(s) for s in app_tables.subscriptions.search(tables.order_by("started", ascending=False), user=user)],
    "invoices": [_invoice_dict(i) for i in app_tables.invoices.search(tables.order_by("issued", ascending=False), user=user)
                 if i["status"] != "Draft"],
    "payment_instructions": access.setting("payment_instructions"),
  }


@anvil.server.callable(require_user=True)
def download_invoice(invoice_id):
  user = access.current_user()
  i = access.owned_row(app_tables.invoices, invoice_id, user)
  if i["status"] == "Draft" and not access.is_admin(user):
    raise Exception("That invoice isn't ready yet.")
  return i["file"]


@anvil.server.callable(require_user=True)
def get_contact_settings():
  access.current_user()
  return {"consultation_note": access.setting("consultation_note"), "calendly_url": access.setting("calendly_url")}
