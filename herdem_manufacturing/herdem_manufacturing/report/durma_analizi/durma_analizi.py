# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime Analysis report.
# Lists Downtime Entries (created automatically on Job Card pause/resume) with
# duration and reason, and returns a bar chart of downtime per reason.

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from herdem_manufacturing import vardiya


def execute(filters=None):
	filters = filters or {}
	columns = get_columns()

	if not frappe.get_meta("Downtime Entry").has_field("custom_job_card"):
		# feature not enabled on this site
		return columns, []

	data = get_data(filters)
	chart = get_chart(data)
	return columns, data, None, chart


def get_columns():
	return [
		{"fieldname": "date", "label": _("Tarih"), "fieldtype": "Date", "width": 100},
		{"fieldname": "name", "label": _("Downtime Kaydı"), "fieldtype": "Link", "options": "Downtime Entry", "width": 135},
		{"fieldname": "workstation", "label": _("İş Merkezi"), "fieldtype": "Link", "options": "Workstation", "width": 150},
		{"fieldname": "custom_job_card", "label": _("Job Card"), "fieldtype": "Link", "options": "Job Card", "width": 130},
		{"fieldname": "custom_work_order", "label": _("İş Emri"), "fieldtype": "Link", "options": "Work Order", "width": 130},
		{"fieldname": "operator", "label": _("Operatör"), "fieldtype": "Link", "options": "Employee", "width": 90},
		{"fieldname": "operator_name", "label": _("Operatör Adı"), "fieldtype": "Data", "width": 160},
		{"fieldname": "from_time", "label": _("Başlangıç"), "fieldtype": "Datetime", "width": 140},
		{"fieldname": "to_time", "label": _("Bitiş"), "fieldtype": "Datetime", "width": 140},
		{"fieldname": "downtime", "label": _("Durma (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "vardiya_ici_dk", "label": _("Vardiya İçi (dk)"), "fieldtype": "Float", "width": 125},
		{"fieldname": "vardiya_disi_dk", "label": _("Vardiya Dışı (dk)"), "fieldtype": "Float", "width": 125},
		{"fieldname": "vardiya", "label": _("Vardiya"), "fieldtype": "Data", "width": 120},
		{"fieldname": "custom_durma_kodu", "label": _("Durma Kodu"), "fieldtype": "Link", "options": "Durma Kodu", "width": 200},
		{"fieldname": "planli_durus", "label": _("Planlı / Plansız"), "fieldtype": "Data", "width": 120},
		{"fieldname": "stop_reason", "label": _("Stop Reason"), "fieldtype": "Data", "width": 170},
		{"fieldname": "remarks", "label": _("Açıklama"), "fieldtype": "Data", "width": 200},
	]


def get_data(filters):
	conditions = {}
	if filters.get("from_date"):
		conditions["from_time"] = [">=", filters.get("from_date")]
	if filters.get("to_date"):
		conditions["to_time"] = ["<=", filters.get("to_date") + " 23:59:59"]
	if filters.get("workstation"):
		conditions["workstation"] = filters.get("workstation")
	if filters.get("job_card"):
		conditions["custom_job_card"] = filters.get("job_card")
	if filters.get("work_order"):
		conditions["custom_work_order"] = filters.get("work_order")
	if filters.get("durma_kodu"):
		conditions["custom_durma_kodu"] = filters.get("durma_kodu")
	planli = filters.get("planli_durus")
	if planli not in (None, "", "Tümü"):
		conditions["custom_planli_durus"] = 1 if str(planli).strip().lower() in ("planlı", "planli", "1") else 0

	rows = frappe.get_all(
		"Downtime Entry",
		filters=conditions,
		fields=[
			"name",
			"workstation",
			"operator",
			"from_time",
			"to_time",
			"downtime",
			"stop_reason",
			"remarks",
			"custom_job_card",
			"custom_work_order",
			"custom_durma_kodu",
			"custom_planli_durus",
		],
		order_by="from_time desc",
		limit_page_length=0,
	)

	# operator (employee) names
	employees = {r.operator for r in rows if r.get("operator")}
	name_map = {}
	if employees:
		for e in frappe.get_all(
			"Employee", filters={"name": ["in", list(employees)]}, fields=["name", "employee_name"]
		):
			name_map[e.name] = e.employee_name

	book = vardiya.ShiftBook()

	for r in rows:
		r["date"] = getdate(r.from_time) if r.get("from_time") else None
		r["operator_name"] = name_map.get(r.get("operator"))
		r["downtime"] = flt(r.get("downtime"), 2)
		r["planli_durus"] = _("Planlı") if cint(r.get("custom_planli_durus")) else _("Plansız")

		window = book.window_at(r.workstation, r.from_time) if r.get("workstation") else None
		r["vardiya"] = window["name"] if window else _("Vardiya Dışı")

		# Duruşun vardiya penceresi içine düşen kısmı OEE'ye girer; gece/hafta
		# sonu gibi vardiya dışı süreler ayrı gösterilir.
		start = r.get("from_time")
		end = r.get("to_time")
		if start and end and r.get("workstation"):
			windows = book.windows(
				r.workstation, getdate(add_days(getdate(start), -1)), getdate(add_days(getdate(end), 1))
			)
			within, outside = vardiya.overlap_minutes(start, end, windows)
			r["vardiya_ici_dk"] = round(within, 1)
			r["vardiya_disi_dk"] = round(outside, 1)
		else:
			r["vardiya_ici_dk"] = None
			r["vardiya_disi_dk"] = None

	return rows


def get_chart(data):
	if not data:
		return None

	by_reason = {}
	for r in data:
		key = r.get("custom_durma_kodu") or r.get("stop_reason") or _("Belirsiz")
		minutes = r.get("vardiya_ici_dk")
		if minutes is None:
			minutes = r.get("downtime")
		by_reason[key] = by_reason.get(key, 0) + flt(minutes)

	# top 10, sorted desc
	items = sorted(by_reason.items(), key=lambda x: x[1], reverse=True)[:10]

	return {
		"data": {
			"labels": [k for k, _v in items],
			"datasets": [{"name": _("Durma (dk)"), "values": [round(v, 2) for _k, v in items]}],
		},
		"type": "bar",
	}
