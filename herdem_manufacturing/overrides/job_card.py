# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Job Card override.
#
# IMPORTANT: Time-log overlap validation is intentionally DISABLED here.
#
# ERPNext raises an OverlapError when an employee / workstation has overlapping
# time logs. The factory allows this (several people working on the same card,
# overlapping shifts), so the check is skipped.
#
# Only the overlap step is overridden. `validate_time_logs()` itself must stay
# from ERPNext core: in v16 it has a `save` argument (called as
# `validate_time_logs(save=True)` from `add_time_logs`/`complete_job_card`) and
# it maintains the v16 time totals. Copying the whole method here broke
# "Complete" with:
#   HerdemJobCard.validate_time_logs() got an unexpected keyword argument 'save'
#
# This affects ALL Job Cards, not only the Pause/Resume feature. To restore the
# stock behaviour, delete this override (and the matching entry in hooks.py).

from erpnext.manufacturing.doctype.job_card.job_card import JobCard

import frappe
from frappe.utils import flt


class HerdemJobCard(JobCard):
	def validate_overlap_in_time_log(self, d):
		# Herdem customization: overlap validation removed on purpose.
		return

	def complete_job_card(self, **kwargs):
		"""Make sure the completed qty actually lands on a time log.

		ERPNext books the completed qty on a time log while closing it
		(`add_time_logs(..., to_time=...)`) and has two fragile assumptions:

		1. There is an *open* time log. A card left "Work In Progress" after
		   its timer was closed (pause, shift end, legacy data) completed
		   15 pcs and got "Total Completed Qty (0.0) ... must add up to the
		   Qty to Manufacture (15.0)" because no row received the qty.
		2. The open log belongs to the **last row of the employees table**.
		   That table is deduplicated in time_logs order, so on a card worked
		   by two operators (ISE-26-01789: SN-00010 + SN-00039) the open log
		   of SN-00010 is not last and the qty was silently dropped again.

		Both are repaired before handing over to core: ensure exactly one open
		time log exists, and point the employees table at its operator so core
		closes that row and writes `completed_qty` on it.
		"""
		kwargs = frappe._dict(kwargs or {})
		self.prepare_completion_time_log(kwargs)
		return super().complete_job_card(**kwargs)

	def prepare_completion_time_log(self, kwargs):
		qty = flt(kwargs.get("qty"))
		end_time = kwargs.get("end_time")
		if qty <= 0 or not end_time:
			return

		open_logs = [row for row in self.time_logs if row.from_time and not row.to_time]
		if not open_logs:
			# No running timer: book the qty on a zero-duration row at completion.
			self.append(
				"time_logs",
				{
					"from_time": end_time,
					"employee": self.get_last_operator(),
					"completed_qty": 0,
				},
			)
			open_logs = [self.time_logs[-1]]
		else:
			# Several open timers (parallel operators): close the extras
			# without qty so the completed qty is counted only once.
			for row in open_logs[:-1]:
				row.to_time = self.safe_to_time(row.from_time, end_time)
				row.completed_qty = 0
			open_logs = open_logs[-1:]

		target = open_logs[0]
		# Core writes `completed_qty` only on the log of the last employee row.
		# The table is rebuilt from time_logs on save, so this is temporary.
		self.set("employee", [{"employee": target.employee, "completed_qty": 0}])

	def safe_to_time(self, from_time, to_time):
		from frappe.utils import get_datetime

		return to_time if get_datetime(to_time) > get_datetime(from_time) else from_time

	def get_last_operator(self):
		for row in reversed(self.get("employee") or []):
			if row.get("employee"):
				return row.employee

		for row in reversed(self.get("time_logs") or []):
			if row.get("employee"):
				return row.employee

		return None

	def start_timer(self, **kwargs):
		"""Ignore a repeated "Start" for a Job Card whose timer is already open.

		The workstation button is a single click, but a double submit (or a
		retried request) used to append a second time log - and, because the two
		requests raced, both rows got `idx = 1`. A started card must keep exactly
		one open time log, so the second call is a no-op.
		"""
		# Lock the row so two concurrent requests cannot both pass the check.
		frappe.db.get_value("Job Card", self.name, "name", for_update=True)

		if frappe.db.exists(
			"Job Card Time Log",
			{"parent": self.name, "from_time": ["is", "set"], "to_time": ["is", "not set"]},
		):
			return

		return super().start_timer(**kwargs)
