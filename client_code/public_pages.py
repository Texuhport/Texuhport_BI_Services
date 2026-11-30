"""Public website: home, services, packages and the business-type package finder."""
from anvil import *
import anvil.server

from . import state
from . import ui


# ---------- shared pieces ----------

def footer():
  cat = _catalog_safe()
  text = (cat or {}).get("footer") or "Texuhport Business Intelligence Services"
  return ui.stack(ui.muted(text), ui.muted("All prices are in Canadian dollars, before HST."), role="footer")


def _catalog_safe():
  try:
    return state.get_catalog()
  except Exception:
    return None


def _service_by_name(cat):
  return {s["name"].lower(): s for s in cat["services"]}


def _match_service(cat, item_text):
  """Finds the service a package line refers to (e.g. 'Inventory demand forecast' -> 'Inventory demand & reorder points')."""
  t = item_text.lower().replace("(one-time)", "").replace(" forecast", "").strip()
  by_name = _service_by_name(cat)
  if t in by_name:
    return by_name[t]
  aliases = {
    "consolidated dashboard with 3 data sources": "consolidated dashboard",
    "product mix & menu engineering": "product mix, basket analysis & menu engineering",
    "product mix & basket analysis": "product mix, basket analysis & menu engineering",
    "ga4 & tracking full setup": "ga4 & tracking setup / audit",
    "inventory demand": "inventory demand & reorder points",
    "bookings, reservations & no-shows": "bookings, reservations & no-shows",
    "labour hours needed": "labour hours needed",
    "bi professional retainer: starter": "bi professional retainer: starter",
    "product & part recall alerts": "product & part recalls",
    "government & union announcement alerts": "government & union announcements",
    "relevant news alerts": "relevant news",
    "supplier & price change alerts": "supplier & price changes",
    "grants & funding alerts": "grants & funding",
    "weather & local disruption alerts": "weather & local disruptions",
    "nearby development & licence alerts": "nearby development & licence applications",
    "interest rate & economic alerts": "interest rate & economic announcements",
  }
  key = aliases.get(t) or aliases.get(item_text.lower().strip())
  if key and key in by_name:
    return by_name[key]
  for name, s in by_name.items():
    if t and (name.startswith(t) or t.startswith(name)):
      return s
  return None


def ask_about(item_name, kind="service"):
  """'Ask about this' from any service or package card."""
  if not state.user:
    choice = alert("Create a free account to ask about {} and book a consultation. It takes a minute.".format(item_name),
                   title="Ask about " + item_name,
                   buttons=[("Create account", "signup"), ("Sign in", "signin"), ("Not now", None)])
    if choice == "signup":
      state.sign_in(signup=True)
    elif choice == "signin":
      state.sign_in()
    return
  msg = ui.textarea("", "What would you like to know? Anything about your business that helps (size, systems you use, timing).")
  vals = ui.form_dialog("Ask about " + item_name, [("message", "Your message", msg)], save_label="Send")
  if vals is None:
    return
  ok, _ = ui.call("create_request", "Service enquiry", "Interested in: " + item_name, vals["message"] or "")
  if ok:
    ui.notify("Sent. You'll get a reply in your console and by email.")


# ---------- home ----------

