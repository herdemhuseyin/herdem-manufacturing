# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# İş merkezlerine göre Kullanılabilirlik / Performans / Kalite bileşenleri.
# Hesaplama: herdem_manufacturing/oee.py (workstation_rows).
# "Verimlilik Bileşenleri" pano grafiğini besler.

import frappe
from frappe import _

from herdem_manufacturing import oee


def execute(filters=None):
	columns = get_columns()
	if not oee.is_enabled():
		return columns, []

	rows = oee.workstation_rows(filters)
	if not rows:
		return columns, []

	chart = get_chart(rows)
	rows.append(oee.total_row(rows, filters))
	return columns, rows, None, chart


def get_columns():
	return [
		{"fieldname": "workstation", "label": _("İş Merkezi"), "fieldtype": "Link", "options": "Workstation", "width": 190},
		{"fieldname": "planned_mins", "label": _("Planlanan (dk)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "run_mins", "label": _("Çalışma (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "unplanned_downtime_mins", "label": _("Plansız Duruş (dk)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "availability", "label": _("Kullanılabilirlik"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "performance", "label": _("Performans"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "quality", "label": _("Kalite"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "oee", "label": _("OEE"), "fieldtype": "Percent", "width": 90},
	]


def get_chart(rows):
	items = [
		r
		for r in rows
		if r.get("availability") is not None
		and r.get("performance") is not None
		and r.get("quality") is not None
	]
	if not items:
		return None
	items.sort(key=lambda r: r["run_mins"], reverse=True)
	items = items[:12]
	return {
		"data": {
			"labels": [r["workstation"] for r in items],
			"datasets": [
				{"name": _("Kullanılabilirlik"), "values": [r["availability"] for r in items]},
				{"name": _("Performans"), "values": [r["performance"] for r in items]},
				{"name": _("Kalite"), "values": [r["quality"] for r in items]},
			],
		},
		"type": "bar",
	}
