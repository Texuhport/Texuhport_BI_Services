"""Daily outside context for the BI pipeline: holidays, culture and sport, tax season, weather, markets and rates,
plus the business's own totals. One row per day in the daily_context table.

How it runs
  The collection is split into short steps (each well under the free plan's 30-second limit). Something calls
  context_plan() to get the list of steps for a day, then context_run_step() for each one, waiting where a step says
  to (Alpha Vantage's free key allows 5 requests a minute). That 'something' is either:
    - the admin portal's "Collect now" button (Admin > Outside data), or
    - an Anvil Uplink script on your computer, connected with the app's *server* Uplink key, run each morning.

What a day's row means
  Markets, exchange rates, interest rates and unemployment are the latest values known at the START of that day,
  so they can be used to predict what happens that day without peeking ahead. Weather is what was observed on that
  day; it's published the next morning, so each run fills in the past week's weather.

Keys (Anvil editor > App Secrets, never in code)
  alphavantage_key  free key from alphavantage.co, for the industry and commodity funds
  fred_key          free key from fred.stlouisfed.org, for the monthly dairy and rice prices
"""
import anvil.server
import anvil.http
import anvil.secrets
import anvil.tz
import anvil.tables as tables
from anvil.tables import app_tables
from datetime import date, datetime, timedelta

from . import access

AV_WAIT_SECONDS = 13  # Alpha Vantage free keys allow 5 requests a minute

DEFAULTS = {
  # key|label|source|symbol. Sources: alphavantage (daily fund prices) or fred (monthly series).
  "ctx_markets": "\n".join([
    "autos|Autos|alphavantage|CARZ",
    "travel|Travel and airlines|alphavantage|JETS",
    "oil_gas|Oil and gas|alphavantage|XLE",
    "commerce|Retail and commerce|alphavantage|XRT",
    "computers|Computers and tech|alphavantage|XLK",
    "energy|Clean energy|alphavantage|ICLN",
    "shipping|Shipping and transport|alphavantage|IYT",
    "housing|Housing and homebuilders|alphavantage|XHB",
    "wheat|Wheat|alphavantage|WEAT",
    "corn|Corn|alphavantage|CORN",
    "soybeans|Soybeans|alphavantage|SOYB",
    "coffee|Coffee (London-listed)|alphavantage|COFF.LON",
    "dairy|Dairy (US producer prices, monthly)|fred|WPU023",
    "rice|Rice (Thai export price, monthly)|fred|PRICENPQUSDM",
  ]),
  # key|label|Bank of Canada Valet series
  "ctx_boc": "\n".join([
    "usdcad|USD/CAD exchange rate|FXUSDCAD",
    "policy_rate|Bank of Canada policy rate|V39079",
    "mortgage_5yr|5-year conventional mortgage rate|V80691335",
  ]),
  # key|label|Statistics Canada vector number (Labour Force Survey, seasonally adjusted)
  "ctx_statcan": "\n".join([
    "unemployment_canada|Unemployment rate, Canada|2062815",
    "unemployment_ontario|Unemployment rate, Ontario|2063004",
  ]),
  # city key|city|Environment Canada climate station ID. Pearson Airport sits between Etobicoke and Mississauga.
  "ctx_weather": "\n".join([
    "etobicoke|Etobicoke|6158731",
    "mississauga|Mississauga|6158731",
  ]),
  # team key|team|league
  "ctx_teams": "\n".join([
    "leafs|Maple Leafs|NHL",
    "raptors|Raptors|NBA",
    "blue_jays|Blue Jays|MLB",
    "tfc|Toronto FC|MLS",
    "argonauts|Argonauts|CFL",
    "sceptres|Sceptres|PWHL",
    "tempo|Tempo|WNBA",
  ]),
  # first day|last day (month-day) of the personal tax filing season
  "ctx_tax_season": "02-15|04-30",
  "ctx_province": "ON",
}
SETTING_KEYS = list(DEFAULTS.keys())

