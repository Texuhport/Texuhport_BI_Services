"""Admin > Outside data: the daily context collector (holidays, culture and sport, weather, markets, rates),
its calendar of dates, Google Trends imports and the source settings."""
from anvil import *
import anvil.server
import time
from datetime import date

from . import state
from . import ui

SECTIONS = [("status", "Daily collection"), ("calendar", "Culture & sport dates"), ("trends", "Google Trends"),
            ("sources", "Sources & settings")]

EVENT_KINDS = [("Religious or cultural day", "cultural"), ("Game", "game"), ("Team's season", "season"),
               ("Team in the playoffs", "playoff_run"), ("League playoffs period", "league_playoffs"),
               ("Reigning champion", "champion")]
KIND_LABEL = {k: label for label, k in EVENT_KINDS}
TREND_GROUPS = ["Business types", "Business names", "Places and landmarks", "Other"]


def context_tab(section="status", **kw):
  page = ColumnPanel()
  page.add_component(ui.chips(SECTIONS, section, lambda k: state.go("admin", tab="context", section=k)))
  builder = {"status": status_section, "calendar": calendar_section, "trends": trends_section,
             "sources": sources_section}.get(section, status_section)
  page.add_component(builder(**kw))
  return page


def _back(section, **kw):
  state.go("admin", tab="context", section=section, **kw)


# ---------- daily collection ----------

def _collect(day, progress, button):
  ok, plan = ui.call("context_plan", day)
  if not ok:
    return
  button.enabled = False
  problems = []
  steps = plan["steps"]
  try:
    for n, step in enumerate(steps, 1):
      if step.get("wait"):
        progress.text = "Waiting {} seconds (Alpha Vantage allows 5 requests a minute)… next: {}".format(
          step["wait"], step["label"])
        time.sleep(step["wait"])
      progress.text = "{} of {}: {}…".format(n, len(steps), step["label"])
      try:
        result = anvil.server.call("context_run_step", plan["day"], step["id"])
      except Exception as e:
        result = {"ok": False, "message": str(e)}
      if not result.get("ok"):
        problems.append("{}: {}".format(step["label"], result.get("message")))
  finally:
    button.enabled = True
  progress.text = "Done: {} of {} steps worked.".format(len(steps) - len(problems), len(steps))
  ui.notify(progress.text)
  if problems:
    alert(content=ui.stack(*[ui.text(p) for p in problems]), title="Some sources didn't answer", large=True)
  _back("status")


def _show_day(day):
  ok, d = ui.call("admin_context_day", day)
  if not ok:
    return
  panel = ColumnPanel()
  values = d.get("values") or {}
  if not values:
    panel.add_component(ui.muted("Nothing collected for this day yet."))
  for k in sorted(values):
    v = values[k]
    if isinstance(v, dict):
      v = "; ".join("{}: {}".format(a, b) for a, b in sorted(v.items())) or "—"
    panel.add_component(ui.row(ui.text(k, bold=True), ui.text("—" if v is None else str(v))))
  status = d.get("status") or {}
  if status:
    panel.add_component(ui.text("Steps", role="section-title"))
    for k in sorted(status):
      panel.add_component(ui.row(ui.text(k), ui.muted(str(status[k]))))
  alert(content=panel, title="Outside data for " + ui.fmt_date(d["day"]), large=True)


def status_section(**kw):
  ok, o = ui.call("admin_context_overview")
  if not ok:
    return ColumnPanel()
  page = ColumnPanel()
  secrets = o["secrets"]
  page.add_component(ui.card(
    ui.text("How this works", role="section-title"),
    ui.text("Each day gets one row of outside data. Markets, exchange and interest rates and unemployment are the "
            "latest values known at the start of the day. Weather is what was observed that day, so each run also "
            "fills in the past week's weather."),
    ui.text("For now, use Collect now once a day. Later, a small Uplink script on your computer will run the same "
            "steps each morning."),
    ui.text("Alpha Vantage key (industry funds): " + ("added" if secrets["alphavantage_key"] else
                                                      "missing: add a secret named alphavantage_key in App Secrets")),
    ui.text("FRED key (dairy and rice prices): " + ("added" if secrets["fred_key"] else
                                                    "missing: add a secret named fred_key in App Secrets"))))

  day = ui.datebox(None)
  progress = ui.muted("")
  run = ui.button("Collect now", lambda: None)
  run.set_event_handler("click", lambda **e: _collect(day.date, progress, run))
  page.add_component(ui.card(
    ui.text("Collect", role="section-title"),
    ui.field("Day", day, "Leave blank for today. Pick a past day to fill a gap: markets and rates go back about "
                         "100 trading days; weather and holidays go back further."),
    run, progress))

  sec = ui.card(ui.text("Last {} days".format(len(o["days"])), role="section-title"),
                ui.muted("{} day(s) collected in total.".format(o["total_days"])))
  for d in o["days"]:
    label = "{} of {} steps".format(d["done"], d["steps"]) if d["updated"] else "not collected"
    sec.add_component(ui.stack(
      ui.row(ui.text(ui.fmt_date(d["day"]), bold=True), ui.status_pill(label),
             ui.muted("{} values".format(d["values"])) if d["values"] else None,
             ui.link("View", lambda d=d: _show_day(d["day"])) if d["updated"] else None),
      ui.muted("; ".join(d["errors"])) if d["errors"] else None))
  page.add_component(sec)
  return page