def home_page(**kw):
  cat = state.get_catalog()
  t = cat["text"]
  page = ColumnPanel()

  hero = ColumnPanel(role="hero")
  hero.add_component(ui.text("OPERATING IN ETOBICOKE & MISSISSAUGA", role="gold", bold=True))
  hero.add_component(ui.h1("Turn the data you already have into decisions."))
  hero.add_component(ui.text(t.get("home_intro", {}).get("body", "")))
  hero.add_component(ui.row(
    ui.button("Explore services", lambda: state.go("services")),
    ui.button("Find your package", lambda: state.go("finder"), role="secondary-color"),
    None if state.user else ui.button("Create an account", lambda: state.sign_in(signup=True), role="raised"),
    spacing="medium"))
  page.add_component(hero)
  creds = credentials_strip(t.get("credentials"))
  if creds is not None:
    page.add_component(creds)

  page.add_component(ui.h2(t.get("phases", {}).get("title", "How it works")))
  phases = []
  for line in t.get("phases", {}).get("body", "").split("\n"):
    line = line.lstrip("- ").strip()
    if not line:
      continue
    name, _, desc = line.partition(":")
    phases.append(ui.card(ui.text(name.strip(), role="section-title"), ui.text(desc.strip())))
  page.add_component(ui.grid(phases, width=200))

  # The mandatory first step
  start = [c for c in cat["categories"] if c["key"] == "start"]
  assess = [s for s in cat["services"] if s["category"] == "start"]
  if assess:
    s = assess[0]
    page.add_component(ui.h2("Every client starts here"))
    page.add_component(ui.card(
      ui.text(s["name"], role="section-title"),
      ui.row(ui.money_label("$1,000"), ui.text("·"), ui.time_label(s["timeline"])),
      ui.text(start[0]["intro"] if start else s["summary"]),
      ui.md(s["details"]),
      ui.row(ui.button("See all services", lambda: state.go("services")),
             ui.button("Ask about the assessment", lambda: ask_about(s["name"]), role="raised"))))

  methods = methods_section(t.get("methods"))
  if methods is not None:
    page.add_component(methods)

  page.add_component(ui.h2("What we do"))
  cards = []
  for c in cat["categories"]:
    if c["key"] == "start":
      continue
    n = len([s for s in cat["services"] if s["category"] == c["key"]])
    cards.append(ui.card(
      ui.text(c["title"], role="section-title"),
      ui.text(c["intro"]),
      ui.muted("{} services".format(n)),
      ui.link("See services", lambda k=c["key"]: state.go("services", category=k))))
  page.add_component(ui.grid(cards, width=300))

  quotes = testimonials_section(cat.get("testimonials") or [])
  if quotes is not None:
    page.add_component(quotes)

  page.add_component(ui.card(
    ui.h2("Not sure where to start?"),
    ui.text("Pick your type of business and see the packages that fit it best."),
    ui.button("Find your package", lambda: state.go("finder"))))
  return page


def _bullets(body):
  """Splits '- Name: text' lines into (name, text) pairs; other lines are returned as the intro."""
  intro, items = [], []
  for line in (body or "").split("\n"):
    line = line.strip()
    if line.startswith("- "):
      name, _, rest = line[2:].partition(":")
      items.append((name.strip(), rest.strip()))
    elif line:
      intro.append(line)
  return " ".join(intro), items


def credentials_strip(block):
  if not block or not block.get("body"):
    return None
  _, items = _bullets(block["body"])
  if not items:
    return None
  strip = ColumnPanel(role="credentials")
  strip.add_component(ui.text((block.get("title") or "Trained and certified by").upper(), role="gold", bold=True))
  row = FlowPanel(gap="medium")
  for credential, school in items:
    row.add_component(ui.stack(ui.text(school, bold=True), ui.muted(credential)), width=200)
  strip.add_component(row)
  return strip


def methods_section(block):
  if not block or not block.get("body"):
    return None
  intro, items = _bullets(block["body"])
  sec = ColumnPanel()
  sec.add_component(ui.h2(block.get("title") or "Proven methods"))
  if intro:
    sec.add_component(ui.text(intro))
  sec.add_component(ui.grid([ui.card(ui.text(name, role="section-title"), ui.text(desc)) for name, desc in items],
                            width=330))
  return sec


def testimonials_section(quotes):
  if not quotes:
    return None
  sec = ColumnPanel()
  sec.add_component(ui.h2("What clients say"))
  cards = []
  for q in quotes:
    who = ", ".join(x for x in [q["name"], q["business"]] if x)
    cards.append(ui.card(ui.text("\u201c{}\u201d".format(q["quote"]), role="quote"),
                         ui.muted(who) if who else None))
  sec.add_component(ui.grid(cards, width=330))
  return sec


# ---------- services ----------

def services_page(category=None, **kw):
  cat = state.get_catalog()
  page = ColumnPanel()
  page.add_component(ui.h1("Services"))
  page.add_component(ui.text(cat["text"].get("pricing_note", {}).get("body", "")))

  body = ColumnPanel()

  def show(key):
    body.clear()
    chips_row.clear()
    chips_row.add_component(ui.chips([("all", "All")] + [(c["key"], c["title"]) for c in cat["categories"]],
                                     key or "all", show))
    for c in cat["categories"]:
      if key not in (None, "all") and c["key"] != key:
        continue
      items = [s for s in cat["services"] if s["category"] == c["key"]]
      if not items:
        continue
      body.add_component(ui.h2(c["title"]))
      body.add_component(ui.text(c["intro"]))
      if c["note"]:
        body.add_component(ui.muted(c["note"]))
      body.add_component(ui.grid([service_card(s, cat) for s in items], width=340))

  chips_row = ColumnPanel()
  page.add_component(chips_row)
  page.add_component(body)
  show(category or "all")
  return page


