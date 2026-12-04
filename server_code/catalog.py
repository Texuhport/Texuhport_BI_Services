"""Public catalogue (services, packages, business types) and the admin tools that edit it."""

import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables

from . import access
from . import catalog_seed as seed
from . import migrate


# Plain converters for values read from catalog_seed.py
def _s(d, k):
  return str(d.get(k, "") or "")


def _f(d, k):
  try:
    return float(str(d.get(k, 0) or 0))
  except ValueError:
    return 0.0


def _l(d, k):
  v = d.get(k)
  return [str(x) for x in v] if isinstance(v, list) else []


# ---------- seeding ----------

REMOVED_TEXT = ["credentials"]

def _service_fields(s):
  return dict(category=_s(s, "category"), name=_s(s, "name"), summary=_s(s, "summary"), good_for=_s(s, "good_for"),
              timeline=_s(s, "timeline"), price_text=_s(s, "price_text"), details=_s(s, "details"), sort=_f(s, "sort"))


def _package_fields(p):
  return dict(name=_s(p, "name"), best_for=_s(p, "best_for"), items=_l(p, "items"),
              individual_price=_s(p, "individual_price"), package_price=_s(p, "package_price"), sort=_f(p, "sort"))


def _add_service(s):
  f = _service_fields(s)
  app_tables.services.add_row(key=_s(s, "key"), visible=True, category=f["category"], name=f["name"],
                              summary=f["summary"], good_for=f["good_for"], timeline=f["timeline"],
                              price_text=f["price_text"], details=f["details"], sort=f["sort"])


def _add_package(p):
  f = _package_fields(p)
  app_tables.packages.add_row(key=_s(p, "key"), visible=True, name=f["name"], best_for=f["best_for"],
                              items=f["items"], individual_price=f["individual_price"],
                              package_price=f["package_price"], sort=f["sort"])


def _seed_services(overwrite=False):
  if overwrite:
    app_tables.services.delete_all_rows()
    app_tables.packages.delete_all_rows()
    for r in app_tables.catalog_text.search():
      if not r["key"].startswith("testimonial:"):
        r.delete()  # testimonials are kept when the catalogue is restored
  if len(app_tables.services.search()) == 0:
    for s in seed.SERVICES:
      _add_service(s)
  if len(app_tables.packages.search()) == 0:
    for p in seed.PACKAGES:
      _add_package(p)
  if len([r for r in app_tables.catalog_text.search() if not r["key"].startswith("testimonial:")]) == 0:
    for c in seed.CATEGORIES:
      app_tables.catalog_text.add_row(key="cat:" + _s(c, "key"), title=_s(c, "title"), sort=_f(c, "sort"),
                                      body=_cat_body(c))
    for t in seed.TEXT_BLOCKS:
      app_tables.catalog_text.add_row(key=_s(t, "key"), title=_s(t, "title"), body=_s(t, "body"), sort=_f(t, "sort"))
  else:
    # Text blocks removed from the site
    for key in REMOVED_TEXT:
      old = app_tables.catalog_text.get(key=key)
      if old is not None:
        old.delete()
    # Text blocks added in later versions of the site
    for t in seed.TEXT_BLOCKS:
      if app_tables.catalog_text.get(key=_s(t, "key")) is None:
        app_tables.catalog_text.add_row(key=_s(t, "key"), title=_s(t, "title"), body=_s(t, "body"),
                                        sort=_f(t, "sort"))


def _cat_body(c):
  # stored as: intro ||| note ||| how-it-works  (kept in one editable row)
  return _s(c, "intro") + "\n|||\n" + _s(c, "note") + "\n|||\n" + _s(c, "how")


def _split_cat(body):
  parts = (body or "").split("\n|||\n")
  while len(parts) < 3:
    parts.append("")
  return parts[0], parts[1], parts[2]


def _seed_agreements():
  if len(app_tables.agreements.search()) == 0:
    for a in seed.AGREEMENTS:
      app_tables.agreements.add_row(key=str(a["key"]), title=str(a["title"]), body=str(a["body"]),
                                    required=bool(a["required"]), sort=float(a["sort"]), version=1,
                                    updated=access.now())


def ensure_seeded():
  _seed_services()
  _seed_agreements()
  _sync_seed_if_changed()
  migrate.run_once()


# ---------- serialisers ----------

def service_dict(r):
  return {"id": r.get_id(), "key": r["key"], "category": r["category"], "name": r["name"],
          "summary": r["summary"] or "", "good_for": r["good_for"] or "", "timeline": r["timeline"] or "",
          "price_text": r["price_text"] or "", "details": r["details"] or "", "sort": r["sort"] or 0,
          "visible": bool(r["visible"])}


def package_dict(r):
  return {"id": r.get_id(), "key": r["key"], "name": r["name"], "best_for": r["best_for"] or "",
          "items": list(r["items"] or []), "individual_price": r["individual_price"] or "",
          "package_price": r["package_price"] or "", "sort": r["sort"] or 0, "visible": bool(r["visible"])}


