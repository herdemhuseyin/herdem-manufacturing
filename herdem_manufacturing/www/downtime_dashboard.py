# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Full-screen "Canli Durma Panosu" (live downtime board).
#
#   /downtime-dashboard
#
# Shows every workstation that currently has an open Downtime Entry as an image
# card, with the stop time and a live "down for" counter. Intended for a
# shop-floor monitor / TV; requires a logged-in user.

import frappe

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/downtime-dashboard"
		raise frappe.Redirect

	from herdem_manufacturing.api import get_active_downtimes
	from herdem_manufacturing.boot import board_asset_version

	# Cache buster for the renderer (see boot.py).
	context.asset_version = board_asset_version()

	# Server-rendered so the first paint is instant; the page keeps updating
	# itself from the API afterwards.
	context.downtimes = get_active_downtimes()
	return context
