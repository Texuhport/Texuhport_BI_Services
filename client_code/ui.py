"""Small building blocks used by every page, so the site looks consistent.

Colour code (matches the services menu and posters):
  money  -> green   (role "money", "price-big")
  time   -> blue    (role "time")
  links  -> gold    (role "gold")
"""
from anvil import *
import anvil.server

try:
  import anvil.tz as _tz
except Exception:
  _tz = None


# ---------- text ----------

def h1(text):
  return Label(text=text, role="page-title")


def h2(text):
  return Label(text=text, role="section-title")


def text(t, role=None, bold=False, **kw):
  lbl = Label(text=t, bold=bold, **kw)
  if role:
    lbl.role = role
  return lbl


def muted(t):
  return Label(text=t, role="muted")


def md(content):
  return RichText(content=content or "", format="markdown")


def money_label(t, big=False):
  return Label(text=t, role="price-big" if big else "money")


def time_label(t):
  return Label(text=t, role="time")


def pill(t, kind=""):
  lbl = Label(text=t, role="pill")
  if kind:
    lbl.tag.kind = kind
  return lbl


def status_pill(status):
  return Label(text=status or "", role="pill")


# ---------- layout ----------

def card(*components, role="card"):
  c = ColumnPanel(role=role)
  for comp in components:
    if comp is not None:
      c.add_component(comp)
  return c


def stack(*components, role=None):
  c = ColumnPanel()
  if role:
    c.role = role
  for comp in components:
    if comp is not None:
      c.add_component(comp)
  return c


def row(*components, align="left", spacing="small"):
  """spacing is the gap between items: none, small, medium or large."""
  f = FlowPanel(align=align, gap=spacing)
  for comp in components:
    if comp is not None:
      f.add_component(comp)
  return f


def grid(components, width=300, fill=False):
  """Lays cards out in rows that use the full page width.

  width: the smallest a card may get before the row wraps (200, 250, 300 or 340).
  fill:  True stretches the cards to fill the row even when there are only a few
         (used for short fixed sets like the 5 phases or the dashboard numbers).
  """
  size = 200 if width <= 220 else 250 if width <= 270 else 300 if width <= 320 else 340
  roles = ["equal-height", "grid-{}".format(size)]
  if fill:
    roles.append("grid-fill")
  f = FlowPanel(gap="medium", role=roles)
  for comp in components:
    f.add_component(comp)
  return f


def spacer(h=16):
  return Spacer(height=h)


# ---------- actions ----------

def button(label, handler, role="primary-color", icon=None, enabled=True):
  b = Button(text=label, role=role, enabled=enabled)
  if icon:
    b.icon = icon
  b.set_event_handler("click", lambda **e: handler())
  return b


def link(label, handler, role="gold"):
  l = Link(text=label, role=role)
  l.set_event_handler("click", lambda **e: handler())
  return l


def tabs(items, selected, on_select):
  """items: list of (key, label). Returns a row of tab links."""
  f = FlowPanel(gap="small", role="tabs")
  for key, label in items:
    l = Link(text=label, role="tab-selected" if key == selected else "tab")
    l.set_event_handler("click", lambda k=key, **e: on_select(k))
    f.add_component(l)
  return f


def chips(items, selected, on_select):
  f = FlowPanel(gap="small")
  for key, label in items:
    b = Button(text=label, role="chip-selected" if key == selected else "chip")
    b.set_event_handler("click", lambda k=key, **e: on_select(k))
    f.add_component(b)
  return f


def notify(msg):
  Notification(msg, timeout=4).show()


def call(fn_name, *args, **kwargs):
  """Calls a server function and shows any error as a friendly message.
  Returns (ok, result)."""
  try:
    return True, anvil.server.call(fn_name, *args, **kwargs)
  except Exception as e:
    msg = str(e)
    if ":" in msg and msg.split(":")[0].endswith("Error"):
      msg = msg.split(":", 1)[1].strip()
    alert(msg or "Something went wrong. Please try again.", title="Couldn't finish that")
    return False, None


