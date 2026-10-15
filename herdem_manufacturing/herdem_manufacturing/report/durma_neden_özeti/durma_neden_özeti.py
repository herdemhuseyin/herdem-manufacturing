# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime summary per Downtime Code (hours). Used by the "Durma Nedeni
# Dağılımı" dashboard chart (chart_type = Report), so the widget gets proper
# date-range filters like the daily trend chart.

import frappe
from frappe import _



def execute(filters=None):
	filters = filters or {}

	if not frappe.get_meta("Downtime Entry").has_field("custom_durma_saati"):
		# feature not enabled on this site
		return [_("Durma Kodu"), _("Durma (saat)")], []

	rows = get_rows(filters)
	chart = {
		"data": {
			"labels": [r["durma_kodu"] or _("Belirsiz") for r in rows],
			"datasets": [{"name": _("Durma (saat)"), "values": [r["hours"] for r in rows]}],
		},
		"type": "bar",
	}

	columns = [
		{"fieldname": "durma_kodu", "label": _("Durma Kodu"), "fieldtype": "Link", "options": "Durma Kodu", "width": 240},
		{"fieldname": "hours", "label": _("Durma (saat)"), "fieldtype": "Float", "width": 140},
		{"fieldname": "entries", "label": _("Kayıt"), "fieldtype": "Int", "width": 90},
	]

	return columns, rows, None, chart


def get_rows(filters):
	rows = frappe.db.sql(
		"""
		SELECT custom_durma_kodu AS durma_kodu,
			ROUND(SUM(IFNULL(custom_durma_saati, 0)), 2) AS hours,
			COUNT(*) AS entries
		FROM `tabDowntime Entry`
		WHERE docstatus < 2
			AND (%(from_date)s IS NULL OR from_time >= %(from_date)s)
			AND (%(to_date)s IS NULL OR to_time <= CONCAT(%(to_date)s, ' 23:59:59'))
			AND (%(durma_kodu)s IS NULL OR custom_durma_kodu = %(durma_kodu)s)
		GROUP BY custom_durma_kodu
		ORDER BY hours DESC
		LIMIT 12
		""",
		{
			"from_date": filters.get("from_date") or None,
			"to_date": filters.get("to_date") or None,
			"durma_kodu": filters.get("durma_kodu") or None,
		},
		as_dict=True,
	)

	return rows or []
