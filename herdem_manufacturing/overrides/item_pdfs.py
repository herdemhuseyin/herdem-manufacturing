# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Technical drawing (`.pdf`) attachments:
#   * When a Work Order / Job Card is created, every `.pdf` file attached to
#     the produced Item (stok kartı) is also attached to the document.
#   * `get_pdf_files()` is used by the Workstation dashboard API to show the
#     drawings under the Job Card / Work Order links (falling back to the
#     Item attachments for documents created before this feature).

import frappe


def _pdf_files_for(doctype, docname):
	if not docname:
		return []
	return frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": doctype,
			"attached_to_name": docname,
			"file_url": ["like", "%.pdf"],
		},
		fields=["name", "file_name", "file_url", "is_private"],
		order_by="file_name asc",
	)


def get_item_pdfs(item_code):
	""".pdf files attached to the Item (stok kartı) card."""
	return _pdf_files_for("Item", item_code)


def attach_item_pdfs(target_doctype, target_name, item_code):
	"""Attach every Item `.pdf` to the target document (idempotent)."""
	if not item_code or not target_name:
		return []

	existing = set(
		frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": target_doctype,
				"attached_to_name": target_name,
				"file_url": ["like", "%.pdf"],
			},
			pluck="file_url",
		)
	)

	attached = []
	for f in get_item_pdfs(item_code):
		if f.file_url in existing:
			continue
		new_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f.file_name,
				"file_url": f.file_url,
				"is_private": f.is_private,
				"attached_to_doctype": target_doctype,
				"attached_to_name": target_name,
			}
		)
		new_file.insert(ignore_permissions=True)
		attached.append(new_file)

	return attached


def on_work_order_after_insert(doc, method=None):
	attach_item_pdfs("Work Order", doc.name, doc.get("production_item"))


def get_pdf_files_batch(job_card_rows):
	"""`.pdf` lists for many Job Cards at once (single batch of queries).

	`job_card_rows` is a list of dicts with `name`, `work_order` and
	`production_item`. Returns {job_card_name: [file, ...]} where the list is
	the unique union of PDFs attached to the Work Order and the produced Item
	(the Item fallback keeps drawings visible for Work Orders created before
	the auto-attachment feature). The Job Card itself is intentionally not
	used: drawings are attached once, on the Work Order.
	"""
	wo_names = list({d.get("work_order") for d in job_card_rows if d.get("work_order")})
	items = list({d.get("production_item") for d in job_card_rows if d.get("production_item")})

	by_key = {}
	for doctype, names in (
		("Work Order", wo_names),
		("Item", items),
	):
		if not names:
			continue
		for f in frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": doctype,
				"attached_to_name": ["in", names],
				"file_url": ["like", "%.pdf"],
			},
			fields=["name", "file_name", "file_url", "is_private", "attached_to_name"],
			order_by="file_name asc",
		):
			by_key.setdefault((doctype, f.attached_to_name), []).append(f)

	result = {}
	for d in job_card_rows:
		files = {}
		for key in (
			("Work Order", d.get("work_order")),
			("Item", d.get("production_item")),
		):
			for f in by_key.get(key, []):
				if f.file_url not in files:
					files[f.file_url] = f
		result[d["name"]] = list(files.values())

	return result
