"""Shared server helpers: who is calling, what they may do, and the activity log.

Every server function that touches client data goes through these checks, so a
client can only ever see their own rows and only admins can see everyone's.
"""
import anvil.server
import anvil.users
import anvil.email
import anvil.tz
import anvil.tables as tables
from anvil.tables import app_tables
from datetime import datetime

from . import catalog_seed

ADMIN = "admin"
CLIENT = "client"

PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"


def now():
  return datetime.now(anvil.tz.tzutc())


def current_user():
  user = anvil.users.get_user()
  if user is None:
    raise anvil.users.AuthenticationFailed("Please sign in first.")
  if user["role"] is None:
    user["role"] = CLIENT
  return user


def is_admin(user):
  return user is not None and user["role"] == ADMIN


def require_admin():
  user = current_user()
  if not is_admin(user):
    raise Exception("Only the site administrator can do that.")
  return user


def get_profile(user):
  return app_tables.profiles.get(user=user)


def require_approved(user):
  if is_admin(user):
    return
  profile = get_profile(user)
  if profile is None or profile["status"] != APPROVED:
    raise Exception(
      "This part of your console opens once your profile is approved.")


def must(row, what="That item"):
  """Stops with a clear message if a row was deleted (e.g. in another tab)."""
  if row is None:
    raise Exception(what + " no longer exists.")
  return row


def owned_row(table, row_id, user):
  """Fetch a row by id and check it belongs to the user (admins may fetch any)."""
  row = table.get_by_id(row_id) if row_id else None
  if row is None:
    raise Exception("That item no longer exists.")
  if not is_admin(user) and row["user"] != user:
    raise Exception("You don't have access to that item.")
  return row


def log(user, action, detail="", by_admin=False):
  app_tables.activity.add_row(user=user, action=action, detail=detail or "",
                              by_admin=by_admin, seen=by_admin, created=now())


def setting(key):
  row = app_tables.settings.get(key=key)
  if row is not None:
    return row["value"] or ""
  return catalog_seed.SETTINGS.get(key, "")


def set_setting(key, value):
  row = app_tables.settings.get(key=key)
  if row is None:
    app_tables.settings.add_row(key=key, value=value)
  else:
    row["value"] = value


def send_email(to, subject, text):
  """Best-effort email. The free plan has a small monthly email quota, so a
  failed email never stops the action that triggered it."""
  if not to:
    return False
  try:
    anvil.email.send(to=to, subject=subject, text=text)
    return True
  except Exception as e:
    print("Email not sent:", e)
    return False


def notify_admin(subject, text):
  return send_email(setting("admin_email"), "[Texuhport BI] " + subject, text)


def notify_client(user, subject, text):
  footer = "\n\nSign in to your console to see the details.\n— Texuhport Business Intelligence Services"
  return send_email(user["email"], subject, text + footer)


def client_label(user):
  profile = get_profile(user)
  if profile and profile["business_name"]:
    return "{} ({})".format(profile["business_name"], user["email"])
  return user["email"]

