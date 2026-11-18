# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime Entry: keep the read-only `custom_durma_saati` field (hours) in
# sync with the standard `downtime` field (minutes), so dashboards can chart
# durations in hours. Only active on sites where the Custom Field exists
# (erbend.herdem.com, created by setup.py).

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, get_link_to_form, now_datetime, time_diff_in_hours

from herdem_manufacturing import manufacturing_enabled


def on_validate(doc, method=None):
	meta = frappe.get_meta("Downtime Entry")

	if meta.has_field("custom_durma_saati"):
		if doc.get("downtime"):
			hours = flt(doc.downtime) / 60.0
		elif doc.from_time and doc.to_time:
			# the standard controller computes `downtime` in its own validate();
			# fall back to the raw timestamps so the hours field is never empty
			hours = flt(time_diff_in_hours(str(doc.to_time), str(doc.from_time)))
		else:
			hours = 0.0

		doc.custom_durma_saati = round(hours, 4)

	_sync_code_flags(doc, meta)
	_validate_overlap_with_open_entries(doc)


def _sync_code_flags(doc, meta):
	"""Durma Kodu'ndaki planlı / vardiya sonu bayraklarını kayda kopyalar.

	Bayraklar kayıt anında saklanır; böylece kod tanımı sonradan değişse bile
	geçmiş raporlar aynı sonucu verir (tarihsel tutarlılık).
	"""
	if not meta.has_field("custom_planli_durus"):
		return

	from herdem_manufacturing import vardiya

	planli, vardiya_sonu = vardiya.code_flags(doc.get("custom_durma_kodu"))
	doc.custom_planli_durus = planli
	if meta.has_field("custom_vardiya_sonu_kaydi"):
		doc.custom_vardiya_sonu_kaydi = vardiya_sonu


def _validate_overlap_with_open_entries(doc):
	"""ERPNext's `validate_overlap` ignores entries that are still open.

	`entry.to_time > self.from_time` evaluates to NULL when `to_time` is empty,
	so an open stop never conflicts with anything. A planner could therefore
	nudge a closed entry into an open one (this is how DT-26-00181/182 on
	CF-07 PONC started to overlap) and the next Pause/Resume on that
	workstation failed with "Downtime overlaps with ...".

	Treat an open entry as "until now" here, so such an edit is rejected at the
	source. Our own reconciliation code sets `flags.ignore_validate` (or
	`flags.ignore_downtime_overlap`) when it has to close a legacy record with
	no room left.
	"""
	if doc.flags.get("ignore_validate") or doc.flags.get("ignore_downtime_overlap"):
		return
	if doc.docstatus == 2 or not (doc.workstation and doc.from_time):
		return

	if not manufacturing_enabled():
		return

	start = get_datetime(doc.from_time)
	if doc.to_time:
		end = get_datetime(doc.to_time)
	else:
		now = now_datetime()
		if now <= start:
			# A stop that starts in the future has no duration yet.
			return
		end = now

	overlap = frappe.db.sql(
		"""
		select name
		from `tabDowntime Entry`
		where workstation = %(workstation)s
		  and name != %(name)s
		  and docstatus < 2
		  and from_time < %(end)s
		  and coalesce(to_time, %(now)s) > %(start)s
		limit 1
		""",
		{
			"workstation": doc.workstation,
			"name": doc.name or "",
			"start": start,
			"end": end,
			"now": now_datetime(),
		},
		as_dict=True,
	)

	if overlap:
		frappe.throw(
			_("Downtime overlaps with {0} for workstation {1}").format(
				get_link_to_form("Downtime Entry", overlap[0].name), frappe.bold(doc.workstation)
			)
		)


def on_update(doc, method=None):
	"""Reflect an open/closed downtime on the Workstation status.

	The live downtime board reads Downtime Entries, while the Workstation
	Status screen reads Workstation.status. This keeps the two in sync even
	when an entry is created or closed outside the normal pause/resume flow.
	"""
	from herdem_manufacturing.overrides.workstation import _sync_workstation_status

	_sync_workstation_status(doc.get("workstation"))
