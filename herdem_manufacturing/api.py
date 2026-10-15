# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt

import frappe
from frappe.utils import get_link_to_form


@frappe.whitelist()
def get_job_cards(workstation):
	"""Job cards for a workstation, enriched for display and search.

	Wraps erpnext's own `get_job_cards` so any upstream improvements are
	inherited, and additionally provides:

	* `item_name`  - product name of the Job Card / Work Order
	* `project`    - Job Card project, falling back to the Work Order project
	* `pdf_files`  - technical drawing (.pdf) attachments of the Job Card /
	  Work Order / Item, shown on the Workstation dashboard
	"""
	from erpnext.manufacturing.doctype.workstation.workstation import (
		get_job_cards as core_get_job_cards,
	)

	from herdem_manufacturing.overrides.item_pdfs import get_pdf_files_batch

	data = core_get_job_cards(workstation)
	if not data:
		return data

	names = [d.name for d in data]
	jc_info = {
		row["name"]: row
		for row in frappe.get_all(
			"Job Card",
			filters={"name": ["in", names]},
			fields=["name", "project", "item_name"],
		)
	}

	work_orders = list({d.work_order for d in data if d.work_order})
	wo_info = {}
	if work_orders:
		wo_info = {
			row["name"]: row
			for row in frappe.get_all(
				"Work Order",
				filters={"name": ["in", work_orders]},
				fields=["name", "project", "item_name", "production_item"],
			)
		}

	for d in data:
		jc = jc_info.get(d.name) or {}
		wo = wo_info.get(d.work_order) or {}

		d["item_name"] = jc.get("item_name") or wo.get("item_name") or d.get("production_item")
		d["project"] = jc.get("project") or wo.get("project")

	pdf_map = get_pdf_files_batch(data)
	for d in data:
		d["pdf_files"] = pdf_map.get(d.name, [])

	downtime_map = _open_downtime_map([d.name for d in data])
	for d in data:
		d["downtime"] = downtime_map.get(d.name)

	# Ordering: Work In Progress -> On Hold -> Open (then any other status);
	# within each group the core ordering (expected_start_date,
	# expected_end_date) is kept via Python's stable sort.
	data.sort(key=lambda d: {"Work In Progress": 0, "On Hold": 1, "Open": 2}.get(d.get("status"), 3))

	return data


def _open_downtime_map(job_card_names):
	"""Open Downtime Entries (`to_time` not set) keyed by Job Card name.

	Returns {job_card: {"durma_kodu": ..., "remarks": ...}} for Job Cards that
	currently have a paused/open Downtime Entry on sites where the custom
	fields exist (erbend); empty dict elsewhere.
	"""
	if not job_card_names or not frappe.db.exists("DocType", "Downtime Entry"):
		return {}

	meta = frappe.get_meta("Downtime Entry")
	if not meta.has_field("custom_job_card"):
		return {}

	fields = ["custom_job_card", "remarks", "name"]
	if meta.has_field("custom_durma_kodu"):
		fields.append("custom_durma_kodu")

	rows = frappe.get_all(
		"Downtime Entry",
		filters={"custom_job_card": ["in", job_card_names], "to_time": ["is", "not set"]},
		fields=fields,
		order_by="creation desc",
	)

	out = {}
	for row in rows:
		# keep the most recent open entry per Job Card
		out.setdefault(
			row.custom_job_card,
			{
				"name": row.name,
				"link": get_link_to_form("Downtime Entry", row.name),
				"durma_kodu": row.get("custom_durma_kodu") or "",
				"remarks": row.remarks or "",
			},
		)
	return out


# ---------------------------------------------------------------------------
# Dashboard Number Cards (type = "Custom"): the widget renders the returned
# value as-is, so we can show the unit next to the number ("12,5 saat").
# ---------------------------------------------------------------------------


def _total_downtime_hours(period):
	"""Total downtime (hours) for "month" or "year" as a formatted string."""
	from frappe.utils import flt, get_first_day, getdate

	if not frappe.db.exists("DocType", "Downtime Entry") or not frappe.get_meta(
		"Downtime Entry"
	).has_field("custom_durma_saati"):
		return "0 saat"

	today = getdate()
	if period == "month":
		start = get_first_day(today)
	else:
		start = getdate(f"{today.year}-01-01")

	hours = frappe.db.sql(
		"""
		SELECT IFNULL(SUM(custom_durma_saati), 0)
		FROM `tabDowntime Entry`
		WHERE docstatus < 2 AND from_time >= %s
		""",
		(start,),
	)[0][0]

	formatted = frappe.format(flt(hours, 1), {"fieldtype": "Float", "precision": 1})
	return f"{formatted} saat"


@frappe.whitelist()
def get_downtime_hours_this_month(filters=None):
	return _total_downtime_hours("month")


@frappe.whitelist()
def get_downtime_hours_this_year(filters=None):
	return _total_downtime_hours("year")
