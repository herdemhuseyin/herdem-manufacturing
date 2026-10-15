# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Workstation override: Job Card "Pause" / "Resume" support.
#
# These methods used to live directly in
# erpnext/manufacturing/doctype/workstation/workstation.py. They have been
# moved here so that `bench update` no longer has to patch erpnext core files.

import frappe

from erpnext.manufacturing.doctype.workstation.workstation import Workstation


class HerdemWorkstation(Workstation):
	@frappe.whitelist()
	def pause_job(self, job_card, complete_time, status, completed_qty, durma_nedeni, durma_kodu, explanation):
		"""Close the currently open time log of a Job Card and mark it paused."""
		import json

		from erpnext.manufacturing.doctype.job_card.job_card import make_time_log

		dctJobCardArgs = {
			"job_card_id": job_card,
			# NOTE: kept as-is (uses server time, ignores the `complete_time`
			# argument sent by the client) to preserve existing behaviour.
			"complete_time": frappe.utils.now_datetime().strftime("%Y-%m-%d %H:%M:%S"),
			"status": status,
			"completed_qty": completed_qty,
		}
		make_time_log(json.dumps(dctJobCardArgs, default=str))

		docJobCard = frappe.get_doc("Job Card", job_card)
		docJobCard.time_logs[-1].durma_nedeni = durma_nedeni
		docJobCard.time_logs[-1].custom_table_durma_kodu = durma_kodu
		docJobCard.time_logs[-1].aciklama_operasyon = explanation
		docJobCard.save()
		return docJobCard

	@frappe.whitelist()
	def resume_job(self, job_card, from_time, employee):
		"""Open a new time log for a Job Card that was previously paused."""
		import json

		from erpnext.manufacturing.doctype.job_card.job_card import make_time_log

		dctJobCardArgs = {
			"job_card_id": job_card,
			"start_time": from_time,
			"employees": [{"employee": employee}],
			"status": "Resume Job",
		}
		make_time_log(json.dumps(dctJobCardArgs, default=str))

		docJobCard = frappe.get_doc("Job Card", job_card)
		return docJobCard
