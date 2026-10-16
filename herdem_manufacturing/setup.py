# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Idempotent setup that runs after every migrate.
#
# The Downtime Entry feature is requested for erbend.herdem.com only, so we
# create its Custom Fields / Dashboard / Workspace only there, and disable the
# report on every other site.

import json

import frappe
from frappe.utils import cint

DOWNTIME_SITE = "erbend.herdem.com"
REPORT_NAME = "Durma Analizi"
DASHBOARD_NAME = "Üretim Durma Analizi"
WORKSPACE_LABEL = "Durma Analizi"
# Live downtime board: a Desk page + a full-screen web page (see api.get_active_downtimes).
DESK_PAGE_NAME = "durma-panosu"
WEB_PAGE_ROUTE = "/downtime-dashboard"

# Frappe's Link dropdown fetches at most this many rows
# (System Settings -> Link Field Results Limit, default 10, hard max 50). The
# Downtime Entry "Durma Kodu" Link field must list every Durma Kodu row, so
# raise it on erbend. Example: 20 Durma Kodu codes were only showing 10.
LINK_RESULTS_LIMIT = 50

DOWNTIME_ENTRY_FIELDS = [
	{
		"fieldname": "custom_job_card",
		"label": "Job Card",
		"fieldtype": "Link",
		"options": "Job Card",
		"insert_after": "workstation",
	},
	{
		"fieldname": "custom_work_order",
		"label": "Work Order",
		"fieldtype": "Link",
		"options": "Work Order",
		"insert_after": "custom_job_card",
	},
	{
		# read-only helper for dashboards: downtime in hours (downtime / 60)
		"fieldname": "custom_durma_saati",
		"label": "Durma Süresi (saat)",
		"fieldtype": "Float",
		"read_only": 1,
		"insert_after": "downtime",
	},
]

DASHBOARD_CHARTS = [
	{
		"chart_name": "Durma Nedeni Dağılımı",
		"chart_type": "Report",
		"report_name": "Durma Neden Özeti",
		"use_report_chart": 1,
		"type": "Bar",
		"is_public": 1,
		# Report charts need a *dict* here: the widget merges dynamic filters
		# with Object.assign(filters, dynamic_filters) and only then injects the
		# report's default date filters. With "[]" the merged result stays an
		# empty array, so the date defaults were silently dropped on first load.
		"filters_json": "{}",
		"color": "#e24c4c",
	},
	{
		"chart_name": "İş Merkezi Bazında Durma",
		"chart_type": "Report",
		"report_name": "Durma İş Merkezi Özeti",
		"use_report_chart": 1,
		"type": "Bar",
		"is_public": 1,
		"filters_json": "{}",
		"color": "#2490ef",
	},
	{
		"chart_name": "Günlük Durma Trendi",
		"chart_type": "Sum",
		"document_type": "Downtime Entry",
		"based_on": "from_time",
		"value_based_on": "custom_durma_saati",
		"timespan": "Last Year",
		"time_interval": "Daily",
		"timeseries": 1,
		"type": "Line",
		"is_public": 1,
		"filters_json": "[]",
		"color": "#29cd42",
	},
]

DOWNTIME_REPORTS = [
	{"report_name": "Durma İş Merkezi Özeti"},
	{"report_name": "Durma Neden Özeti"},
]

REPORT_ROLES = ("System Manager", "Manufacturing Manager", "Manufacturing User")

NUMBER_CARDS = [
	{
		# Custom cards: the API returns a display string including the unit
		# (e.g. "12,5 saat").
		"label": "Bu Ay Toplam Durma",
		"type": "Custom",
		"document_type": "Downtime Entry",
		"method": "herdem_manufacturing.api.get_downtime_hours_this_month",
		"is_public": 1,
		"color": "#e24c4c",
	},
	{
		"label": "Bu Ay Durma Kaydı",
		"type": "Document Type",
		"document_type": "Downtime Entry",
		"function": "Count",
		"filters_json": json.dumps([["Downtime Entry", "from_time", "Timespan", "this month", False]]),
		"is_public": 1,
		"color": "#ffa00a",
	},
	{
		"label": "Bu Yıl Toplam Durma",
		"type": "Custom",
		"document_type": "Downtime Entry",
		"method": "herdem_manufacturing.api.get_downtime_hours_this_year",
		"is_public": 1,
		"color": "#2490ef",
	},
]


