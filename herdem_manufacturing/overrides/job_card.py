# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Job Card override.
#
# IMPORTANT: Time-log overlap validation is intentionally DISABLED here.
#
# Upstream `validate_time_logs` used to call `self.get_overlap_for(...)` and
# raise `OverlapError` when an employee / workstation had overlapping time
# logs. That block was commented out directly in erpnext core; it is now
# overridden here instead.
#
# This affects ALL Job Cards, not only the Pause/Resume feature. To restore
# the stock behaviour, delete this override (and the matching entry in
# hooks.py) or re-add the overlap block below.

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, time_diff_in_hours

from erpnext.manufacturing.doctype.job_card.job_card import JobCard


class HerdemJobCard(JobCard):
	def validate_time_logs(self):
		self.total_time_in_mins = 0.0
		self.total_completed_qty = 0.0

		if self.get("time_logs"):
			for d in self.get("time_logs"):
				if d.to_time and get_datetime(d.from_time) > get_datetime(d.to_time):
					frappe.throw(_("Row {0}: From time must be less than to time").format(d.idx))

				# -----------------------------------------------------------------
				# Herdem customization: overlap validation removed.
				#
				# Original upstream code:
				#
				#   open_job_cards = []
				#   if d.get("employee"):
				#       open_job_cards = self.get_open_job_cards(
				#           d.get("employee"), workstation=self.workstation
				#       )
				#   data = self.get_overlap_for(d, open_job_cards=open_job_cards)
				#   if data:
				#       frappe.throw(
				#           _("Row {0}: From Time and To Time of {1} is overlapping with {2}")
				#           .format(d.idx, self.name, data.name),
				#           OverlapError,
				#       )
				# -----------------------------------------------------------------

				if d.from_time and d.to_time:
					d.time_in_mins = time_diff_in_hours(d.to_time, d.from_time) * 60
					self.total_time_in_mins += d.time_in_mins

				if d.completed_qty and not self.sub_operations:
					self.total_completed_qty += d.completed_qty

			self.total_completed_qty = flt(
				self.total_completed_qty, self.precision("total_completed_qty")
			)

		for row in self.sub_operations:
			self.total_completed_qty += row.completed_qty
