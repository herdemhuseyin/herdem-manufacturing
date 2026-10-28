# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime Entry: keep the read-only `custom_durma_saati` field (hours) in
# sync with the standard `downtime` field (minutes), so dashboards can chart
# durations in hours. Only active on sites where the Custom Field exists
# (erbend.herdem.com, created by setup.py).

import frappe
from frappe.utils import cint, flt, time_diff_in_hours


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


def on_update(doc, method=None):
	"""Reflect an open/closed downtime on the Workstation status.

	The live downtime board reads Downtime Entries, while the Workstation
	Status screen reads Workstation.status. This keeps the two in sync even
	when an entry is created or closed outside the normal pause/resume flow.
	"""
	from herdem_manufacturing.overrides.workstation import _sync_workstation_status

	_sync_workstation_status(doc.get("workstation"))
