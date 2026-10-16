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
# Live "Workstations currently down" feed.
#
# Powers the Canli Durma Panosu (Desk page + full-screen web page). A
# workstation is considered to be *in downtime* while it has an open Downtime
# Entry (`to_time` not set, not cancelled).
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_active_downtimes():
	"""Workstations that are currently in downtime, longest stop first.

	Reads the `Downtime Entry` table (the feature is provisioned on
	erbend.herdem.com only, so this returns an empty list elsewhere).

	Each row contains everything the dashboard needs:

		name               Downtime Entry name
		workstation        Workstation name
		workstation_name   Workstation display name
		status             Workstation.status (Production / Off / ...)
		image              Workstation "off" status image (fallback: "on")
		from_time          stop timestamp (raw)
		from_time_display  stop timestamp formatted for display
		elapsed_seconds    seconds since the stop (server clock)
		durma_kodu         downtime code (custom_durma_kodu)
		remarks            note entered when the workstation was paused
		operator           Employee id of the operator
		operator_name      Employee full name
		job_card           Job Card that was paused
		work_order         Work Order that was paused
		item               product name of the paused Job Card
	"""
	from frappe.utils import format_datetime, get_datetime, now_datetime

	if not frappe.db.exists("DocType", "Downtime Entry"):
		return []

	meta = frappe.get_meta("Downtime Entry")
	if not meta.has_field("custom_job_card"):
		# Downtime feature not provisioned on this site.
		return []

	fields = ["name", "workstation", "operator", "from_time", "remarks"]
	for field in (
		"custom_durma_kodu",
		"custom_job_card",
		"custom_work_order",
		"custom_malzeme_adı",
		"custom_malzemeürünler",
	):
		if meta.has_field(field):
			fields.append(field)

	rows = frappe.get_all(
		"Downtime Entry",
		filters={"to_time": ["is", "not set"], "docstatus": ["<", 2]},
		fields=fields,
		order_by="from_time desc",
	)
	if not rows:
		return []

	# Keep only the most recent open entry per workstation (an older open
	# entry that was never closed must not show a stale, huge duration).
	latest = {}
	for row in rows:
		latest.setdefault(row.workstation, row)
	rows = list(latest.values())

	ws_names = [r.workstation for r in rows if r.workstation]
	ws_info = {}
	if ws_names:
		ws_info = {
			w.name: w
			for w in frappe.get_all(
				"Workstation",
				filters={"name": ["in", ws_names]},
				fields=["name", "workstation_name", "status", "on_status_image", "off_status_image"],
			)
		}

	operator_ids = list({r.operator for r in rows if r.operator})
	operator_names = {}
	if operator_ids:
		operator_names = {
			e.name: e.employee_name
			for e in frappe.get_all(
				"Employee",
				filters={"name": ["in", operator_ids]},
				fields=["name", "employee_name"],
			)
		}

	now = now_datetime()
	out = []
	for r in rows:
		ws = ws_info.get(r.workstation) or {}
		from_dt = get_datetime(r.from_time) if r.from_time else now
		elapsed = int((now - from_dt).total_seconds())

		out.append(
			{
				"name": r.name,
				"workstation": r.workstation,
				"workstation_name": ws.get("workstation_name") or r.workstation,
				"status": ws.get("status"),
				"image": ws.get("off_status_image") or ws.get("on_status_image") or "",
				"from_time": str(r.from_time or ""),
				"from_time_display": format_datetime(from_dt, "dd-MM-yyyy HH:mm:ss"),
				"elapsed_seconds": max(elapsed, 0),
				"durma_kodu": r.get("custom_durma_kodu") or "",
				"remarks": r.remarks or "",
				"operator": r.operator or "",
				"operator_name": operator_names.get(r.operator) or "",
				"job_card": r.get("custom_job_card") or "",
				"work_order": r.get("custom_work_order") or "",
				"item": r.get("custom_malzeme_adı") or r.get("custom_malzemeürünler") or "",
			}
		)

	out.sort(key=lambda d: d["elapsed_seconds"], reverse=True)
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