def service_card(s, cat):
  c = ui.card(ui.text(s["name"], role="section-title"), ui.text(s["summary"]))
  if s["good_for"]:
    c.add_component(ui.muted("Good fit for: " + s["good_for"]))
  c.add_component(ui.row(ui.money_label(s["price_text"]), ui.time_label(s["timeline"]) if s["timeline"] else None))
  c.add_component(ui.row(ui.button("Details", lambda: show_service(s, cat), role="raised"),
                         ui.link("Ask about this", lambda: ask_about(s["name"]))))
  return c


def show_service(s, cat):
  category = [c for c in cat["categories"] if c["key"] == s["category"]]
  category = category[0] if category else {"title": "", "how": "", "note": ""}
  panel = ColumnPanel()
  panel.add_component(ui.muted(category["title"]))
  panel.add_component(ui.text(s["summary"]))
  if s["good_for"]:
    panel.add_component(ui.text("Good fit for: " + s["good_for"]))
  panel.add_component(ui.row(ui.text("Price:", bold=True), ui.money_label(s["price_text"])))
  if s["timeline"]:
    panel.add_component(ui.row(ui.text("Typical timeline:", bold=True), ui.time_label(s["timeline"])))
  if s["details"]:
    panel.add_component(ui.md(s["details"]))
  panel.add_component(ui.md(category["how"]))
  in_packages = [p for p in cat["packages"] if any(_match_service(cat, i) is s for i in p["items"])]
  if in_packages:
    panel.add_component(ui.text("Included in these packages:", bold=True))
    for p in in_packages:
      panel.add_component(ui.link("{} ({})".format(p["name"], p["package_price"]),
                                  lambda: panel.raise_event("x-close-alert", value="packages")))
  panel.add_component(ui.row(
    ui.button("Ask about this service", lambda: panel.raise_event("x-close-alert", value="ask")),
    ui.button("Close", lambda: panel.raise_event("x-close-alert", value=None), role="raised"),
    align="right"))
  choice = alert(content=panel, title=s["name"], large=True, buttons=[])
  if choice == "ask":
    ask_about(s["name"])
  elif choice == "packages":
    state.go("packages")


# ---------- packages ----------

def package_card(p, cat):
  c = ui.card(ui.text(p["name"], role="section-title"))
  if p["best_for"]:
    c.add_component(ui.muted("Best for: " + p["best_for"]))
  items = ColumnPanel()
  for item in p["items"]:
    svc = _match_service(cat, item)
    if svc:
      items.add_component(ui.link("✓ " + item, lambda s=svc: show_service(s, cat)))
    else:
      items.add_component(ui.text("✓ " + item))
  c.add_component(items)
  c.add_component(ui.row(ui.text("Booked individually", role="muted"), ui.text(p["individual_price"], role="strike")))
  c.add_component(ui.row(ui.text("Package", role="muted"), ui.money_label(p["package_price"], big=True)))
  c.add_component(ui.button("I'm interested", lambda: ask_about(p["name"] + " package", kind="package")))
  return c


def packages_page(**kw):
  cat = state.get_catalog()
  page = ColumnPanel()
  page.add_component(ui.h1("Packages"))
  page.add_component(ui.md(cat["text"].get("packages_intro", {}).get("body", "")))
  page.add_component(ui.grid([package_card(p, cat) for p in cat["packages"]], width=330))
  note = cat["text"].get("packages_note", {}).get("body", "")
  if note:
    page.add_component(ui.muted(note))
  return page


# ---------- finder ----------

def finder_page(**kw):
  cat = state.get_catalog()
  page = ColumnPanel()
  page.add_component(ui.h1("Find your package"))
  page.add_component(ui.text("Choose your type of business to see the three packages that fit it best."))
  names = [s["name"] for s in cat["segments"]]
  dd = ui.dropdown(names, placeholder="Choose your type of business…")
  page.add_component(dd)
  result = ColumnPanel()
  page.add_component(result)

  def show(**e):
    result.clear()
    seg = [s for s in cat["segments"] if s["name"] == dd.selected_value]
    if not seg:
      return
    seg = seg[0]
    result.add_component(ui.h2(seg["headline"]))
    result.add_component(ui.text(seg["sub"]))
    by_key = {p["key"]: p for p in cat["packages"]}
    cards = [package_card(by_key[k], cat) for k in seg["packages"] if k in by_key]
    result.add_component(ui.grid(cards, width=330))
    result.add_component(ui.md(cat["text"].get("packages_intro", {}).get("body", "")))

  dd.set_event_handler("change", show)
  return page
