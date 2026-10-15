# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Workstation override:
#   * Job Card "Pause" / "Resume" support
#   * Downtime Entry creation/completion on pause/resume (erbend only)
#
# These methods used to live directly in
# erpnext/manufacturing/doctype/workstation/workstation.py. They have been
# moved here so that `bench update` no longer has to patch erpnext core files.

from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext.manufacturing.doctype.workstation.workstation import Workstation

# ---------------------------------------------------------------------------
# Downtime Entry integration
# ---------------------------------------------------------------------------
# Only enabled on these sites (feature requested for erbend.herdem.com).
DOWNTIME_ENTRY_SITES = {"erbend.herdem.com"}

# Durma Kodu (D01..Dxx) -> standard Downtime Entry "stop_reason" (reqd Select)
STOP_REASON_MAP = {
	"D01": "Unplanned machine maintenance",
	"D02": "Excessive machine set up time",
	"D03": "Machine malfunction",
	"D06": "Excessive machine set up time",
	"D08": "Electricity down",
	"D13": "Machine operator errors",
	"D16": "On-machine press checks",
	"D17": "Machine operator errors",
}


def _downtime_enabled():
	return frappe.local.site in DOWNTIME_ENTRY_SITES


def _map_stop_reason(durma_kodu):
	if not durma_kodu:
		return "Other"
	code = str(durma_kodu).split(":")[0].strip().upper()
	return STOP_REASON_MAP.get(code, "Other")


def _get_operator(job_card_doc):
	"""Operator = employee of the (most recent) time log of the Job Card."""
	for row in reversed(job_card_doc.get("time_logs") or []):
		if row.get("employee"):
			return row.employee
	return None


def _get_item_name(job_card_doc):
	"""Product name of the Job Card / its Work Order."""
	item_name = job_card_doc.get("item_name")
	if not item_name and job_card_doc.get("production_item"):
		item_name = frappe.db.get_value("Item", job_card_doc.production_item, "item_name")
	if not item_name and job_card_doc.get("work_order"):
		item_name = frappe.db.get_value("Work Order", job_card_doc.work_order, "item_name")
	return item_name


def _create_downtime_entry(workstation, job_card, durma_kodu, explanation, job_card_doc=None):
	"""Create a (still open) Downtime Entry when a Job Card is paused."""
	if not frappe.db.exists("DocType", "Downtime Entry"):
		return None

	jc = job_card_doc or frappe.get_doc("Job Card", job_card)

	from_time = None
	if jc.get("time_logs"):
		from_time = jc.time_logs[-1].to_time
	from_time = from_time or now_datetime()

	dt = frappe.new_doc("Downtime Entry")
	dt.workstation = workstation
	dt.operator = _get_operator(jc)
	dt.from_time = from_time
	meta = frappe.get_meta("Downtime Entry")
	if meta.has_field("custom_job_card"):
		dt.custom_job_card = job_card
	if meta.has_field("custom_work_order"):
		dt.custom_work_order = jc.get("work_order")
	if meta.has_field("custom_durma_kodu"):
		dt.custom_durma_kodu = durma_kodu
	# product of the Work Order (production item / item name)
	if meta.has_field("custom_malzemeürünler"):
		dt.custom_malzemeürünler = jc.get("production_item")
	if meta.has_field("custom_malzeme_adı"):
		dt.custom_malzeme_adı = _get_item_name(jc)
	dt.stop_reason = _map_stop_reason(durma_kodu)
	# keep the existing entry format (reason text also in remarks)
	dt.remarks = (explanation or "") or (durma_kodu or "")
	dt.flags.ignore_permissions = True
	dt.insert(ignore_permissions=True, ignore_mandatory=True)
	return dt


def _complete_downtime_entry(job_card, to_time, employee=None):
	"""Complete the open Downtime Entry of a Job Card when it is resumed."""
	if not frappe.db.exists("DocType", "Downtime Entry"):
		return None
	if not frappe.get_meta("Downtime Entry").has_field("custom_job_card"):
		return None

	names = frappe.get_all(
		"Downtime Entry",
		filters={"custom_job_card": job_card, "to_time": ["is", "not set"]},
		order_by="creation desc",
		limit=1,
		pluck="name",
	)
	if not names:
		return None

	dt = frappe.get_doc("Downtime Entry", names[0])
	from_dt = get_datetime(dt.from_time)
	to_dt = get_datetime(to_time) if to_time else now_datetime()
	if to_dt <= from_dt:
		# never fail resume because of an odd time entry: fall back to "now"
		to_dt = now_datetime()
		if to_dt <= from_dt:
			to_dt = from_dt + timedelta(minutes=1)

	dt.to_time = to_dt
	if employee and not dt.operator:
		dt.operator = employee
	dt.flags.ignore_permissions = True
	dt.save(ignore_permissions=True)
	return dt


class HerdemWorkstation(Workstation):
	@frappe.whitelist()
	def pause_job(self, job_card, complete_time, status, completed_qty, durma_nedeni, durma_kodu, explanation):
		"""Close the currently open time log of a Job Card and mark it paused."""
		import json

		from erpnext.manufacturing.doctype.job_card.job_card import make_time_log

		dctJobCardArgs = {
			"job_card_id": job_card,
			# NOTE: kept as-is (uses server time, ignores the `complete_time`
			# argument sent by the client) to preserve existing behaviour.
			"complete_time": now_datetime().strftime("%Y-%m-%d %H:%M:%S"),
			"status": status,
			"completed_qty": completed_qty,
		}
		make_time_log(json.dumps(dctJobCardArgs, default=str))

		docJobCard = frappe.get_doc("Job Card", job_card)
		docJobCard.time_logs[-1].durma_nedeni = durma_nedeni
		docJobCard.time_logs[-1].custom_table_durma_kodu = durma_kodu
		docJobCard.time_logs[-1].aciklama_operasyon = explanation
		docJobCard.save()

		if _downtime_enabled():
			_create_downtime_entry(self.name, job_card, durma_kodu, explanation, docJobCard)

		return docJobCard

	@frappe.whitelist()
	def resume_job(self, job_card, from_time, employee):
		"""Open a new time log for a Job Card that was previously paused."""
		import json

		from erpnext.manufacturing.doctype.job_card.job_card import make_time_log

		dctJobCardArgs = {
			"job_card_id": job_card,
			"start_time": from_time,
			"employees": [{"employee": employee}],
			"status": "Resume Job",
		}
		make_time_log(json.dumps(dctJobCardArgs, default=str))

		docJobCard = frappe.get_doc("Job Card", job_card)

		if _downtime_enabled():
			_complete_downtime_entry(job_card, from_time, employee)

		return docJobCard
