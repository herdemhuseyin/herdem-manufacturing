# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Günlük OEE trendi. Hesaplama: herdem_manufacturing/oee.py (daily_rows).
# "Günlük OEE Trendi" pano grafiğini besler.

import frappe
from frappe import _

from herdem_manufacturing import oee


def execute(filters=None):
	columns = get_columns()
	if not oee.is_enabled():
		return columns, []

	rows = oee.daily_rows(filters)
	if not rows:
		return columns, []

	return columns, rows, None, get_chart(rows)


def get_columns():
	return [
		{"fieldname": "date", "label": _("Tarih"), "fieldtype": "Date", "width": 110},
		{"fieldname": "planned_mins", "label": _("Planlanan (dk)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "planned_downtime_mins", "label": _("Planlı Duruş (dk)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "run_mins", "label": _("Çalışma (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "unplanned_downtime_mins", "label": _("Plansız Duruş (dk)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "over_mins", "label": _("Fazla Mesai (dk)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "suspicious_logs", "label": _("Şüpheli Kayıt"), "fieldtype": "Int", "width": 110},
		{"fieldname": "clipped_mins", "label": _("Kırpılan (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "downtime_mins", "label": _("Durma (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "std_mins", "label": _("Standart (dk)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "produced_qty", "label": _("Üretilen"), "fieldtype": "Float", "width": 90},
		{"fieldname": "availability", "label": _("Kullanılabilirlik"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "performance", "label": _("Performans"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "quality", "label": _("Kalite"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "oee", "label": _("OEE"), "fieldtype": "Percent", "width": 90},
	]


def get_chart(rows):
	items = [r for r in rows if r.get("oee") is not None]
	if not items:
		return None
	return {
		"data": {
			"labels": [str(r["date"]) for r in items],
			"datasets": [{"name": _("OEE (%)"), "values": [r["oee"] for r in items]}],
		},
		"type": "line",
	}
