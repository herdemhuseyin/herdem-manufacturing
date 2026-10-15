# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt

import frappe


@frappe.whitelist()
def get_job_cards(workstation):
	"""Job cards for a workstation, including the `project` field.

	Wraps erpnext's own `get_job_cards` so any upstream improvements are
	inherited, and only enriches the result with the Job Card `project`.
	"""
	from erpnext.manufacturing.doctype.workstation.workstation import (
		get_job_cards as core_get_job_cards,
	)

	data = core_get_job_cards(workstation)

	names = [d.name for d in data]
	if names:
		projects = dict(
			frappe.get_all(
				"Job Card",
				filters={"name": ["in", names]},
				fields=["name", "project"],
				as_list=True,
			)
		)
		for d in data:
			d["project"] = projects.get(d.name)

	return data
