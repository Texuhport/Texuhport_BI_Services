"""Embeds your Calendly booking page and records each booking against the signed-in client.

Uses Calendly's advanced embed (Calendly.initInlineWidget) and listens for the
'calendly.event_scheduled' message Calendly posts to the page when someone books.
"""
from anvil import *
import anvil.server
import anvil.js
from anvil.js import window

from . import ui

WIDGET_JS = "https://assets.calendly.com/assets/external/widget.js"

_listening = [False]
_on_booked = [None]   # the handler for the calendar currently on screen


def _on_message(e):
  try:
    data = e.data
    if not data or data.event != "calendly.event_scheduled":
      return
    payload = data.payload
    event_uri = payload.event.uri
    invitee_uri = payload.invitee.uri
  except Exception:
    return
  handler = _on_booked[0]
  if handler is not None:
    handler(event_uri, invitee_uri)


def _ensure_listener():
  if not _listening[0]:
    window.addEventListener("message", _on_message)
    _listening[0] = True


def calendar(url, name, email, on_booked, height=720):
  """Returns a panel holding the Calendly calendar. on_booked(info) runs after a booking is recorded."""
  holder = ColumnPanel()
  status = ui.muted("Loading the calendar…")
  box = ColumnPanel()
  holder.add_component(status)
  holder.add_component(box)

  def booked(event_uri, invitee_uri):
    try:
      info = anvil.server.call("record_calendly_booking", event_uri, invitee_uri)
    except Exception as err:
      alert("Your booking is confirmed in Calendly, but it couldn't be added to your console yet: {}".format(err))
      return
    on_booked(info)

  def start(**e):
    _on_booked[0] = booked
    _ensure_listener()
    node = anvil.js.get_dom_node(box)
    node.style.minWidth = "320px"
    node.style.height = "{}px".format(height)

    def init(*args):
      try:
        window.Calendly.initInlineWidget({
          "url": url,
          "parentElement": node,
          "prefill": {"name": name or "", "email": email or ""},
        })
        status.visible = False
      except Exception:
        status.text = "The calendar couldn't load. You can book at " + url

    if getattr(window, "Calendly", None) is not None:
      init()
    else:
      script = window.document.createElement("script")
      script.setAttribute("src", WIDGET_JS)
      script.addEventListener("load", init)
      body = window.document.body
      if body is not None:
        body.appendChild(script)

  holder.set_event_handler("show", start)
  return holder
