# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime Entry: keep the read-only `custom_durma_saati` field (hours) in
# sync with the standard `downtime` field (minutes), so dashboards can chart
# durations in hours. Only active on sites where the Custom Field exists
# (erbend.herdem.com, created by setup.py).

import frappe
from frappe.utils import flt, time_diff_in_hours


def on_validate(doc, method=None):
	if not frappe.get_meta("Downtime Entry").has_field("custom_durma_saati"):
		return

	if doc.get("downtime"):
		hours = flt(doc.downtime) / 60.0
	elif doc.from_time and doc.to_time:
		# the standard controller computes `downtime` in its own validate();
		# fall back to the raw timestamps so the hours field is never empty
		hours = flt(time_diff_in_hours(str(doc.to_time), str(doc.from_time)))
	else:
		hours = 0.0

	doc.custom_durma_saati = round(hours, 4)