def after_migrate():
	if frappe.local.site == DOWNTIME_SITE:
		ensure_downtime_custom_fields()
		ensure_downtime_reports()
		ensure_downtime_dashboard()
		ensure_link_field_results_limit()
		_set_report_disabled(False)
	else:
		_set_report_disabled(True)


def ensure_downtime_reports():
	for spec in DOWNTIME_REPORTS:
		if frappe.db.exists("Report", spec["report_name"]):
			continue
		report = frappe.new_doc("Report")
		report.update(
			{
				"report_name": spec["report_name"],
				"ref_doctype": "Downtime Entry",
				"report_type": "Script Report",
				"is_standard": "Yes",
				"module": "Herdem Manufacturing",
				"disabled": 0,
			}
		)
		for role in REPORT_ROLES:
			report.append("roles", {"role": role})
		report.insert(ignore_permissions=True)


# ---------------------------------------------------------------------------
def ensure_link_field_results_limit():
	"""Make every Durma Kodu row selectable in the Downtime Entry Link field.

	The effective value for `frappe.boot.sysdefaults.link_field_results_limit`
	lives in `tabDefaultValue` (system_defaults), not in the Single. Keep both at
	the platform maximum (50) so no Durma Kodu row is hidden in the dropdown.
	"""
	if cint(frappe.db.get_default("link_field_results_limit")) != LINK_RESULTS_LIMIT:
		frappe.db.set_default("link_field_results_limit", LINK_RESULTS_LIMIT)
	if (
		cint(frappe.db.get_single_value("System Settings", "link_field_results_limit"))
		!= LINK_RESULTS_LIMIT
	):
		frappe.db.set_single_value(
			"System Settings", "link_field_results_limit", LINK_RESULTS_LIMIT
		)
	frappe.clear_cache()


def ensure_downtime_custom_fields():
	for spec in DOWNTIME_ENTRY_FIELDS:
		if frappe.db.exists("Custom Field", {"dt": "Downtime Entry", "fieldname": spec["fieldname"]}):
			continue
		cf = frappe.new_doc("Custom Field")
		cf.update(spec)
		cf.dt = "Downtime Entry"
		cf.module = "Herdem Manufacturing"
		cf.insert(ignore_permissions=True)
		frappe.clear_cache(doctype="Downtime Entry")


def ensure_downtime_dashboard():
	chart_names = []
	for spec in DASHBOARD_CHARTS:
		name = _ensure_doc("Dashboard Chart", "chart_name", spec["chart_name"], spec)
		_sync_report_chart_filters(name, spec)
		chart_names.append((name, "Half" if "Trendi" not in spec["chart_name"] else "Full"))

	card_names = []
	for spec in NUMBER_CARDS:
		card_names.append(_ensure_doc("Number Card", "label", spec["label"], spec))

	dashboard = {
		"dashboard_name": DASHBOARD_NAME,
		"is_default": 0,
		"charts": [{"chart": n, "width": w} for n, w in chart_names],
		"cards": [{"card": c} for c in card_names],
	}
	dash_name = _ensure_doc("Dashboard", "dashboard_name", DASHBOARD_NAME, dashboard)

	cleanup_stale_chart_filters()
	_ensure_workspace(dash_name)


def _sync_report_chart_filters(chart_name, spec):
	"""Keep an existing report chart's stored filters in a usable shape.

	`_ensure_doc` only creates missing docs, so charts that already exist before
	this fix (e.g. with a list-shaped `filters_json`) have to be refreshed
	explicitly. Report charts must store a dict so the widget can merge the
	report's default date filters. Non-report charts keep whatever the user
	configured.
	"""
	if spec.get("chart_type") != "Report":
		return
	for field in ("filters_json", "dynamic_filters_json"):
		wanted = spec.get(field)
		if wanted is None:
			continue
		if frappe.db.get_value("Dashboard Chart", chart_name, field) != wanted:
			frappe.db.set_value("Dashboard Chart", chart_name, field, wanted)