def _categories():
  cats = []
  for r in app_tables.catalog_text.search(tables.order_by("sort")):
    if not r["key"].startswith("cat:"):
      continue
    intro, note, how = _split_cat(r["body"])
    cats.append({"id": r.get_id(), "key": r["key"][4:], "title": r["title"], "intro": intro, "note": note, "how": how})
  return cats


def _text_blocks():
  return {r["key"]: {"title": r["title"], "body": r["body"] or ""}
          for r in app_tables.catalog_text.search() if not _special(r["key"])}


def _special(key):
  return key.startswith("cat:") or key.startswith(TESTIMONIAL)


# ---------- testimonials ----------

TESTIMONIAL = "testimonial:"  # older testimonials lived in catalog_text under this prefix (see migrate.py)


def testimonial_dict(r):
  u = r["user"]
  return {"id": r.get_id(), "quote": r["quote"] or "", "name": r["name"] or "", "business": r["business"] or "",
          "visible": bool(r["visible"]), "sort": r["sort"] or 0, "given_on": r["given_on"],
          "sentiment": r["sentiment"], "user_id": u.get_id() if u else None}


def _testimonials(include_hidden=False):
  out = []
  for r in app_tables.testimonials.search(tables.order_by("sort")):
    if r["visible"] or include_hidden:
      d = testimonial_dict(r)
      if not include_hidden:
        d.pop("sentiment", None)  # internal only
        d.pop("user_id", None)
      out.append(d)
  return out


# ---------- public ----------

@anvil.server.callable
def get_catalog():
  ensure_seeded()
  return {
    "categories": _categories(),
    "services": [service_dict(r) for r in app_tables.services.search(tables.order_by("sort"), visible=True)],
    "packages": [package_dict(r) for r in app_tables.packages.search(tables.order_by("sort"), visible=True)],
    "segments": seed.SEGMENTS,
    "text": _text_blocks(),
    "testimonials": _testimonials(),
    "footer": access.setting("footer_text"),
  }


# ---------- admin ----------

@anvil.server.callable
def admin_get_catalog():
  access.require_admin()
  ensure_seeded()
  return {
    "categories": _categories(),
    "services": [service_dict(r) for r in app_tables.services.search(tables.order_by("sort"))],
    "packages": [package_dict(r) for r in app_tables.packages.search(tables.order_by("sort"))],
    "text": [{"id": r.get_id(), "key": r["key"], "title": r["title"], "body": r["body"] or ""}
             for r in app_tables.catalog_text.search(tables.order_by("sort")) if not _special(r["key"])],
    "testimonials": _testimonials(include_hidden=True),
  }


SERVICE_FIELDS = ["category", "name", "summary", "good_for", "timeline", "price_text", "details", "sort", "visible"]
PACKAGE_FIELDS = ["name", "best_for", "items", "individual_price", "package_price", "sort", "visible"]


@anvil.server.callable
def admin_save_service(service_id, data):
  user = access.require_admin()
  clean = {k: data.get(k) for k in SERVICE_FIELDS if k in data}
  if not (clean.get("name") or "").strip():
    raise Exception("A service needs a name.")
  if service_id:
    row = access.must(app_tables.services.get_by_id(service_id))
    row.update(**clean)
  else:
    import re
    clean["key"] = re.sub(r"[^a-z0-9]+", "-", clean["name"].lower()).strip("-")
    row = app_tables.services.add_row(**clean)
  access.log(None, "Catalogue edited", "Service: " + row["name"], by_admin=True)
  return service_dict(row)


@anvil.server.callable
def admin_delete_service(service_id):
  access.require_admin()
  row = app_tables.services.get_by_id(service_id)
  if row:
    name = row["name"]
    row.delete()
    access.log(None, "Catalogue edited", "Deleted service: " + name, by_admin=True)


@anvil.server.callable
def admin_save_package(package_id, data):
  access.require_admin()
  clean = {k: data.get(k) for k in PACKAGE_FIELDS if k in data}
  if not (clean.get("name") or "").strip():
    raise Exception("A package needs a name.")
  if "items" in clean:
    clean["items"] = [x.strip() for x in clean["items"] if x and x.strip()]
  if package_id:
    row = access.must(app_tables.packages.get_by_id(package_id))
    row.update(**clean)
  else:
    import re
    clean["key"] = re.sub(r"[^a-z0-9]+", "-", clean["name"].lower()).strip("-")
    row = app_tables.packages.add_row(**clean)
  access.log(None, "Catalogue edited", "Package: " + row["name"], by_admin=True)
  return package_dict(row)


@anvil.server.callable
def admin_delete_package(package_id):
  access.require_admin()
  row = app_tables.packages.get_by_id(package_id)
  if row:
    name = row["name"]
    row.delete()
    access.log(None, "Catalogue edited", "Deleted package: " + name, by_admin=True)


