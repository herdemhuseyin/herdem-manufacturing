# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Work Order override for ad-hoc ("Fason İşlem" / "Acil İşlem") orders.
#
# These orders are opened by api.create_adhoc_job for work that has no stock
# effect: the production item is non-stock, the BOM raw material is only a
# placeholder and the order is created with skip_transfer. ERPNext drives a
# Work Order status from material transfer / production stock entries, so an
# ad-hoc order would stay on "Not Started" even after its Job Card is finished,
# and its "Finish" button would try to create a Manufacture Stock Entry for a
# non-stock item (which fails with "... is not a stock Item").
#
# Here an ad-hoc order's status is derived from its Job Cards instead, its
# placeholder required items are hidden, and it completes together with its
# Job Card. Everything else keeps the standard behaviour.

import frappe
from frappe.utils import flt

from erpnext.manufacturing.doctype.work_order.work_order import WorkOrder


# Production items of the off-plan orders created by api.create_adhoc_job. They
# are non-stock pseudo-items, so these orders need the ad-hoc handling below.
ADHOC_ITEM_CODES = {"FASON İŞLEM", "ACİL İŞLEM"}


def is_adhoc_work_order(work_order) -> bool:
	"""True for the off-plan orders created by api.create_adhoc_job.

	Only those carry one of the dedicated non-stock pseudo-items as their
	production item; a regular stock-item Work Order (even if tagged with an
	"İşlem Tipi") keeps the standard, stock-driven behaviour.
	"""
	return work_order.get("production_item") in ADHOC_ITEM_CODES


def _adhoc_job_cards(work_order_name):
	if not work_order_name:
		return []
	return frappe.get_all(
		"Job Card",
		filters={"work_order": work_order_name, "docstatus": ["<", 2]},
		fields=["status", "docstatus", "for_quantity", "total_completed_qty"],
	)


class HerdemWorkOrder(WorkOrder):
	def create_job_card(self):
		"""Never create a second Job Card for an ad-hoc order.

		ERPNext calls this from `on_submit` (and from the "Create Job Card"
		dialog). For a normal order a second card can be legitimate (batch
		splitting), but an off-plan order covers exactly one operation on one
		machine, so an additional card is always a duplicate. If one already
		exists the call is a no-op - and the caller is recorded in the Error Log
		so a future report can be traced back to the actual code path.
		"""
		if is_adhoc_work_order(self):
			existing = frappe.get_all(
				"Job Card",
				filters={"work_order": self.name, "docstatus": ["<", 2]},
				pluck="name",
			)
			if existing:
				import traceback

				frappe.log_error(
					title="Ad-hoc duplicate job card prevented",
					message=(
						f"Work Order {self.name} already has Job Card(s) {', '.join(existing)}.\n"
						"Creation was skipped. Caller:\n"
						+ "".join(traceback.format_stack()[-12:])
					),
				)
				return

		return super().create_job_card()

	def get_status(self, status=None):
		if not is_adhoc_work_order(self):
			return super().get_status(status)

		if self.docstatus == 0:
			return "Draft"
		if self.docstatus == 2:
			return "Cancelled"
		if self.status in ("Closed", "Stopped"):
			return self.status

		job_cards = _adhoc_job_cards(self.name)
		if not job_cards:
			return "Not Started"

		for jc in job_cards:
			if jc.docstatus == 1:
				return "Completed"
			if flt(jc.for_quantity) and flt(jc.total_completed_qty) >= flt(jc.for_quantity):
				return "Completed"

		if any(jc.status in ("Work In Progress", "On Hold") for jc in job_cards):
			return "In Process"

		return "Not Started"

	def set_required_items(self, reset_only_qty=False):
		"""Ad-hoc orders have no real material bill (the BOM is a placeholder)."""
		if is_adhoc_work_order(self):
			self.set("required_items", [])
			return
		return super().set_required_items(reset_only_qty)


def block_duplicate_adhoc_job_card(doc, method=None):
	"""`before_insert` guard for Job Cards created by hand (doc_events).

	Starting / pausing a Job Card must never add a row. Whatever path tries it,
	an off-plan Work Order keeps exactly one Job Card per operation.
	"""
	if doc.flags.get("herdem_allow_duplicate_adhoc"):
		return

	work_order = doc.get("work_order")
	if not work_order:
		return

	production_item = frappe.db.get_value("Work Order", work_order, "production_item")
	if production_item not in ADHOC_ITEM_CODES:
		return

	filters = {"work_order": work_order, "docstatus": ["<", 2]}
	if doc.get("operation"):
		filters["operation"] = doc.operation

	duplicate = frappe.get_all("Job Card", filters=filters, pluck="name", limit=1)
	if duplicate:
		frappe.throw(
			frappe._(
				"Bu iş emri için zaten bir iş emri kartı var: {0}. Aynı iş için ikinci kart oluşturulamaz."
			).format(duplicate[0]),
			title=frappe._("Mükerrer iş emri kartı"),
		)
