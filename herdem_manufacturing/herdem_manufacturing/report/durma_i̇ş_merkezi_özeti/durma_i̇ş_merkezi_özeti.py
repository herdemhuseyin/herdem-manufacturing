# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Downtime summary per Workstation (hours). Used by the "İş Merkezi Bazında
# Durma" dashboard chart (chart_type = Report), so the widget gets proper
# date-range filters like the daily trend chart.

import frappe
from frappe import _
from frappe.utils import flt



def execute(filters=None):
	filters = filters or {}

	if not frappe.get_meta("Downtime Entry").has_field("custom_durma_saati"):
		# feature not enabled on this site
		return [_("İş Merkezi"), _("Durma (saat)")], []

	rows = get_rows(filters)
	chart = {
		"data": {
			"labels": [r["workstation"] or _("Belirsiz") for r in rows],
			"datasets": [{"name": _("Durma (saat)"), "values": [r["hours"] for r in rows]}],
		},
		"type": "bar",
	}

	columns = [
		{"fieldname": "workstation", "label": _("İş Merkezi"), "fieldtype": "Link", "options": "Workstation", "width": 220},
		{"fieldname": "hours", "label": _("Durma (saat)"), "fieldtype": "Float", "width": 140},
		{"fieldname": "entries", "label": _("Kayıt"), "fieldtype": "Int", "width": 90},
	]

	return columns, rows, None, chart


def get_rows(filters):
	rows = frappe.db.sql(
		"""
		SELECT workstation, ROUND(SUM(IFNULL(custom_durma_saati, 0)), 2) AS hours, COUNT(*) AS entries
		FROM `tabDowntime Entry`
		WHERE docstatus < 2
			AND (%(from_date)s IS NULL OR from_time >= %(from_date)s)
			AND (%(to_date)s IS NULL OR to_time <= CONCAT(%(to_date)s, ' 23:59:59'))
			AND (%(workstation)s IS NULL OR workstation = %(workstation)s)
		GROUP BY workstation
		ORDER BY hours DESC
		LIMIT 12
		""",
		{
			"from_date": filters.get("from_date") or None,
			"to_date": filters.get("to_date") or None,
			"workstation": filters.get("workstation") or None,
		},
		as_dict=True,
	)

	return rows or []