@anvil.server.callable
def admin_save_category(cat_id, title, intro, note, how):
  access.require_admin()
  row = access.must(app_tables.catalog_text.get_by_id(cat_id))
  row.update(title=title, body=intro + "\n|||\n" + note + "\n|||\n" + how)


@anvil.server.callable
def admin_save_text(text_id, title, body):
  access.require_admin()
  row = access.must(app_tables.catalog_text.get_by_id(text_id))
  row.update(title=title, body=body)


@anvil.server.callable
def admin_restore_catalog():
  """Wipes catalogue edits and reloads the services doc version."""
  access.require_admin()
  _seed_services(overwrite=True)
  access.log(None, "Catalogue restored", "Reloaded the catalogue from the services doc", by_admin=True)


@anvil.server.callable
def admin_save_testimonial(testimonial_id, quote, name, business, visible, sort, user_id=None, given_on=None,
                           sentiment=None):
  access.require_admin()
  if not (quote or "").strip():
    raise Exception("Add the client's quote first.")
  user = app_tables.users.get_by_id(user_id) if user_id else None
  try:
    score = None if sentiment in (None, "") else max(-1.0, min(1.0, float(sentiment)))
  except (TypeError, ValueError):
    score = None
  if testimonial_id:
    row = access.must(app_tables.testimonials.get_by_id(testimonial_id))
    order = float(sort or row["sort"] or 0)
  else:
    order = float(sort or len(app_tables.testimonials.search()) + 1)
    row = app_tables.testimonials.add_row(created=access.now())
  row.update(quote=quote, name=name or "", business=business or "", visible=bool(visible), user=user,
             given_on=given_on, sentiment=score, sort=order)
  access.log(user, "Testimonial saved", name or "", by_admin=True)


@anvil.server.callable
def admin_delete_testimonial(testimonial_id):
  access.require_admin()
  row = app_tables.testimonials.get_by_id(testimonial_id)
  if row is not None:
    row.delete()


@anvil.server.callable
def admin_apply_seed():
  access.require_admin()
  ensure_seeded()
  n = _apply_seed()
  access.set_setting("seed_hash", _seed_hash())
  return n


def _seed_hash():
  """A short fingerprint of catalog_seed.py's content (FNV-1a), so the site can tell when the file changed.
  Written in plain Python because the free plan's server sandbox has no hashlib."""
  text = repr([seed.CATEGORIES, seed.SERVICES, seed.PACKAGES, seed.TEXT_BLOCKS])
  h = 2166136261
  for ch in text:
    h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
  return "{:08x}-{}".format(h, len(text))


def _sync_seed_if_changed():
  """When catalog_seed.py has been edited since it was last applied, copy it onto the live site."""
  current = _seed_hash()
  if access.setting("seed_hash") != current:
    _apply_seed()
    access.set_setting("seed_hash", current)


def _apply_seed():
  """Copies the current catalog_seed.py into the live catalogue.

  Updates services, packages and text that exist in the file (matched by key) and adds any that are new.
  Keeps show/hide settings, testimonials, and anything added in the admin portal that isn't in the file.
  """
  n = 0
  for s in seed.SERVICES:
    row = app_tables.services.get(key=_s(s, "key"))
    if row is None:
      _add_service(s)
    else:
      f = _service_fields(s)
      row.update(category=f["category"], name=f["name"], summary=f["summary"], good_for=f["good_for"],
                 timeline=f["timeline"], price_text=f["price_text"], details=f["details"], sort=f["sort"])
    n += 1
  for p in seed.PACKAGES:
    row = app_tables.packages.get(key=_s(p, "key"))
    if row is None:
      _add_package(p)
    else:
      f = _package_fields(p)
      row.update(name=f["name"], best_for=f["best_for"], items=f["items"], individual_price=f["individual_price"],
                 package_price=f["package_price"], sort=f["sort"])
    n += 1
  for c in seed.CATEGORIES:
    key = "cat:" + _s(c, "key")
    row = app_tables.catalog_text.get(key=key)
    if row is None:
      app_tables.catalog_text.add_row(key=key, title=_s(c, "title"), body=_cat_body(c), sort=_f(c, "sort"))
    else:
      row.update(title=_s(c, "title"), body=_cat_body(c))
    n += 1
  for t in seed.TEXT_BLOCKS:
    row = app_tables.catalog_text.get(key=_s(t, "key"))
    if row is None:
      app_tables.catalog_text.add_row(key=_s(t, "key"), title=_s(t, "title"), body=_s(t, "body"), sort=_f(t, "sort"))
    else:
      row.update(title=_s(t, "title"), body=_s(t, "body"))
    n += 1
  access.log(None, "Catalogue updated", "Applied catalog_seed.py ({} items)".format(n), by_admin=True)
  return n