EVENT_KINDS = [
  ("cultural", "Religious or cultural day"),
  ("game", "Game"),
  ("season", "Team's season"),
  ("playoff_run", "Team in the playoffs"),
  ("league_playoffs", "League playoffs period"),
  ("champion", "Reigning champion"),
]


# ---------- small helpers ----------

def _setting(key):
  value = access.setting(key)
  return value if value.strip() else DEFAULTS.get(key, "")


def _lines(key, parts):
  """Parses a 'a|b|c' setting into lists of exactly `parts` fields, skipping blanks and # comments."""
  out = []
  for line in _setting(key).splitlines():
    line = line.strip()
    if not line or line.startswith("#"):
      continue
    bits = [b.strip() for b in line.split("|")]
    if len(bits) >= parts and bits[0]:
      out.append(bits[:parts])
  return out


def _secret(name):
  try:
    value = anvil.secrets.get_secret(name)
    return value or None
  except Exception:
    return None


def _day(value):
  if value is None or value == "":
    return toronto_today()
  if isinstance(value, datetime):
    return value.date()
  if isinstance(value, date):
    return value
  return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def _iso(d):
  return d.isoformat() if d else None


def _parse_date(text):
  try:
    return datetime.strptime(str(text)[:10], "%Y-%m-%d").date()
  except (TypeError, ValueError):
    return None


def _nth_sunday(year, month, n):
  d = date(year, month, 1)
  d += timedelta(days=(6 - d.weekday()) % 7)
  return d + timedelta(weeks=n - 1)


def toronto_today():
  """Today's date in Toronto (Eastern Time, with daylight saving from the 2nd Sunday of March to the 1st of November)."""
  utc = datetime.now(anvil.tz.tzutc()).replace(tzinfo=None)
  start = datetime.combine(_nth_sunday(utc.year, 3, 2), datetime.min.time()) + timedelta(hours=7)
  end = datetime.combine(_nth_sunday(utc.year, 11, 1), datetime.min.time()) + timedelta(hours=6)
  offset = 4 if start <= utc < end else 5
  return (utc - timedelta(hours=offset)).date()


def _num(v):
  try:
    if v in (None, "", ".", "<1"):
      return 0.5 if v == "<1" else None
    return float(v)
  except (TypeError, ValueError):
    return None


def _pct(a, b):
  return round((a / b - 1.0) * 100.0, 4) if a is not None and b else None


