# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt

"""Tek vardiyalı iş merkezlerinin çalışma saatlerini 07:30 - 17:30 yapar.

Şirket standardı "Gün İçi (Tek Vardiya)" 07:30 - 17:30 olarak belirlendi.
Bu patch yalnızca bir kez çalışır; sonradan bir iş merkezinin saatini elle
değiştirmek mümkündür (after_migrate bu değeri geri yazmaz).

Vardiya adı ("Gün İçi") ve planlı mola (60 dk) korunur; yalnızca başlangıç /
bitiş saatleri güncellenir. Bu yüzden net süre 9 saat olur
(10 saat brüt - 60 dk mola).
"""

import frappe
from frappe.utils import to_timedelta

SINGLE_SHIFT = "Gün İçi (Tek Vardiya)"
SHIFT_START = "07:30:00"
SHIFT_END = "17:30:00"


def execute():
	if not frappe.get_meta("Workstation").has_field("custom_vardiya_tipi"):
		return

	names = frappe.get_all(
		"Workstation",
		filters={"custom_vardiya_tipi": SINGLE_SHIFT},
		pluck="name",
		limit_page_length=0,
	)
	if not names:
		return

	updated = []
	skipped = []

	for name in names:
		doc = frappe.get_doc("Workstation", name)
		rows = list(doc.get("working_hours") or [])

		# Tek vardiya tanımında tek satır beklenir. Birden fazla satır varsa
		# (veri tutarsızlığı) dokunmuyoruz: aksi halde satırlar üst üste biner.
		if len(rows) != 1:
			skipped.append((name, len(rows)))
			continue

		row = rows[0]
		if (
			to_timedelta(row.start_time) == to_timedelta(SHIFT_START)
			and to_timedelta(row.end_time) == to_timedelta(SHIFT_END)
		):
			continue

		row.start_time = SHIFT_START
		row.end_time = SHIFT_END
		# total_working_hours / row.hours before_save'de yeniden hesaplanır.
		doc.flags.ignore_permissions = True
		doc.save()
		updated.append(name)

	frappe.db.commit()

	if updated:
		print(f"Çalışma saatleri 07:30-17:30 yapıldı: {len(updated)} iş merkezi")
		print(", ".join(updated))
	if skipped:
		print(
			"Atlandı (tek vardiya tipinde birden fazla Working Hours satırı var): "
			+ ", ".join(f"{n} ({c} satır)" for n, c in skipped)
		)
