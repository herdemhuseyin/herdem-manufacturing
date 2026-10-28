# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# İş Merkezi Verimlilik (OEE) raporu.
# Hesaplama: herdem_manufacturing/oee.py
#   Planlanan         = iş merkezinin vardiya süresi (tek / çoklu vardiya)
#   Kullanılabilirlik = Çalışma / (Planlanan - Planlı Duruş)
#   Performans        = Standart / Çalışma
#   Kalite            = (Üretilen - Fire) / Üretilen
#   OEE               = Kullanılabilirlik x Performans x Kalite

import frappe
from frappe import _

from herdem_manufacturing import oee


def execute(filters=None):
	columns = get_columns()
	if not oee.is_enabled():
		# özellik bu sitede aktif değil
		return columns, []

	rows = oee.workstation_rows(filters)
	if not rows:
		return columns, []

	chart = get_chart(rows)
	rows.append(oee.total_row(rows, filters))
	return columns, rows, None, chart


def get_columns():
	return [
		{"fieldname": "workstation", "label": _("İş Merkezi"), "fieldtype": "Link", "options": "Workstation", "width": 180},
		{"fieldname": "planned_mins", "label": _("Planlanan (dk)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "planned_downtime_mins", "label": _("Planlı Duruş (dk)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "effective_planned_mins", "label": _("Net Planlanan (dk)"), "fieldtype": "Float", "width": 125},
		{"fieldname": "run_mins", "label": _("Çalışma (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "unplanned_downtime_mins", "label": _("Plansız Duruş (dk)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "downtime_outside_mins", "label": _("Vardiya Dışı (dk)"), "fieldtype": "Float", "width": 125},
		{"fieldname": "over_mins", "label": _("Fazla Mesai (dk)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "suspicious_logs", "label": _("Şüpheli Kayıt"), "fieldtype": "Int", "width": 110},
		{"fieldname": "clipped_mins", "label": _("Kırpılan (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "downtime_mins", "label": _("Durma (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "std_mins", "label": _("Standart (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "produced_qty", "label": _("Üretilen"), "fieldtype": "Float", "width": 90},
		{"fieldname": "loss_qty", "label": _("Fire"), "fieldtype": "Float", "width": 80},
		{"fieldname": "availability", "label": _("Kullanılabilirlik"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "performance", "label": _("Performans"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "quality", "label": _("Kalite"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "oee", "label": _("OEE"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "top_reason", "label": _("En Çok Durma Nedeni"), "fieldtype": "Data", "width": 230},
	]


def get_chart(rows):
	items = [r for r in rows if r.get("oee") is not None]
	if not items:
		return None
	items.sort(key=lambda r: r["oee"], reverse=True)
	items = items[:12]
	return {
		"data": {
			"labels": [r["workstation"] for r in items],
			"datasets": [{"name": _("OEE (%)"), "values": [r["oee"] for r in items]}],
		},
		"type": "bar",
	}
