"""One-time data upgrades for the BI pipeline. Each step is safe to run again; a setting records the last one done.

Version 2 (December 2026):
  - profiles: employees, locations, systems and other systems move from the intake answers into their own columns,
    and approved profiles get an approved date (their last review date, the best record there is).
  - testimonials move from catalog_text into their own table, so each can be linked to a client and scored.
  - requests already marked Done get a closed date (their last update).
"""
from anvil.tables import app_tables

from . import access

VERSION = 2
KEY = "data_version"


def _num(v):
  try:
    return None if v in (None, "") else int(float(v))
  except (TypeError, ValueError):
    return None


def _profiles():
  for p in app_tables.profiles.search():
    intake = dict(p["intake"] or {})
    changed = False
    if p["employees"] is None and _num(intake.get("employees")) is not None:
      p["employees"] = _num(intake.get("employees"))
      changed = True
    if p["locations"] is None and _num(intake.get("locations")) is not None:
      p["locations"] = _num(intake.get("locations"))
      changed = True
    systems = intake.get("systems")
    if p["systems"] is None and isinstance(systems, list):
      p["systems"] = [str(x) for x in systems]
      changed = True
    if p["other_systems"] is None and intake.get("other_systems"):
      p["other_systems"] = str(intake["other_systems"])
      changed = True
    if p["status"] == access.APPROVED and p["approved_at"] is None:
      p["approved_at"] = p["reviewed_at"] or p["created"]
    if changed:
      for k in ("employees", "locations", "systems", "other_systems"):
        intake.pop(k, None)
      p["intake"] = intake


def _testimonials():
  for r in app_tables.catalog_text.search():
    if not (r["key"] or "").startswith("testimonial:"):
      continue
    parts = (r["title"] or "").split("\n|||\n")
    app_tables.testimonials.add_row(
      quote=r["body"] or "", name=parts[0] if parts else "", business=parts[1] if len(parts) > 1 else "",
      visible=not (len(parts) > 2 and parts[2] == "hidden"), sort=r["sort"] or 0, created=access.now())
    r.delete()


def _requests():
  for r in app_tables.requests.search(status="Done"):
    if r["closed_at"] is None:
      r["closed_at"] = r["updated"] or r["created"]


def run_once():
  try:
    done = int(access.setting(KEY) or 0)
  except ValueError:
    done = 0
  if done >= VERSION:
    return False
  _profiles()
  _testimonials()
  _requests()
  access.set_setting(KEY, str(VERSION))
  access.log(None, "Data upgraded", "Pipeline fields (version {})".format(VERSION), by_admin=True)
  return True
