# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime summary per Downtime Code (hours). Used by the "Durma Nedeni
# Dağılımı" dashboard chart (chart_type = Report), so the widget gets proper
# date-range filters like the daily trend chart.

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from herdem_manufacturing import vardiya



def execute(filters=None):
	filters = filters or {}

	if not frappe.get_meta("Downtime Entry").has_field("custom_durma_saati"):
		# feature not enabled on this site
		return [_("Durma Kodu"), _("Durma (saat)")], []

	rows = get_rows(filters)
	chart = {
		"data": {
			"labels": [r["durma_kodu"] or _("Belirsiz") for r in rows],
			"datasets": [{"name": _("Vardiya içi durma (saat)"), "values": [r["hours"] for r in rows]}],
		},
		"type": "bar",
	}

	columns = [
		{"fieldname": "durma_kodu", "label": _("Durma Kodu"), "fieldtype": "Link", "options": "Durma Kodu", "width": 240},
		{"fieldname": "hours", "label": _("Vardiya İçi (saat)"), "fieldtype": "Float", "width": 150},
		{"fieldname": "planned_hours", "label": _("Planlı (saat)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "unplanned_hours", "label": _("Plansız (saat)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "outside_hours", "label": _("Vardiya Dışı (saat)"), "fieldtype": "Float", "width": 150},
		{"fieldname": "entries", "label": _("Kayıt"), "fieldtype": "Int", "width": 90},
	]

	return columns, rows, None, chart


def get_rows(filters):
	"""Durma koduna göre, vardiya içine düşen süreler (saat).

	Vardiya dışına taşan kayıtlar (gece/hafta sonu açık kalan eski kayıtlar)
	ayrı kolonda gösterilir ve OEE'ye dahil edilmez.
	"""
	rows = frappe.get_all(
		"Downtime Entry",
		filters={
			"docstatus": ["<", 2],
			"workstation": ["is", "set"],
			"from_time": ["between", [filters.get("from_date") or "2000-01-01", f"{filters.get('to_date') or '2100-01-01'} 23:59:59"]],
		},
		fields=["workstation", "from_time", "to_time", "downtime", "custom_durma_kodu", "custom_planli_durus"],
		limit_page_length=0,
	)
	if filters.get("durma_kodu"):
		rows = [r for r in rows if r.get("custom_durma_kodu") == filters["durma_kodu"]]

	book = vardiya.ShiftBook()
	by_code = {}
	for r in rows:
		start = r.get("from_time")
		end = r.get("to_time")
		if not start or not end:
			continue
		windows = book.windows(
			r.workstation, getdate(add_days(getdate(start), -1)), getdate(add_days(getdate(end), 1))
		)
		within, outside = vardiya.overlap_minutes(start, end, windows)
		key = r.get("custom_durma_kodu") or _("Belirsiz")
		bucket = by_code.setdefault(
			key, {"durma_kodu": key, "minutes": 0.0, "planned": 0.0, "outside": 0.0, "entries": 0}
		)
		bucket["minutes"] += within
		bucket["outside"] += outside
		if cint(r.get("custom_planli_durus")):
			bucket["planned"] += within
		bucket["entries"] += 1

	out = []
	for row in by_code.values():
		row["hours"] = round(row["minutes"] / 60.0, 2)
		row["planned_hours"] = round(row["planned"] / 60.0, 2)
		row["unplanned_hours"] = round((row["minutes"] - row["planned"]) / 60.0, 2)
		row["outside_hours"] = round(row["outside"] / 60.0, 2)
		out.append(row)

	out.sort(key=lambda r: r["hours"], reverse=True)
	return out[:12]
