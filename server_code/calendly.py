"""Calendly booking: records bookings made in the console and keeps them in sync with Calendly.

Setup (both done in the Anvil editor, never in code):
  1. Admin > Settings: paste your Calendly booking link (e.g. https://calendly.com/texuhport/consultation).
  2. Optional, for times, meeting links and cancellations: in App Secrets add a secret named
     calendly_token holding a Calendly personal access token (Calendly > Integrations > API & Webhooks).
Without the token, bookings are still recorded, and Calendly's own emails carry the details.
"""
import anvil.server
import anvil.http
import anvil.secrets
import anvil.tz
import anvil.tables as tables
from anvil.tables import app_tables
from datetime import datetime, timedelta

from . import access

API = "https://api.calendly.com"


def _token():
  try:
    return anvil.secrets.get_secret("calendly_token")
  except Exception:
    return None


def _get(url, token, params=""):
  return anvil.http.request(url + params, json=True, headers={"Authorization": "Bearer " + token}, timeout=20)


def _parse_time(value):
  if not value:
    return None
  v = str(value).replace("Z", "+00:00")
  v = v[:19]  # 2026-12-05T15:00:00
  try:
    return datetime.strptime(v, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=anvil.tz.tzutc())
  except ValueError:
    return None


def _location(loc):
  if not isinstance(loc, dict):
    return ""
  for key in ("join_url", "location", "data"):
    if loc.get(key):
      return str(loc[key])
  return str(loc.get("type") or "")


VIDEO = ("zoom", "google_conference", "microsoft_teams_conference", "webex_conference", "gotomeeting")
PHONE = ("outbound_call", "inbound_call")


def _method(loc):
  """Calendly's location type as one of the console's meeting types."""
  kind = str(loc.get("type") or "") if isinstance(loc, dict) else ""
  if kind in VIDEO:
    return "Video call"
  if kind in PHONE:
    return "Phone call"
  if kind == "physical":
    return "In person"
  return "Other" if kind else ""


def _minutes(event):
  start, end = _parse_time(event.get("start_time")), _parse_time(event.get("end_time"))
  if start and end and end > start:
    return int((end - start).total_seconds() // 60)
  return None


def _is_calendly(c):
  p = c["preferred_times"]
  return isinstance(p, dict) and bool(p.get("calendly_event"))


def _find_existing(event_uri):
  for c in app_tables.consultations.search():
    p = c["preferred_times"]
    if isinstance(p, dict) and p.get("calendly_event") == event_uri:
      return c
  return None


def _apply_event(row, event):
  """Copies a Calendly scheduled event's details onto a consultation row."""
  row.update(topic=str(event.get("name") or row["topic"] or "Consultation"),
             scheduled_at=_parse_time(event.get("start_time")),
             location=_location(event.get("location")),
             status="Cancelled" if event.get("status") == "canceled" else "Confirmed")
  method = _method(event.get("location"))
  if method:
    row["meeting_type"] = method
  minutes = _minutes(event)
  if minutes:
    row["duration_min"] = minutes


def _record(user, event_uri, invitee_uri, source):
  existing = _find_existing(event_uri)
  if existing is not None:
    return existing
  row = app_tables.consultations.add_row(
    user=user, topic="Consultation (booked on Calendly)", meeting_type="Calendly",
    preferred_times={"calendly_event": event_uri, "calendly_invitee": invitee_uri or ""},
    notes="", status="Confirmed", created=access.now(), admin_note="")
  token = _token()
  if token:
    try:
      _apply_event(row, _get(event_uri, token)["resource"])
    except Exception as e:
      print("Calendly details not fetched:", e)
  when = row["scheduled_at"].strftime("%A %d %B %Y at %I:%M %p UTC") if row["scheduled_at"] else "see Calendly"
  access.log(user, "Booked a consultation", "{} · {} ({})".format(row["topic"], when, source))
  access.notify_admin("New booking: " + access.client_label(user),
                      "{} booked {} for {}.".format(access.client_label(user), row["topic"], when))
  return row


@anvil.server.callable
def get_calendly_url():
  return access.setting("calendly_url")


@anvil.server.callable(require_user=True)
def record_calendly_booking(event_uri, invitee_uri):
  """Called by the console when Calendly reports a booking in the embedded calendar."""
  user = access.current_user()
  if not str(event_uri or "").startswith(API + "/scheduled_events/"):
    raise Exception("That booking couldn't be recorded.")
  row = _record(user, event_uri, invitee_uri, "booked in the console")
  return {"topic": row["topic"], "scheduled_at": row["scheduled_at"], "location": row["location"] or ""}


@anvil.server.callable
def admin_sync_calendly():
  """Updates booked consultations from Calendly (times, links, cancellations) and imports bookings that
  clients made straight from your Calendly link, matched to their account by email."""
  access.require_admin()
  token = _token()
  if not token:
    raise Exception("Add your Calendly personal access token as an App Secret named calendly_token first "
                    "(Anvil editor > App Secrets).")
  updated = 0
  # 1) refresh bookings we already know about
  for c in app_tables.consultations.search():
    if not _is_calendly(c):
      continue
    p = c["preferred_times"]
    if c["status"] in ("Completed",):
      continue
    try:
      _apply_event(c, _get(p["calendly_event"], token)["resource"])
      updated += 1
    except Exception as e:
      print("Calendly event not refreshed:", e)

  # 2) import upcoming bookings made outside the console
  imported = 0
  me = _get(API + "/users/me", token)["resource"]
  since = (datetime.utcnow() - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
  events = _get(API + "/scheduled_events", token,
                "?user={}&min_start_time={}&count=50&sort=start_time:asc".format(
                  anvil.http.url_encode(me["uri"]), since))
  emails = {}
  for u in app_tables.users.search():
    if u["email"]:
      emails[u["email"].lower()] = u
  for ev in events.get("collection", []):
    uri = ev.get("uri")
    if not uri or _find_existing(uri) is not None:
      continue
    invitees = _get(uri + "/invitees", token).get("collection", [])
    for inv in invitees:
      user = emails.get(str(inv.get("email") or "").lower())
      if user is not None:
        row = _record(user, uri, inv.get("uri"), "booked from the Calendly link")
        _apply_event(row, ev)
        imported += 1
        break
  access.log(None, "Calendly sync", "{} updated, {} imported".format(updated, imported), by_admin=True)
  return {"updated": updated, "imported": imported}