# ---------- calendar ----------

def _team_choices(teams, kind):
  if kind == "league_playoffs":
    leagues = sorted(set(t["league"] for t in teams))
    return [("{} (whole league)".format(l), l) for l in leagues]
  return [("{} ({})".format(t["name"], t["league"]), t["key"]) for t in teams]


def _edit_event(e, teams, back):
  e = e or {}
  kind = ui.dropdown(EVENT_KINDS, e.get("kind"), "What kind of date?")
  team = ui.dropdown(_team_choices(teams, "game") + _team_choices(teams, "league_playoffs"), e.get("team"),
                     "Not a sports date")
  vals = ui.form_dialog("Date", [
    ("kind", "Kind", kind),
    ("name", "Name", ui.textbox(e.get("name"), "e.g. Diwali, or the opponent for a game")),
    ("team", "Team or league (sports only)", team),
    ("start", "Start (or the game day)", ui.datebox(e.get("start"))),
    ("end", "End (blank for one day; for a reigning champion, blank until the next champion is crowned)",
     ui.datebox(e.get("end"))),
    ("note", "Note (for games: home or away)", ui.textbox(e.get("note"))),
  ])
  if vals is None:
    return
  if vals["kind"] in ("cultural",):
    vals["team"] = ""
  if vals["kind"] == "cultural" and vals["end"] is None:
    vals["end"] = vals["start"]
  ok, _ = ui.call("admin_context_save_event", e.get("id"), vals)
  if ok:
    back()


def _import_games(teams, back):
  instructions = ("One game per line: date, opponent, home or away. For example:\n"
                  "2027-04-02, New York, home\n2027-04-03, New York, away\n"
                  "Copy the dates from the team's official schedule.")
  text = ui.textarea("", "2027-04-02, New York, home", 260)
  replace = CheckBox(text="Replace this team's games from the first date in the list onward", checked=False)
  vals = ui.form_dialog("Import a team's games", [
    ("team", "Team", ui.dropdown(_team_choices(teams, "game"))),
    ("text", "Games", text, instructions),
    ("replace", "", replace),
  ], save_label="Import")
  if vals is None or not vals["team"]:
    return
  first = None
  for line in (vals["text"] or "").splitlines():
    bit = line.strip()[:10]
    if len(bit) == 10 and bit[4] == "-":
      try:
        y, m, d = [int(x) for x in bit.split("-")]
        first = date(y, m, d) if first is None else min(first, date(y, m, d))
      except ValueError:
        pass
  ok, r = ui.call("admin_context_import_games", vals["team"], vals["text"], first if vals["replace"] else None)
  if ok:
    ui.notify("{} game(s) added, {} already there.".format(r["added"], r["skipped"]))
    back()


def calendar_section(kind=None, past=False, **kw):
  ok, teams = ui.call("admin_context_teams")
  teams = teams or []
  page = ColumnPanel()
  back = lambda: _back("calendar", kind=kind, past=past)
  page.add_component(ui.card(
    ui.text("Dates the collector reads", role="section-title"),
    ui.text("Religious and cultural days move each year, and sports schedules change each season, so they're kept "
            "here. Add each year's cultural days in January and each team's schedule when it's released."),
    ui.row(ui.button("Add a date", lambda: _edit_event(None, teams, back)),
           ui.button("Import a team's games", lambda: _import_games(teams, back), role="raised"))))
  page.add_component(ui.chips([(None, "All")] + [(k, label) for label, k in EVENT_KINDS], kind,
                              lambda k: _back("calendar", kind=k, past=past)))
  page.add_component(ui.link("Hide past dates" if past else "Show past dates too",
                             lambda: _back("calendar", kind=kind, past=not past)))
  ok, events = ui.call("admin_context_events", kind, None, not past)
  if ok and not events:
    page.add_component(ui.muted("No dates here yet."))
  names = {t["key"]: t["name"] for t in teams}
  for e in (events or [])[:300]:
    when = ui.fmt_date(e["start"]) + (" to " + ui.fmt_date(e["end"]) if e["end"] and e["end"] != e["start"]
                                      else " onward" if e["kind"] == "champion" and not e["end"] else "")
    page.add_component(ui.card(ui.row(
      ui.text(KIND_LABEL.get(e["kind"], e["kind"]), bold=True), ui.time_label(when),
      ui.text(" · ".join(x for x in [names.get(e["team"], e["team"]), e["name"], e["note"]] if x)),
      ui.link("Edit", lambda e=e: _edit_event(e, teams, back)),
      ui.link("Delete", lambda e=e: _delete_event(e, back)))))
  if events and len(events) > 300:
    page.add_component(ui.muted("Showing the first 300. Filter by kind to see the rest."))
  return page