# ---------- form fields ----------

def field(label, component, hint=None):
  c = ColumnPanel()
  c.add_component(Label(text=label, role="input-prompt"))
  c.add_component(component)
  if hint:
    c.add_component(Label(text=hint, role="muted"))
  return c


def textbox(value="", placeholder="", kind="text"):
  return TextBox(text=str(value or ""), placeholder=placeholder, type=kind)


def textarea(value="", placeholder="", height=120):
  return TextArea(text=str(value or ""), placeholder=placeholder, height="{}px".format(height))


def dropdown(options, value=None, placeholder="Choose…"):
  d = DropDown(items=list(options), include_placeholder=True, placeholder=placeholder)
  if value in options or value in [o[1] for o in options if isinstance(o, tuple)]:
    d.selected_value = value
  return d


def numberbox(value=None, placeholder=""):
  tb = TextBox(placeholder=placeholder, type="number")
  if value not in (None, ""):
    tb.text = str(value)
  return tb


def datebox(value=None, with_time=False):
  d = DatePicker(pick_time=with_time, format="%a %d %b %Y, %I:%M %p" if with_time else "%d %b %Y")
  d.date = value
  return d


def form_dialog(title, fields, save_label="Save", width_large=True):
  """fields: list of (key, label, component[, hint]). Shows a dialog and returns
  a dict of values, or None if cancelled."""
  panel = ColumnPanel()
  comps = {}
  for f in fields:
    key, label, comp = f[0], f[1], f[2]
    hint = f[3] if len(f) > 3 else None
    comps[key] = comp
    panel.add_component(field(label, comp, hint) if label else comp)
  btns = FlowPanel(align="right")
  cancel = Button(text="Cancel")
  save = Button(text=save_label, role="primary-color")
  cancel.set_event_handler("click", lambda **e: panel.raise_event("x-close-alert", value=False))
  save.set_event_handler("click", lambda **e: panel.raise_event("x-close-alert", value=True))
  btns.add_component(cancel)
  btns.add_component(save)
  panel.add_component(btns)
  ok = alert(content=panel, title=title, large=width_large, buttons=[], dismissible=True)
  if not ok:
    return None
  return {k: value_of(c) for k, c in comps.items()}


def value_of(c):
  if isinstance(c, (TextBox, TextArea)):
    return c.text
  if isinstance(c, DropDown):
    return c.selected_value
  if isinstance(c, DatePicker):
    return c.date
  if isinstance(c, CheckBox):
    return c.checked
  if isinstance(c, FileLoader):
    return list(c.files or [])
  return None


# ---------- formatting ----------

def fmt_money(n):
  try:
    return "${:,.2f}".format(float(n or 0))
  except Exception:
    return str(n)


def local(dt):
  if dt is None:
    return None
  try:
    if getattr(dt, "tzinfo", None) is not None and _tz is not None:
      return dt.astimezone(_tz.tzlocal())
  except Exception:
    pass
  return dt


def fmt_date(d):
  if not d:
    return "—"
  try:
    return local(d).strftime("%d %b %Y") if hasattr(d, "hour") else d.strftime("%d %b %Y")
  except Exception:
    return str(d)


def fmt_dt(dt):
  if not dt:
    return "—"
  try:
    return local(dt).strftime("%a %d %b %Y, %I:%M %p")
  except Exception:
    return str(dt)


def scroll_top():
  try:
    from anvil.js import window
    window.scrollTo(0, 0)
  except Exception:
    pass


def account_bar(current):
  """Console / Admin / Sign out buttons at the top of signed-in pages, so they're always reachable."""
  from . import state
  bar = FlowPanel(align="right", gap="small", role="account-bar")
  if state.is_admin():
    bar.add_component(button("Admin portal", lambda: state.go("admin"),
                             role="primary-color" if current == "admin" else "raised"))
  bar.add_component(button("My console", lambda: state.go("console"),
                           role="primary-color" if current == "console" else "raised"))
  bar.add_component(button("Sign out", lambda: state.sign_out(), role="raised"))
  return bar
