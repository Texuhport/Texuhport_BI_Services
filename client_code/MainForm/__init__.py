from ._anvil_designer import MainFormTemplate
from anvil import *
import anvil.server
import anvil.users

from .. import state
from .. import ui
from .. import public_pages
from .. import console_pages
from .. import admin_pages

PUBLIC = {
  "home": public_pages.home_page,
  "services": public_pages.services_page,
  "packages": public_pages.packages_page,
  "finder": public_pages.finder_page,
}


class MainForm(MainFormTemplate):
  """The page frame: top bar with navigation, and a content area that each page fills."""

  def __init__(self, **properties):
    self.init_components(**properties)
    setattr(state, "main", self)
    self.title_link.set_event_handler("click", lambda **e: self.go("home"))
    try:
      state.refresh_user()
    except Exception:
      state.user = None
    self.build_nav()
    page, kwargs = self._from_hash()
    self.go(page, **kwargs)

  # ---------- navigation ----------

  def build_nav(self):
    self.nav_panel.clear()
    for key, label in [("services", "Services"), ("packages", "Packages"), ("finder", "Find your package")]:
      self.nav_panel.add_component(self._nav_link(label, key))
    if state.user:
      if state.is_admin():
        self.nav_panel.add_component(self._nav_link("Admin", "admin"))
      self.nav_panel.add_component(self._nav_link("My console", "console"))
      out = Link(text="Sign out", role="nav-link")
      out.set_event_handler("click", lambda **e: state.sign_out())
      self.nav_panel.add_component(out)
    else:
      sign_in = Link(text="Sign in", role="nav-link")
      sign_in.set_event_handler("click", lambda **e: state.sign_in())
      self.nav_panel.add_component(sign_in)
      self.nav_panel.add_component(ui.button("Create account", lambda: state.sign_in(signup=True), role="secondary-color"))

  def _nav_link(self, label, page):
    l = Link(text=label, role="nav-link")
    l.set_event_handler("click", lambda **e: self.go(page))
    return l

  def go(self, page, **kwargs):
    self.content_panel.clear()
    if page in ("console", "admin") and not state.user:
      if not state.sign_in():
        page = "home"
      else:
        return
    if page == "admin" and not state.is_admin():
      page = "console"
    try:
      if page == "console":
        content = console_pages.console_page(**kwargs)
      elif page == "admin":
        content = admin_pages.admin_page(**kwargs)
      else:
        content = PUBLIC.get(page, public_pages.home_page)(**kwargs)
    except Exception as e:
      msg = str(e)
      if "AppTables" in msg or "app_tables" in msg or "No such column" in msg:
        # The database tables in anvil.yaml haven't been created in Anvil yet.
        content = ui.card(
          ui.h2("This site is still being set up"),
          ui.text("Please check back soon."),
          ui.muted("Admin: the database tables haven't been created yet. In the Anvil editor, open Data and accept "
                   "the prompt to apply the schema from anvil.yaml, then reload."))
      else:
        content = ui.card(ui.h2("Something went wrong"), ui.text(msg),
                          ui.button("Back to home", lambda: self.go("home")))
    self.content_panel.add_component(content, full_width_row=True)
    self.content_panel.add_component(public_pages.footer(), full_width_row=True)
    self._to_hash(page, kwargs)
    ui.scroll_top()

  # Simple deep links: #services, #packages, #finder, #console, #admin
  def _from_hash(self):
    try:
      h = get_url_hash()
    except Exception:
      h = ""
    if isinstance(h, dict) or not h:
      return "home", {}
    h = str(h).strip("#")
    if h in PUBLIC or h in ("console", "admin"):
      return h, {}
    return "home", {}

  def _to_hash(self, page, kwargs):
    try:
      set_url_hash("" if page == "home" else page)
    except Exception:
      pass
