app_name = "herdem_manufacturing"
app_title = "Herdem Manufacturing"
app_publisher = "Herdem"
app_description = "Herdem ERP ozelestirmeleri"
app_email = "admin@herdem.com"
app_license = "gpl-3.0"

# DocType controller overrides
# ----------------------------
# Workstation: Job Card Pause / Resume methods.
# Job Card: time-log overlap validation intentionally disabled.
override_doctype_class = {
	"Workstation": "herdem_manufacturing.overrides.workstation.HerdemWorkstation",
	"Job Card": "herdem_manufacturing.overrides.job_card.HerdemJobCard",
	# Ad-hoc ("Fason İşlem" / "Acil İşlem") orders have no stock effect; derive
	# their status from their Job Cards instead of from stock entries.
	"Work Order": "herdem_manufacturing.overrides.work_order.HerdemWorkOrder",
	# Custom DocTypes moved from erpnext core into this app.
	"OneriForm": "herdem_manufacturing.herdem_manufacturing.doctype.oneriform.oneriform.OneriForm",
	"Uygunsuzluk Kat": "herdem_manufacturing.herdem_manufacturing.doctype.uygunsuzluk_kat.uygunsuzluk_kat.UygunsuzlukKat",
	"Uygunsuzluk Par": "herdem_manufacturing.herdem_manufacturing.doctype.uygunsuzluk_par.uygunsuzluk_par.UygunsuzlukPar",
}

# Whitelisted method overrides
# ----------------------------
# Sanitise malformed (list-shaped) filters before they reach a Script Report.
# Report dashboard charts can forward a stale per-user list-shaped filter config
# that makes frappe.desk.query_report.run raise and leaves the widget stuck on
# "Loading..." forever. See herdem_manufacturing/overrides/query_report.py.
override_whitelisted_methods = {
	"frappe.desk.query_report.run": "herdem_manufacturing.overrides.query_report.run",
	# Onaysız satınalma siparişi e-posta ile dışarı gönderilemez.
	"frappe.core.doctype.communication.email.make": "herdem_manufacturing.overrides.purchase_order_email.make",
	# Onaylanmış siparişte "Ürünleri Güncelle" sunucu tarafında da kapalı.
	"erpnext.controllers.accounts_controller.update_child_qty_rate": (
		"herdem_manufacturing.overrides.purchase_order.update_child_qty_rate"
	),
}

# Form JS loaded on top of the core doctype JS
# --------------------------------------------
doctype_js = {
	"Workstation": "public/js/workstation_custom.js",
	"Work Order": "public/js/work_order_custom.js",
	"Purchase Order": "public/js/purchase_order_form.js",
}

doctype_list_js = {
	"Purchase Order": "public/js/purchase_order_list.js",
}

# Desk-wide CSS
# --------------
# ERPNext's Plant Floor template renders the workstation image without any size
# constraint (see the file for the measured overflow numbers), so machine photos
# spill out of their card and overlap the neighbours. Scoped to
# .plant-floor-container; our own downtime board uses `hdt-` classes and is
# unaffected.
#
# Bundle-style name on purpose: `bench build` turns it into a content-hashed
# file (plant_floor.bundle.<HASH>.css) and frappe maps it through assets.json,
# so an edited stylesheet is picked up immediately instead of being served from
# the browser's year-long /assets cache.
app_include_css = ["plant_floor.bundle.css"]

# Desk-wide JS
# ------------
# Breaks an air-datepicker <-> change-event loop that freezes the whole Desk
# when a Dialog with a Date control carrying a `default` is shown and then
# `dialog.set_values(...)` is called with a different value. This is exactly
# what the Dashboard Chart (report-backed) filter dialog does. See the file
# header for the full explanation.
app_include_js = [
	"/assets/herdem_manufacturing/js/desk_date_fix.js",
	"/assets/herdem_manufacturing/js/landing_default_workspace.js",
	# PO onay isteğinde alıcıyı `Satınalma Onay Yetkilisi` rolünden seçtirir.
	"/assets/herdem_manufacturing/js/po_approver_picker.js",
	# kartek.herdem.com only (guarded in the file): logout lands on the
	# corporate site homepage instead of the login screen.
	"/assets/herdem_manufacturing/js/desk_logout_to_site.js",
]

# Expose a cache-busting version (file mtime) for the downtime board renderer,
# so the Desk page and the full-screen page can add "?v=" to its script URL.
# nginx serves /assets with `Cache-Control: max-age=31536000`; without a version
# a browser keeps the first copy of the (unversioned) script for a year.
boot_session = "herdem_manufacturing.boot.boot_session"