def cleanup_stale_chart_filters():
	"""Drop list-shaped (stale document-type) filters from Dashboard Settings.

	Report charts expect a mapping. A leftover list (saved while the widget was a
	document-type chart) is forwarded verbatim to query_report.run, which fails
	and leaves the widget stuck on "Loading...". The run() override also guards
	this at request time, but removing the bad config lets the filter dialog and
	the default date range work again for that user.
	"""
	chart_types = {
		row["name"]: row["chart_type"]
		for row in frappe.get_all("Dashboard Chart", fields=["name", "chart_type"])
	}
	for settings in frappe.get_all("Dashboard Settings", fields=["name", "chart_config"]):
		config = frappe.parse_json(settings.chart_config) if settings.chart_config else {}
		if not isinstance(config, dict):
			continue
		changed = False
		for chart_name, chart_config in config.items():
			if chart_types.get(chart_name) != "Report" or not isinstance(chart_config, dict):
				continue
			if isinstance(chart_config.get("filters"), list):
				del chart_config["filters"]
				changed = True
		if changed:
			frappe.db.set_value(
				"Dashboard Settings",
				settings.name,
				"chart_config",
				json.dumps(config),
				update_modified=False,
			)


def _workspace_shortcut_specs(dashboard_name):
	"""Shortcuts shown on the Durma Analizi workspace (order = display order)."""
	return [
		{"type": "Dashboard", "link_to": dashboard_name, "label": "Durma Panosu", "color": "Blue"},
		{"type": "Page", "link_to": DESK_PAGE_NAME, "label": "Canlı Durma Panosu", "color": "Red"},
		{
			"type": "URL",
			"link_to": "",
			"url": WEB_PAGE_ROUTE,
			"label": "Tam Ekran Durma Panosu",
			"color": "Green",
		},
		{"type": "Report", "link_to": REPORT_NAME, "label": "Durma Analizi Raporu", "color": "Orange"},
	]


def _shortcut_block_id(label):
	return "herdem_downtime_" + frappe.scrub(label).replace("_", "-")


def _ensure_workspace(dashboard_name):
	specs = _workspace_shortcut_specs(dashboard_name)

	existing = frappe.db.get_value("Workspace", {"label": WORKSPACE_LABEL})
	if existing:
		_sync_workspace(existing, specs)
		return

	content = [
		{
			"id": "herdem_downtime_hdr",
			"type": "header",
			"data": {"text": '<span class="h4"><b>Durma Analizi</b></span>', "col": 12},
		}
	]
	for spec in specs:
		content.append(
			{
				"id": _shortcut_block_id(spec["label"]),
				"type": "shortcut",
				"data": {"shortcut_name": spec["label"], "col": 6},
			}
		)

	ws = frappe.new_doc("Workspace")
	ws.label = WORKSPACE_LABEL
	ws.title = WORKSPACE_LABEL
	ws.module = "Herdem Manufacturing"
	ws.public = 1
	ws.icon = "file"
	ws.sequence_id = 9.0
	ws.content = json.dumps(content)
	for spec in specs:
		ws.append("shortcuts", spec)
	ws.insert(ignore_permissions=True)


def _sync_workspace(ws_name, specs):
	"""Keep an existing workspace's shortcuts and content up to date.

	Workspaces are user-facing and can be edited, so this only adds what is
	missing and re-points known shortcuts (e.g. after a report rename); it never
	removes anything the user added.
	"""
	ws = frappe.get_doc("Workspace", ws_name)
	changed = False

	by_label = {sc.label: sc for sc in ws.shortcuts}
	for spec in specs:
		sc = by_label.get(spec["label"])
		if not sc:
			ws.append("shortcuts", spec)
			changed = True
			continue
		for field in ("type", "link_to", "url", "color"):
			wanted = spec.get(field)
			if wanted is not None and sc.get(field) != wanted:
				sc.set(field, wanted)
				changed = True

	content = frappe.parse_json(ws.content) if ws.content else []
	if not isinstance(content, list):
		content = []
	present = {
		block.get("data", {}).get("shortcut_name")
		for block in content
		if isinstance(block, dict) and block.get("type") == "shortcut"
	}
	for spec in specs:
		if spec["label"] in present:
			continue
		content.append(
			{
				"id": _shortcut_block_id(spec["label"]),
				"type": "shortcut",
				"data": {"shortcut_name": spec["label"], "col": 6},
			}
		)
		changed = True

	if changed:
		ws.content = json.dumps(content)
		ws.flags.ignore_permissions = True
		ws.save(ignore_permissions=True)


def _set_report_disabled(disabled):
	if frappe.db.exists("Report", REPORT_NAME):
		frappe.db.set_value("Report", REPORT_NAME, "disabled", 1 if disabled else 0)
		frappe.clear_cache()


def _ensure_doc(doctype, name_field, name_value, values):
	existing = frappe.db.get_value(doctype, {name_field: name_value})
	if existing:
		return existing
	doc = frappe.new_doc(doctype)
	doc.update(values)
	doc.insert(ignore_permissions=True)
	return doc.name
