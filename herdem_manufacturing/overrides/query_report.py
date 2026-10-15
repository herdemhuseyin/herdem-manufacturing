# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Guard against malformed `filters` passed to frappe.desk.query_report.run.
#
# Dashboard Chart widgets of type "Report" read their filters from the user's
# Dashboard Settings (chart_config). When a chart was previously a document-type
# (Group By / Count / Sum ...) chart, the stored `filters` value is a *list*
# (FilterGroup shape such as [["Downtime Entry", "from_time", "Timespan",
# "this month", false]]). The report-chart code then forwards that list as-is to
# frappe.desk.query_report.run, where core does `frappe._dict(filters)` in
# report.py:execute_module and blows up with
#
#     ValueError: dictionary update sequence element #0 has length 3; 2 is required
#
# The resulting HTTP 500 rejects the widget's fetch promise, so the chart stays
# on "Loading..." forever - i.e. the dashboard appears frozen/locked.
#
# A report's `filters` argument is always a mapping, never a list. We normalise
# it to a dict here (recovering the mapping when the entries carry key/value
# pairs) so the report can still run instead of 500-ing.

import frappe
from frappe.desk.query_report import _run

# FilterGroup operators whose entry (doctype, fieldname, operator, value, hidden)
# can be mapped back to a key/value pair.
_MAPPABLE_OPS = {"=", "in", "not in", "like", "not like", ">", "<", ">=", "<=", "is"}


def _as_dict(filters):
	"""Return `filters` as a mapping (never a list/tuple/str)."""
	if filters is None:
		return None

	if isinstance(filters, str):
		try:
			filters = frappe.parse_json(filters)
		except Exception:
			return {}

	if isinstance(filters, dict):
		return filters

	if isinstance(filters, (list, tuple)):
		normalised = {}
		for entry in filters:
			if isinstance(entry, dict):
				normalised.update(entry)
			elif isinstance(entry, (list, tuple)):
				if len(entry) == 2:
					normalised[entry[0]] = entry[1]
				elif len(entry) >= 4 and entry[2] in _MAPPABLE_OPS:
					normalised[entry[1]] = entry[3]
		if filters and not normalised:
			frappe.logger("herdem_manufacturing").warning(
				"Discarding list-shaped query_report filters: %s", filters
			)
		return normalised

	return {}


@frappe.whitelist()
@frappe.read_only()
def run(
	report_name,
	filters=None,
	user=None,
	ignore_prepared_report=False,
	custom_columns=None,
	is_tree=False,
	parent_field=None,
	are_default_filters=True,
):
	return _run(
		report_name=report_name,
		filters=_as_dict(filters),
		user=user,
		ignore_prepared_report=ignore_prepared_report,
		custom_columns=custom_columns,
		is_tree=is_tree,
		parent_field=parent_field,
		are_default_filters=are_default_filters,
	)