# Runs after every migrate (idempotent).
# Creates the Downtime-Entry analysis artifacts on erbend.herdem.com only.
after_migrate = ["herdem_manufacturing.setup.after_migrate"]

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "herdem_manufacturing",
# 		"logo": "/assets/herdem_manufacturing/logo.png",
# 		"title": "Herdem Manufacturing",
# 		"route": "/herdem_manufacturing",
# 		"has_permission": "herdem_manufacturing.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/herdem_manufacturing/css/herdem_manufacturing.css"
# app_include_js = "/assets/herdem_manufacturing/js/herdem_manufacturing.js"

# include js, css files in header of web template
# web_include_css = "/assets/herdem_manufacturing/css/herdem_manufacturing.css"
# web_include_js = "/assets/herdem_manufacturing/js/herdem_manufacturing.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "herdem_manufacturing/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "herdem_manufacturing/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "herdem_manufacturing.utils.jinja_methods",
# 	"filters": "herdem_manufacturing.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "herdem_manufacturing.install.before_install"
# after_install = "herdem_manufacturing.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "herdem_manufacturing.uninstall.before_uninstall"
# after_uninstall = "herdem_manufacturing.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "herdem_manufacturing.utils.before_app_install"
# after_app_install = "herdem_manufacturing.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "herdem_manufacturing.utils.before_app_uninstall"
# after_app_uninstall = "herdem_manufacturing.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "herdem_manufacturing.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	# Attach the Item's technical drawing (.pdf) files to every new
	# Work Order. Job Cards show the drawing through their Work Order.
	"Work Order": {
		"after_insert": "herdem_manufacturing.overrides.item_pdfs.on_work_order_after_insert",
	},
	# Keep custom_durma_saati (hours) in sync with downtime (minutes), and keep
	# the Workstation status aligned when downtime is opened/closed by hand.
	"Downtime Entry": {
		"validate": "herdem_manufacturing.overrides.downtime_entry.on_validate",
		"on_update": "herdem_manufacturing.overrides.downtime_entry.on_update",
	},
	# Satınalma Siparişi onay kapısı: yalnızca `Satınalma Onay Yetkilisi` rolü onaylar/iptal eder.
	# Workflow'a ek olarak doğrudan submit/cancel çağrılarını da kapatır.
	"Purchase Order": {
		"onload": "herdem_manufacturing.overrides.purchase_order.onload_purchase_order",
		"validate": "herdem_manufacturing.overrides.purchase_order.validate_purchase_order",
		"before_submit": "herdem_manufacturing.overrides.purchase_order.before_submit_purchase_order",
		"before_cancel": "herdem_manufacturing.overrides.purchase_order.before_cancel_purchase_order",
		# Taslak/Red Edildi siparişlerin çıktısı alınamaz (yazdırma kapısı).
		"before_print": "herdem_manufacturing.overrides.purchase_order.before_print_purchase_order",
	},
	# Onaysız satınalma siparişi e-posta ile dışarı gönderilemez (2. katman).
	"Communication": {
		"validate": "herdem_manufacturing.overrides.purchase_order_email.validate_communication",
	},
	# Close stale Downtime Entries when a Job Card starts/finishes work, so a
	# workstation that runs again (e.g. the operator started another Job Card
	# instead of using Resume) does not stay on the live downtime board.
	"Job Card": {
		"before_insert": "herdem_manufacturing.overrides.work_order.block_duplicate_adhoc_job_card",
		"on_update": "herdem_manufacturing.overrides.workstation.on_job_card_change",
		"on_cancel": "herdem_manufacturing.overrides.workstation.on_job_card_change",
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"cron": {
		# Vardiya sonu duruşlarını (D14) vardiya bitişinde kapatır. Kayıtlar
		# ertesi vardiyaya kadar açık kalırsa gece/hafta sonu duruş gibi
		# birikiyor ve duruş/OEE göstergelerini şişiriyordu. Bkz. vardiya.py.
		"*/10 * * * *": [
			"herdem_manufacturing.vardiya.auto_close_shift_end_downtimes",
		],
	},
}

# Testing
# -------

# before_tests = "herdem_manufacturing.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {}
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "herdem_manufacturing.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "herdem_manufacturing.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["herdem_manufacturing.utils.before_request"]
# after_request = ["herdem_manufacturing.utils.after_request"]

# Job Events
# ----------
# before_job = ["herdem_manufacturing.utils.before_job"]
# after_job = ["herdem_manufacturing.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"herdem_manufacturing.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