def _stdev(xs):
  xs = [x for x in xs if x is not None]
  if len(xs) < 2:
    return None
  m = sum(xs) / len(xs)
  return round((sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5, 4)


def _sign(x):
  if x is None:
    return None
  return 1 if x > 0 else -1 if x < 0 else 0


def daily_stats(points, prefix):
  """points: [(date, value)] ascending, all before the day. Price, 1-day and 20-day change, 20-day volatility
  (spread of daily % moves) and direction (+1 up, -1 down over 20 days)."""
  points = [(d, v) for d, v in points if v is not None]
  if not points:
    return {}
  vals = [v for _, v in points]
  last = vals[-1]
  moves = [_pct(vals[i], vals[i - 1]) for i in range(max(1, len(vals) - 20), len(vals))]
  chg20 = _pct(last, vals[-21]) if len(vals) >= 21 else None
  return {prefix + "_value": last, prefix + "_asof": _iso(points[-1][0]),
          prefix + "_chg_1d": _pct(last, vals[-2]) if len(vals) >= 2 else None,
          prefix + "_chg_20d": chg20, prefix + "_vol_20d": _stdev(moves), prefix + "_dir": _sign(chg20)}


def monthly_stats(points, prefix):
  """Monthly series: 1-month and 12-month change, 12-month volatility, direction over the last month."""
  points = [(d, v) for d, v in points if v is not None]
  if not points:
    return {}
  vals = [v for _, v in points]
  last = vals[-1]
  moves = [_pct(vals[i], vals[i - 1]) for i in range(max(1, len(vals) - 12), len(vals))]
  chg1 = _pct(last, vals[-2]) if len(vals) >= 2 else None
  return {prefix + "_value": last, prefix + "_asof": _iso(points[-1][0]), prefix + "_chg_1m": chg1,
          prefix + "_chg_12m": _pct(last, vals[-13]) if len(vals) >= 13 else None,
          prefix + "_vol_12m": _stdev(moves), prefix + "_dir": _sign(chg1)}


def _get(url, **kw):
  return anvil.http.request(url, json=True, timeout=20, **kw)


# ---------- the day's row ----------

def _row(day):
  row = app_tables.daily_context.get(day=day)
  if row is None:
    row = app_tables.daily_context.add_row(day=day, values={}, status={}, updated=access.now())
  return row


def _save(day, values, step, message="ok"):
  row = _row(day)
  merged = dict(row["values"] or {})
  merged.update(values)
  status = dict(row["status"] or {})
  status[step] = message
  row.update(values=merged, status=status, updated=access.now())


def _mark(day, step, message):
  row = _row(day)
  status = dict(row["status"] or {})
  status[step] = message
  row.update(status=status, updated=access.now())


# ---------- collectors (each one is a step) ----------

def collect_holidays(day):
  province = _setting("ctx_province") or "ON"
  base = "https://canada-holidays.ca/api/v1/provinces/{}".format(province)
  official, optional = [], []
  years = {day.year}
  if day.month == 1:
    years.add(day.year - 1)
  if day.month >= 11:
    years.add(day.year + 1)
  for year in sorted(years):
    official += _get("{}?year={}".format(base, year))["province"]["holidays"]
    optional += _get("{}?year={}&optional=true".format(base, year))["province"]["holidays"]

  def when(h):
    return _parse_date(h.get("observedDate") or h.get("date"))

  official_days = {when(h): h for h in official if when(h)}
  optional_days = {when(h): h for h in optional if when(h) and when(h) not in official_days}
  today = official_days.get(day)
  extra = optional_days.get(day)
  upcoming = sorted(d for d in official_days if d > day)
  past = sorted(d for d in official_days if d < day)

  def off(d):
    return d.weekday() >= 5 or d in official_days

  stretch = 0
  if off(day):
    stretch = 1
    d = day - timedelta(days=1)
    while off(d):
      stretch, d = stretch + 1, d - timedelta(days=1)
    d = day + timedelta(days=1)
    while off(d):
      stretch, d = stretch + 1, d + timedelta(days=1)
  return {
    "holiday": 1 if today else 0,
    "holiday_name": (today or {}).get("nameEn", ""),
    "holiday_federal": 1 if today and today.get("federal") else 0,
    "holiday_optional": 1 if extra else 0,
    "holiday_optional_name": (extra or {}).get("nameEn", ""),
    "days_to_next_holiday": (upcoming[0] - day).days if upcoming else None,
    "days_since_last_holiday": (day - past[-1]).days if past else None,
    "long_weekend": 1 if stretch >= 3 else 0,
  }


def collect_boc(day):
  series = _lines("ctx_boc", 3)
  if not series:
    return {}
  names = ",".join(s[2] for s in series)
  start, end = day - timedelta(days=60), day - timedelta(days=1)
  data = _get("https://www.bankofcanada.ca/valet/observations/{}/json?start_date={}&end_date={}".format(
    names, start.isoformat(), end.isoformat()))
  out = {}
  obs = data.get("observations") or []
  for key, _label, code in series:
    points = [(_parse_date(o.get("d")), _num((o.get(code) or {}).get("v"))) for o in obs]
    points = [(d, v) for d, v in points if d and v is not None]
    if key == "usdcad":
      out.update(daily_stats(points, "fx_usdcad"))
    elif points:
      out[key] = points[-1][1]
      out[key + "_asof"] = _iso(points[-1][0])
      changed = [d for (d, v), (_, prev) in zip(points[1:], points[:-1]) if v != prev]
      out[key + "_days_since_change"] = (day - changed[-1]).days if changed else None
  return out


def collect_statcan(day):
  vectors = _lines("ctx_statcan", 3)
  if not vectors:
    return {}
  body = [{"vectorId": int(v[2].lstrip("vV")), "latestN": 14} for v in vectors]
  data = _get("https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods",
              method="POST", data=body)
  by_id = {}
  for item in data or []:
    obj = item.get("object") or {}
    by_id[int(obj.get("vectorId") or 0)] = obj.get("vectorDataPoint") or []
  out = {}
  cutoff = datetime.combine(day, datetime.min.time())
  for key, _label, vec in vectors:
    points = []
    for p in by_id.get(int(vec.lstrip("vV")), []):
      released = str(p.get("releaseTime") or "")[:16]
      try:
        if released and datetime.strptime(released, "%Y-%m-%dT%H:%M") >= cutoff:
          continue  # not yet published at the start of the day
      except ValueError:
        pass
      points.append((_parse_date(p.get("refPer")), _num(p.get("value"))))
    points = sorted((d, v) for d, v in points if d and v is not None)
    if points:
      vals = [v for _, v in points]
      out[key] = vals[-1]
      out[key + "_period"] = points[-1][0].strftime("%Y-%m")
      out[key + "_chg_1m"] = round(vals[-1] - vals[-2], 2) if len(vals) >= 2 else None
      out[key + "_chg_12m"] = round(vals[-1] - vals[-13], 2) if len(vals) >= 13 else None
  return out


def collect_market(day, key):
  markets = {m[0]: m for m in _lines("ctx_markets", 4)}
  if key not in markets:
    raise Exception("No market called '{}' in the settings.".format(key))
  _k, _label, source, symbol = markets[key]
  prefix = "mkt_" + key
  if source == "fred":
    api_key = _secret("fred_key")
    if not api_key:
      raise Exception("Add a free FRED API key as an App Secret named fred_key.")
    known = (day - timedelta(days=1)).isoformat()
    data = _get("https://api.stlouisfed.org/fred/series/observations?series_id={}&api_key={}&file_type=json"
                "&observation_start={}&realtime_start={}&realtime_end={}".format(
                  symbol, api_key, (day - timedelta(days=480)).isoformat(), known, known))
    points = [(_parse_date(o.get("date")), _num(o.get("value"))) for o in data.get("observations") or []]
    return monthly_stats(sorted((d, v) for d, v in points if d), prefix)

  api_key = _secret("alphavantage_key")
  if not api_key:
    raise Exception("Add a free Alpha Vantage key as an App Secret named alphavantage_key.")
  data = _get("https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&outputsize=compact&symbol={}&apikey={}"
              .format(anvil.http.url_encode(symbol), api_key))
  series = data.get("Time Series (Daily)")
  if not series:
    msg = data.get("Note") or data.get("Information") or data.get("Error Message") or "No prices returned."
    raise Exception("Alpha Vantage ({}): {}".format(symbol, str(msg)[:200]))
  points = sorted((_parse_date(d), _num((v or {}).get("4. close"))) for d, v in series.items())
  return daily_stats([(d, v) for d, v in points if d and d < day], prefix)


def _weather_items(station, start, end):
  base = "https://api.weather.gc.ca/collections/climate-daily/items?f=json&CLIMATE_IDENTIFIER={}".format(station)
  data = _get(base + "&datetime={}/{}&limit=40".format(start.isoformat(), end.isoformat()))
  feats = data.get("features") or []
  if not feats:
    data = _get(base + "&sortby=-LOCAL_DATE&limit=40")
    feats = data.get("features") or []
  return [f.get("properties") or {} for f in feats]


def collect_weather(day):
  """Fills the observed weather for the 7 days before `day` (each into its own day's row)."""
  cities = _lines("ctx_weather", 3)
  start, end = day - timedelta(days=7), day - timedelta(days=1)
  per_day = {}
  fetched = {}
  for key, _label, station in cities:
    if station not in fetched:
      fetched[station] = _weather_items(station, start, end)
    for p in fetched[station]:
      d = _parse_date(p.get("LOCAL_DATE"))
      if not d or d < start or d > end:
        continue
      prefix = "weather_" + key
      per_day.setdefault(d, {}).update({
        prefix + "_tmax": _num(p.get("MAX_TEMPERATURE")), prefix + "_tmin": _num(p.get("MIN_TEMPERATURE")),
        prefix + "_tmean": _num(p.get("MEAN_TEMPERATURE")), prefix + "_rain_mm": _num(p.get("TOTAL_RAIN")),
        prefix + "_snow_cm": _num(p.get("TOTAL_SNOW")), prefix + "_precip_mm": _num(p.get("TOTAL_PRECIPITATION")),
        prefix + "_snow_ground_cm": _num(p.get("SNOW_ON_GROUND")),
      })
  for d, values in per_day.items():
    _save(d, values, "weather")
  return {"weather_days_filled": len(per_day)}


def _covers(e, day):
  start = e["start"]
  end = e["end"]
  return start is not None and start <= day and (end is None or day <= end)


def collect_calendar(day):
  events = list(app_tables.context_events.search())
  out = {}
  cultural = [e["name"] for e in events if e["kind"] == "cultural" and _covers(e, day)]
  out["cultural_day"] = 1 if cultural else 0
  out["cultural_names"] = ", ".join(n for n in cultural if n)
  any_game = any_playoffs = 0
  leagues = set()
  for key, _name, league in _lines("ctx_teams", 3):
    mine = [e for e in events if e["team"] == key]
    games = [e for e in mine if e["kind"] == "game" and e["start"] == day]
    home = [g for g in games if "home" in (g["note"] or "").lower()]
    out["sport_{}_season".format(key)] = 1 if any(e["kind"] == "season" and _covers(e, day) for e in mine) else 0
    out["sport_{}_game".format(key)] = 1 if games else 0
    out["sport_{}_home_game".format(key)] = 1 if home else 0
    out["sport_{}_in_playoffs".format(key)] = 1 if any(
      e["kind"] == "playoff_run" and _covers(e, day) for e in mine) else 0
    out["sport_{}_champion".format(key)] = 1 if any(e["kind"] == "champion" and _covers(e, day) for e in mine) else 0
    any_game = any_game or out["sport_{}_game".format(key)]
    any_playoffs = any_playoffs or out["sport_{}_in_playoffs".format(key)]
    leagues.add(league)
  for league in sorted(leagues):
    out["sport_{}_playoffs_on".format(league.lower())] = 1 if any(
      e["kind"] == "league_playoffs" and (e["team"] or "").upper() == league.upper() and _covers(e, day)
      for e in events) else 0
  out["sport_any_game"] = 1 if any_game else 0
  out["sport_any_in_playoffs"] = 1 if any_playoffs else 0

  window = (_setting("ctx_tax_season") + "|").split("|")
  try:
    first = date(day.year, int(window[0][:2]), int(window[0][3:5]))
    last = date(day.year, int(window[1][:2]), int(window[1][3:5]))
    out["tax_season"] = 1 if first <= day <= last else 0
  except (ValueError, IndexError):
    out["tax_season"] = None
  out["day_of_week"] = day.isoweekday()
  out["month"] = day.month
  return out


def collect_business(day):
  """The business's own totals as known at the start of the day."""
  start_of_day = datetime.combine(day, datetime.min.time())

  def before(dt):
    if dt is None:
      return False
    if isinstance(dt, datetime):
      return dt.replace(tzinfo=None) < start_of_day
    return dt < day

  approved = [p for p in app_tables.profiles.search() if p["status"] == access.APPROVED and before(p["approved_at"])]
  subs = [s for s in app_tables.subscriptions.search()
          if before(s["started"]) and (s["ends"] is None or s["ends"] >= day) and s["status"] != "Cancelled"]
  sales = {}
  total = 0.0
  for i in app_tables.invoices.search(status="Paid"):
    paid = i["paid_on"]
    if paid is None or paid.year != day.year or paid >= day:
      continue
    amount = float(i["amount"] or 0)
    total += amount
    label = "{}: {}".format(i["item_type"], i["item_name"]) if i["item_type"] else "Not linked"
    sales[label] = round(sales.get(label, 0.0) + amount, 2)
  return {"total_clients": len(approved), "active_subscriptions": len(subs),
          "sales_ytd": round(total, 2), "sales_ytd_by_item": sales}


# ---------- the plan and the steps ----------

def _steps():
  steps = [("holidays", "Holidays", 0), ("calendar", "Culture, sport and tax season", 0),
           ("boc", "Bank of Canada: USD/CAD and rates", 0), ("statcan", "Statistics Canada: unemployment", 0),
           ("weather", "Weather (past week)", 0), ("business", "Your business totals", 0)]
  first_av = True
  for key, label, source, _symbol in _lines("ctx_markets", 4):
    wait = 0
    if source == "alphavantage":
      wait = 0 if first_av else AV_WAIT_SECONDS
      first_av = False
    steps.append(("market:" + key, label, wait))
  return steps


def _require_collector():
  """The admin (from the browser) or a trusted Uplink script using the app's server Uplink key."""
  caller = getattr(anvil.server.context, "remote_caller", None)
  if caller is not None and getattr(caller, "type", "") == "uplink" and getattr(caller, "is_trusted", False):
    return
  access.require_admin()


@anvil.server.callable
def context_plan(day=None):
  """The steps to collect for a day (default: today in Toronto). Wait `wait` seconds before each step."""
  _require_collector()
  d = _day(day)
  return {"day": d.isoformat(), "steps": [{"id": s, "label": label, "wait": wait} for s, label, wait in _steps()]}


@anvil.server.callable
def context_run_step(day, step_id):
  """Runs one step and saves its values. Never raises for a source problem: the error is recorded on the day."""
  _require_collector()
  d = _day(day)
  try:
    if step_id == "holidays":
      values = collect_holidays(d)
    elif step_id == "calendar":
      values = collect_calendar(d)
    elif step_id == "boc":
      values = collect_boc(d)
    elif step_id == "statcan":
      values = collect_statcan(d)
    elif step_id == "weather":
      values = collect_weather(d)
    elif step_id == "business":
      values = collect_business(d)
    elif str(step_id).startswith("market:"):
      values = collect_market(d, str(step_id)[7:])
    else:
      raise Exception("Unknown step: {}".format(step_id))
    _save(d, values, step_id)
    return {"ok": True, "message": "{} value(s)".format(len(values))}
  except anvil.http.HttpError as e:
    message = "error: the source answered {}".format(getattr(e, "status", "with an error"))
  except Exception as e:
    message = "error: {}".format(str(e)[:300])
  _mark(d, step_id, message)
  return {"ok": False, "message": message}


# ---------- admin portal ----------

@anvil.server.callable
def admin_context_overview(days=21):
  access.require_admin()
  today = toronto_today()
  rows = {r["day"]: r for r in app_tables.daily_context.search(tables.order_by("day", ascending=False))
          if r["day"] is not None and r["day"] > today - timedelta(days=days)}
  step_ids = [s for s, _l, _w in _steps()]
  out = []
  for i in range(days):
    d = today - timedelta(days=i)
    r = rows.get(d)
    status = dict(r["status"] or {}) if r else {}
    errors = ["{}: {}".format(k, v[7:]) for k, v in status.items() if str(v).startswith("error")]
    done = len([s for s in step_ids if status.get(s) == "ok"])
    out.append({"day": d, "done": done, "steps": len(step_ids), "errors": errors,
                "values": len(r["values"] or {}) if r else 0, "updated": r["updated"] if r else None})
  return {
    "days": out,
    "settings": {k: _setting(k) for k in SETTING_KEYS},
    "secrets": {"alphavantage_key": _secret("alphavantage_key") is not None,
                "fred_key": _secret("fred_key") is not None},
    "total_days": len(app_tables.daily_context.search()),
  }


@anvil.server.callable
def admin_context_day(day):
  access.require_admin()
  r = app_tables.daily_context.get(day=_day(day))
  if r is None:
    return {"day": _day(day), "values": {}, "status": {}}
  return {"day": r["day"], "values": dict(r["values"] or {}), "status": dict(r["status"] or {}),
          "updated": r["updated"]}


@anvil.server.callable
def admin_context_save_settings(data):
  access.require_admin()
  for k in SETTING_KEYS:
    if k in (data or {}):
      value = str(data[k] or "").strip()
      access.set_setting(k, "" if value == DEFAULTS[k] else value)  # blank = use the default
  access.log(None, "Outside data settings saved", "", by_admin=True)


def _event_dict(e):
  return {"id": e.get_id(), "kind": e["kind"], "name": e["name"] or "", "team": e["team"] or "", "start": e["start"],
          "end": e["end"], "note": e["note"] or ""}


@anvil.server.callable
def admin_context_events(kind=None, team=None, upcoming_only=False):
  access.require_admin()
  today = toronto_today()
  out = []
  for e in app_tables.context_events.search(tables.order_by("start")):
    if kind and e["kind"] != kind:
      continue
    if team and e["team"] != team:
      continue
    if upcoming_only and (e["end"] or e["start"]) is not None and (e["end"] or e["start"]) < today:
      continue
    out.append(_event_dict(e))
  return out


@anvil.server.callable
def admin_context_teams():
  access.require_admin()
  return [{"key": k, "name": n, "league": l} for k, n, l in _lines("ctx_teams", 3)]


@anvil.server.callable
def admin_context_save_event(event_id, data):
  access.require_admin()
  kind = data.get("kind")
  if kind not in [k for k, _ in EVENT_KINDS]:
    raise Exception("Choose what kind of date this is.")
  if data.get("start") is None:
    raise Exception("Add the start date.")
  if data.get("end") is not None and data["end"] < data["start"]:
    raise Exception("The end date is before the start date.")
  start = _day(data["start"])
  end = start if kind == "game" else (_day(data["end"]) if data.get("end") is not None else None)
  if event_id:
    e = access.must(app_tables.context_events.get_by_id(event_id))
  else:
    e = app_tables.context_events.add_row(created=access.now())
  e.update(kind=str(kind), name=str(data.get("name") or "").strip(), team=str(data.get("team") or "").strip(),
           start=start, end=end, note=str(data.get("note") or "").strip())


@anvil.server.callable
def admin_context_delete_event(event_id):
  access.require_admin()
  e = app_tables.context_events.get_by_id(event_id)
  if e is not None:
    e.delete()


@anvil.server.callable
def admin_context_import_games(team_key, text, replace_from=None):
  """Adds a team's games from pasted lines: 'YYYY-MM-DD, opponent, home' (opponent and home/away optional).
  With replace_from, that team's games on or after that date are replaced."""
  access.require_admin()
  if team_key not in [t[0] for t in _lines("ctx_teams", 3)]:
    raise Exception("Choose a team.")
  games: "list[tuple[date, str, str]]" = []
  problems = []
  for n, line in enumerate((text or "").splitlines(), 1):
    line = line.strip()
    if not line or line.startswith("#"):
      continue
    bits = [b.strip() for b in line.replace("\t", ",").split(",")]
    d = _parse_date(bits[0])
    if d is None:
      problems.append(n)
      continue
    where = (bits[2] if len(bits) > 2 else "").lower()
    games.append((d, bits[1] if len(bits) > 1 else "", "home" if where.startswith("h") else
                  "away" if where.startswith("a") else ""))
  if problems:
    raise Exception("These lines don't start with a date like 2027-04-01: {}".format(
      ", ".join(str(p) for p in problems[:10])))
  if replace_from is not None:
    for e in app_tables.context_events.search(kind="game", team=team_key):
      if e["start"] is not None and e["start"] >= replace_from:
        e.delete()
  existing = {(e["start"]) for e in app_tables.context_events.search(kind="game", team=team_key)}
  added = 0
  for d, opponent, where in games:
    if d in existing:
      continue
    app_tables.context_events.add_row(kind="game", team=team_key, name=opponent, start=d, end=d, note=where,
                                      created=access.now())
    existing.add(d)
    added += 1
  return {"added": added, "skipped": len(games) - added}


# ---------- Google Trends (imported from the Trends website's CSV export) ----------

def parse_trends_csv(text):
  """Reads a Google Trends 'Interest over time' CSV. Returns [(term, geo, week, value)]."""
  lines = [l for l in (text or "").replace("\r", "").split("\n")]
  header_at = None
  for i, line in enumerate(lines):
    first = line.split(",")[0].strip().lower()
    if first in ("week", "day", "month", "time"):
      header_at = i
      break
  if header_at is None:
    raise Exception("This doesn't look like a Google Trends 'Interest over time' export.")
  import csv
  rows = list(csv.reader(lines[header_at:]))
  header = rows[0]
  terms = []
  for col in header[1:]:
    term, geo = col, ""
    if ": (" in col and col.endswith(")"):
      term, geo = col[:col.rindex(": (")], col[col.rindex(": (") + 3:-1]
    terms.append((term.strip(), geo.strip()))
  out = []
  for r in rows[1:]:
    if not r or not r[0].strip():
      continue
    d = _parse_date(r[0].strip())
    if d is None:
      continue
    for (term, geo), cell in zip(terms, r[1:]):
      v = _num(cell.strip())
      if v is not None:
        out.append((term, geo, d, v))
  return out


@anvil.server.callable
def admin_trends_import(file, group):
  access.require_admin()
  if file is None:
    raise Exception("Choose the CSV file you downloaded from Google Trends.")
  text = file.get_bytes().decode("utf-8-sig", "replace")
  points = parse_trends_csv(text)
  existing = {}
  terms = set(p[0] for p in points)
  for r in app_tables.trend_points.search():
    if r["term"] in terms:
      existing[(r["term"], r["geo"] or "", r["week"])] = r
  added = updated = 0
  for term, geo, week, value in points:
    r = existing.get((term, geo, week))
    if r is not None:
      if r["value"] != value:
        r.update(value=value, imported=access.now())
        updated += 1
    else:
      app_tables.trend_points.add_row(term=term, term_group=group or "", geo=geo, week=week, value=value,
                                      imported=access.now())
      added += 1
  access.log(None, "Google Trends imported", "{} terms, {} new points".format(len(terms), added), by_admin=True)
  return {"terms": len(terms), "added": added, "updated": updated}


@anvil.server.callable
def admin_trends_summary():
  access.require_admin()
  latest = {}
  for r in app_tables.trend_points.search():
    k = (r["term"], r["geo"] or "", r["term_group"] or "")
    cur = latest.get(k)
    if cur is None or (r["week"] and r["week"] > cur["week"]):
      latest[k] = {"term": r["term"], "geo": r["geo"] or "", "group": r["term_group"] or "", "week": r["week"],
                   "value": r["value"], "points": (cur or {}).get("points", 0) + 1}
    else:
      cur["points"] += 1
  return sorted(latest.values(), key=lambda x: (x["group"], x["term"]))
