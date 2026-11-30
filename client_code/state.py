"""Session state shared by all pages: who is signed in, the cached catalogue, and navigation."""
import anvil.server
import anvil.users

user = None      # dict from the server's whoami(), or None when signed out
catalog = None   # cached public catalogue
main = None      # the MainForm, set when it opens


def refresh_user():
  global user
  user = anvil.server.call("whoami")
  return user


def get_catalog(force=False):
  global catalog
  if catalog is None or force:
    catalog = anvil.server.call("get_catalog")
  return catalog


def go(page, **kwargs):
  if main is not None:
    main.go(page, **kwargs)


def is_admin():
  return bool(user and user.get("is_admin"))


def is_approved():
  return bool(user and (user.get("is_admin") or user.get("status") == "approved"))


def sign_in(signup=False):
  global user
  if signup:
    u = anvil.users.signup_with_form(allow_cancel=True)
  else:
    u = anvil.users.login_with_form(allow_cancel=True, show_signup_option=True, allow_remembered=True)
  if not u:
    return False
  user = anvil.server.call("ensure_profile")
  if main is not None:
    main.build_nav()
    main.go("admin" if is_admin() else "console")
  return True


def sign_out():
  global user
  anvil.users.logout()
  user = None
  if main is not None:
    main.build_nav()
    main.go("home")