def _delete_event(e, back):
  if confirm("Delete this date?"):
    ok, _ = ui.call("admin_context_delete_event", e["id"])
    if ok:
      back()


# ---------- Google Trends ----------

def trends_section(**kw):
  page = ColumnPanel()
  loader = FileLoader(text="Choose CSV", multiple=False, role="raised")
  group = ui.dropdown(TREND_GROUPS, "Business types")

  def do_import():
    if not loader.file:
      alert("Choose the CSV you downloaded from Google Trends first.")
      return
    ok, r = ui.call("admin_trends_import", loader.file, group.selected_value)
    if ok:
      ui.notify("{} term(s): {} new weeks, {} updated.".format(r["terms"], r["added"], r["updated"]))
      _back("trends")

  page.add_component(ui.card(
    ui.text("Import from Google Trends", role="section-title"),
    ui.text("Google's Trends API is only open to approved testers, so for now: on trends.google.com, compare up to "
            "5 terms, set the region to Ontario or Canada and the time to the past 12 months or 5 years, then use "
            "the download button on 'Interest over time'. Import the CSV here. Importing the same terms again "
            "updates them. Most local business names are too small to show any interest."),
    ui.field("Group", group), loader, ui.button("Import", do_import)))
  ok, items = ui.call("admin_trends_summary")
  sec = ui.card(ui.text("Terms imported", role="section-title"))
  if ok and not items:
    sec.add_component(ui.muted("None yet."))
  for t in items or []:
    sec.add_component(ui.row(ui.text(t["term"], bold=True), ui.muted(t["group"]), ui.muted(t["geo"] or ""),
                             ui.text("latest {} on week of {}".format(t["value"], ui.fmt_date(t["week"]))),
                             ui.muted("{} weeks".format(t["points"]))))
  page.add_component(sec)
  return page


# ---------- sources & settings ----------

def sources_section(**kw):
  ok, o = ui.call("admin_context_overview", 1)
  if not ok:
    return ColumnPanel()
  s = o["settings"]
  f = {
    "ctx_markets": ui.textarea(s["ctx_markets"], "", 280),
    "ctx_boc": ui.textarea(s["ctx_boc"], "", 90),
    "ctx_statcan": ui.textarea(s["ctx_statcan"], "", 70),
    "ctx_weather": ui.textarea(s["ctx_weather"], "", 70),
    "ctx_teams": ui.textarea(s["ctx_teams"], "", 170),
    "ctx_tax_season": ui.textbox(s["ctx_tax_season"]),
    "ctx_province": ui.textbox(s["ctx_province"]),
  }

  def save():
    ok, _ = ui.call("admin_context_save_settings", {k: ui.value_of(c) for k, c in f.items()})
    if ok:
      ui.notify("Saved. Clear a box and save to go back to the default.")
      _back("sources")

  return ui.card(
    ui.text("One item per line, parts separated by |. Clear a box and save to restore the default.", role="muted"),
    ui.field("Industries and commodities: key | label | source | symbol", f["ctx_markets"],
             "Source alphavantage = daily fund prices (5 a minute, 25 a day on a free key). Source fred = a monthly "
             "series from FRED. Keep keys short and never change one once data is collected."),
    ui.field("Bank of Canada series: key | label | series code", f["ctx_boc"],
             "usdcad is the exchange rate; others are stored as their latest value."),
    ui.field("Statistics Canada series: key | label | vector number", f["ctx_statcan"],
             "Check each vector once on statcan.gc.ca (search the vector number) to confirm it's the series you want."),
    ui.field("Weather: city key | city | Environment Canada climate station ID", f["ctx_weather"]),
    ui.field("Toronto teams: key | team | league", f["ctx_teams"]),
    ui.field("Tax season: first day | last day (MM-DD)", f["ctx_tax_season"]),
    ui.field("Province for public holidays (two letters)", f["ctx_province"]),
    ui.button("Save settings", save))
