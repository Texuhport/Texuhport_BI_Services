"""The 'Create account' form: account details, business details and agreement to the Terms and Privacy policy."""
from anvil import *
import anvil.server

from . import ui
from .console_pages import BUSINESS_TYPES, HEARD_ABOUT, GOOGLE_PROFILE

REFERRAL = "Referral from a client or friend"


def _show_agreement(a):
  panel = ColumnPanel()
  panel.add_component(ui.muted("Version {}".format(a["version"])))
  panel.add_component(ui.md(a["body"]))
  alert(content=panel, title=a["title"], large=True)


def signup_dialog():
  """Shows the sign-up form until the account is created or the person cancels.
  Returns the new user's whoami dict, or None if cancelled."""
  try:
    agreements = anvil.server.call("get_signup_agreements")
  except Exception:
    agreements = []

  email = ui.textbox("", "you@yourbusiness.com", "email")
  password = ui.textbox("", "At least 8 characters", "password")
  password2 = ui.textbox("", "Type it again", "password")
  business_name = ui.textbox("", "Your business name")
  business_type = ui.dropdown(BUSINESS_TYPES, None, "Choose your type of business…")
  contact_name = ui.textbox("", "Your full name")
  city = ui.textbox("", "e.g. Etobicoke or Mississauga")
  phone = ui.textbox("", "Optional", "tel")
  address = ui.textbox("", "Optional")
  website = ui.textbox("", "Optional: yourbusiness.com or your Instagram page")
  google = ui.dropdown(GOOGLE_PROFILE, None, "Choose…")
  heard = ui.dropdown(HEARD_ABOUT, None, "Choose…")
  referred = ui.textbox("", "Their name or business name")
  referred_field = ui.field("Who referred you?", referred)
  referred_field.visible = False

  def heard_changed(**e):
    referred_field.visible = heard.selected_value == REFERRAL
  heard.set_event_handler("change", heard_changed)
  agree = CheckBox(text="I agree to the Terms of Service and the Privacy & Data Handling policy", checked=False)
  error = ui.text("", role="error-text")
  error.visible = False

  panel = ColumnPanel()
  panel.add_component(ui.muted("Create a free account to request consultations, ask about services and work with "
                               "Texuhport BI. New accounts are reviewed before uploads and billing open."))
  panel.add_component(ui.text("Your account", role="section-title"))
  panel.add_component(ui.field("Email", email))
  panel.add_component(ui.field("Password", password))
  panel.add_component(ui.field("Confirm password", password2))
  panel.add_component(ui.text("Your business", role="section-title"))
  panel.add_component(ui.field("Business name", business_name))
  panel.add_component(ui.field("Type of business", business_type))
  panel.add_component(ui.field("Your name", contact_name))
  panel.add_component(ui.field("City", city))
  panel.add_component(ui.field("Phone (optional)", phone))
  panel.add_component(ui.field("Address (optional)", address))
  panel.add_component(ui.field("Website (optional)", website))
  panel.add_component(ui.field("Does your business have a Google Business Profile?", google,
                               "The listing that shows your business on Google Maps and in search."))
  panel.add_component(ui.field("How did you hear about Texuhport BI?", heard))
  panel.add_component(referred_field)
  panel.add_component(ui.text("Agreements", role="section-title"))
  if agreements:
    links = FlowPanel(gap="medium")
    for a in agreements:
      links.add_component(ui.link("Read the " + a["title"], lambda a=a: _show_agreement(a)))
    panel.add_component(links)
  panel.add_component(agree)
  panel.add_component(error)
  panel.add_component(ui.row(
    ui.button("Cancel", lambda: panel.raise_event("x-close-alert", value=False), role="raised"),
    ui.button("Create account", lambda: panel.raise_event("x-close-alert", value=True)),
    align="right"))

  while True:
    if not alert(content=panel, title="Create your account", large=True, buttons=[], dismissible=False):
      return None
    problem = _check(email.text, password.text, password2.text, business_name.text, business_type.selected_value,
                     contact_name.text, city.text, heard.selected_value, agree.checked)
    if problem:
      error.text = problem
      error.visible = True
      continue
    details = {
      "business_name": business_name.text, "business_type": business_type.selected_value,
      "contact_name": contact_name.text, "city": city.text, "phone": phone.text,
      "address": address.text, "website": website.text, "has_google_profile": google.selected_value,
      "heard_about": heard.selected_value,
      "referred_by_name": referred.text if heard.selected_value == REFERRAL else "",
    }
    try:
      with Notification("Creating your account…"):
        return anvil.server.call("sign_up", email.text, password.text, details, agree.checked)
    except Exception as e:
      msg = str(e)
      if ":" in msg and msg.split(":")[0].endswith("Error"):
        msg = msg.split(":", 1)[1].strip()
      error.text = msg or "Your account couldn't be created. Please try again."
      error.visible = True


def _check(email, pw, pw2, business_name, business_type, contact_name, city, heard, agreed):
  for value, label in [(email, "your email"), (business_name, "your business name"), (business_type, "your type of business"),
                       (contact_name, "your name"), (city, "your city"), (heard, "how you heard about Texuhport BI")]:
    if not str(value or "").strip():
      return "Please enter {}.".format(label)
  if "@" not in str(email):
    return "Please enter a valid email address."
  if len(pw or "") < 8:
    return "Please choose a password of at least 8 characters."
  if pw != pw2:
    return "The two passwords don't match."
  if not agreed:
    return "Please tick the box to agree to the Terms of Service and the Privacy & Data Handling policy."
  return None
