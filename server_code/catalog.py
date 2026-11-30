"""Public catalogue (services, packages, business types) and the admin tools that edit it."""
from typing import Any, cast

import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables

from . import access
from . import catalog_seed as seed


# ---------- seeding ----------

REMOVED_TEXT = ["credentials"]

def _seed_services(overwrite=False):
  if overwrite:
    app_tables.services.delete_all_rows()
    app_tables.packages.delete_all_rows()
    for r in app_tables.catalog_text.search():
      if not r["key"].startswith("testimonial:"):
        r.delete()  # testimonials are kept when the catalogue is restored
  if len(app_tables.services.search()) == 0:
    for s in seed.SERVICES:
      app_tables.services.add_row(key=str(s["key"]), category=str(s["category"]), name=str(s["name"]),
                                  summary=str(s["summary"]), good_for=str(s["good_for"]), timeline=str(s["timeline"]),
                                  price_text=str(s["price_text"]), details=str(s["details"]), sort=float(s["sort"]),
                                  visible=True)
  if len(app_tables.packages.search()) == 0:
    for p in seed.PACKAGES:
      p = cast(Any, p)
      app_tables.packages.add_row(key=str(p["key"]), name=str(p["name"]), best_for=str(p["best_for"]),
                                  items=list(p["items"]), individual_price=str(p["individual_price"]),
                                  package_price=str(p["package_price"]), sort=float(p["sort"]), visible=True)
  if len([r for r in app_tables.catalog_text.search() if not r["key"].startswith("testimonial:")]) == 0:
    for c in seed.CATEGORIES:
      app_tables.catalog_text.add_row(key="cat:" + str(c["key"]), title=str(c["title"]), sort=float(c["sort"]),
                                      body=_cat_body(c))
    for t in seed.TEXT_BLOCKS:
      app_tables.catalog_text.add_row(key=str(t["key"]), title=str(t["title"]), body=str(t["body"]),
                                      sort=float(t["sort"]))
  else:
    # Text blocks removed from the site
    for key in REMOVED_TEXT:
      old = app_tables.catalog_text.get(key=key)
      if old is not None:
        old.delete()
    # Text blocks added in later versions of the site
    for t in seed.TEXT_BLOCKS:
      if app_tables.catalog_text.get(key=str(t["key"])) is None:
        app_tables.catalog_text.add_row(key=str(t["key"]), title=str(t["title"]), body=str(t["body"]),
                                        sort=float(t["sort"]))


def _cat_body(c):
  # stored as: intro ||| note ||| how-it-works  (kept in one editable row)
  return str(c["intro"]) + "\n|||\n" + str(c["note"]) + "\n|||\n" + str(c["how"])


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


# ---------- testimonials (stored in catalog_text so no new table is needed) ----------

TESTIMONIAL = "testimonial:"


def _testimonials(include_hidden=False):
  out = []
  for r in app_tables.catalog_text.search(tables.order_by("sort")):
    if not r["key"].startswith(TESTIMONIAL):
      continue
    parts = (r["title"] or "").split("\n|||\n")
    name = parts[0] if parts else ""
    business = parts[1] if len(parts) > 1 else ""
    visible = not (len(parts) > 2 and parts[2] == "hidden")
    if visible or include_hidden:
      out.append({"id": r.get_id(), "quote": r["body"] or "", "name": name, "business": business,
                  "visible": visible, "sort": r["sort"] or 0})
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
def admin_save_testimonial(testimonial_id, quote, name, business, visible, sort):
  access.require_admin()
  if not (quote or "").strip():
    raise Exception("Add the client's quote first.")
  title = (name or "") + "\n|||\n" + (business or "") + "\n|||\n" + ("shown" if visible else "hidden")
  if testimonial_id:
    row = access.must(app_tables.catalog_text.get_by_id(testimonial_id))
    row.update(title=title, body=quote, sort=float(sort or 0))
  else:
    n = len([r for r in app_tables.catalog_text.search() if r["key"].startswith(TESTIMONIAL)])
    app_tables.catalog_text.add_row(key=TESTIMONIAL + str(n + 1) + "-" + str(int(access.now().timestamp())),
                                    title=title, body=quote, sort=float(sort or n + 1))
  access.log(None, "Testimonial saved", name or "", by_admin=True)


@anvil.server.callable
def admin_delete_testimonial(testimonial_id):
  access.require_admin()
  row = app_tables.catalog_text.get_by_id(testimonial_id)
  if row is not None and row["key"].startswith(TESTIMONIAL):
    row.delete()


@anvil.server.callable
def admin_apply_seed():
  access.require_admin()
  ensure_seeded()
  n = _apply_seed()
  access.set_setting("seed_hash", _seed_hash())
  return n


def _seed_hash():
  import hashlib
  import json
  data = [seed.CATEGORIES, seed.SERVICES, seed.PACKAGES, seed.TEXT_BLOCKS]
  return hashlib.md5(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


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
    s = cast(Any, s)
    data = cast(Any, dict(category=str(s["category"]), name=str(s["name"]), summary=str(s["summary"]),
                good_for=str(s["good_for"]), timeline=str(s["timeline"]), price_text=str(s["price_text"]),
                details=str(s["details"]), sort=float(s["sort"])))
    row = app_tables.services.get(key=str(s["key"]))
    if row is None:
      app_tables.services.add_row(key=str(s["key"]), visible=True, **data)
    else:
      row.update(**data)
    n += 1
  for p in seed.PACKAGES:
    p = cast(Any, p)
    data = cast(Any, dict(name=str(p["name"]), best_for=str(p["best_for"]), items=list(p["items"]),
                individual_price=str(p["individual_price"]), package_price=str(p["package_price"]),
                sort=float(p["sort"])))
    row = app_tables.packages.get(key=str(p["key"]))
    if row is None:
      app_tables.packages.add_row(key=str(p["key"]), visible=True, **data)
    else:
      row.update(**data)
    n += 1
  for c in seed.CATEGORIES:
    c = cast(Any, c)
    key = "cat:" + str(c["key"])
    row = app_tables.catalog_text.get(key=key)
    if row is None:
      app_tables.catalog_text.add_row(key=key, title=str(c["title"]), body=_cat_body(c), sort=float(c["sort"]))
    else:
      row.update(title=str(c["title"]), body=_cat_body(c))
    n += 1
  for t in seed.TEXT_BLOCKS:
    t = cast(Any, t)
    row = app_tables.catalog_text.get(key=str(t["key"]))
    if row is None:
      app_tables.catalog_text.add_row(key=str(t["key"]), title=str(t["title"]), body=str(t["body"]), sort=float(t["sort"]))
    else:
      row.update(title=str(t["title"]), body=str(t["body"]))
    n += 1
  access.log(None, "Catalogue updated", "Applied catalog_seed.py ({} items)".format(n), by_admin=True)
  return n
