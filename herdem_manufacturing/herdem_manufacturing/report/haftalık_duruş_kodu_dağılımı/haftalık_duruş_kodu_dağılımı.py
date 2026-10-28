# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Haftalık duruş kodu dağılımı ve veri kalitesi kontrolü.
#
# Amaç: yeni duruş kodu sözlüğünün (D20–D22) sahada doğru kullanılıp
# kullanılmadığını haftalık izlemek. "Diğer Sebepler" (D12) pasife alındığı
# için buradaki asıl sinyal şudur:
#
#   * Pasif kodla açılmış kayıt  -> arayüz atlanmış / eski istemci
#   * Açıklaması boş kayıt       -> veri kalitesi düşük
#   * Haftanın tek kodda toplanması -> kod seçimi özensiz
#
# Ayrıca her hafta için kod bazında vardiya içi saatleri ve payı gösterilir.

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from herdem_manufacturing import vardiya

# Bir haftada tek kodun payı bu eşiği aşarsa satır işaretlenir. Çok küçük
# toplamlar yanlış alarm vermesin diye asgari süre de aranır.
SINGLE_CODE_WARN_PCT = 60.0
SINGLE_CODE_WARN_MIN_H = 1.0
# Raporun varsayılan geriye bakış penceresi (hafta).
DEFAULT_WEEKS = 8


def execute(filters=None):
	filters = filters or {}

	if not frappe.get_meta("Downtime Entry").has_field("custom_durma_kodu"):
		return [_("Durma Kodu")], []

	from_date, to_date = _resolve_dates(filters)
	rows, weeks = get_rows(filters, from_date, to_date)

	columns = [
		{"fieldname": "hafta", "label": _("Hafta"), "fieldtype": "Data", "width": 190},
		{"fieldname": "durma_kodu", "label": _("Durma Kodu"), "fieldtype": "Link",
		 "options": "Durma Kodu", "width": 240},
		{"fieldname": "kod_tipi", "label": _("Tip"), "fieldtype": "Data", "width": 90},
		{"fieldname": "kayit", "label": _("Kayıt"), "fieldtype": "Int", "width": 80},
		{"fieldname": "vardiya_ici_saat", "label": _("Vardiya İçi (saat)"),
		 "fieldtype": "Float", "width": 150},
		{"fieldname": "pay", "label": _("Hafta Payı (%)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "aciklamasiz", "label": _("Açıklamasız"), "fieldtype": "Int", "width": 110},
		{"fieldname": "uyari", "label": _("Uyarı"), "fieldtype": "Data", "width": 220},
	]

	chart = _build_chart(rows, weeks)
	message = _build_message(rows, weeks, from_date, to_date)

	return columns, rows, message, chart


# ---------------------------------------------------------------------------
# tarih aralığı
# ---------------------------------------------------------------------------


def _resolve_dates(filters):
	from_date = filters.get("from_date")
	to_date = filters.get("to_date")
	if from_date and to_date:
		return getdate(from_date), getdate(to_date)

	from frappe.utils import add_days, nowdate

	weeks = cint(filters.get("weeks")) or DEFAULT_WEEKS
	today = getdate(nowdate())
	# içinde bulunulan haftanın pazartesisinden geriye doğru
	this_monday = add_days(today, -today.weekday())
	return getdate(add_days(this_monday, -7 * (weeks - 1))), today


def _week_start(dt):
	dt = getdate(dt)
	return getdate(frappe.utils.add_days(dt, -dt.weekday()))


def _week_label(week_start):
	iso = week_start.isocalendar()
	end = frappe.utils.add_days(week_start, 6)
	return (
		f"{iso[0]}-W{iso[1]:02d} · "
		f"{week_start.strftime('%d.%m')} – {end.strftime('%d.%m')}"
	)


# ---------------------------------------------------------------------------
# veri
# ---------------------------------------------------------------------------


def get_rows(filters, from_date, to_date):
	"""(hafta x durma kodu) kırılımında vardiya içi süreler."""
	entries = frappe.get_all(
		"Downtime Entry",
		filters={
			"docstatus": ["<", 2],
			"from_time": ["between", [f"{from_date} 00:00:00", f"{to_date} 23:59:59"]],
		},
		fields=[
			"name",
			"workstation",
			"from_time",
			"to_time",
			"custom_durma_kodu",
			"custom_planli_durus",
			"remarks",
		],
		limit_page_length=0,
	)

	if filters.get("workstation"):
		entries = [e for e in entries if e.get("workstation") == filters["workstation"]]

	codes = _code_map()
	book = vardiya.ShiftBook()

	buckets = {}
	week_totals = {}  # week -> {"planned": dk, "unplanned": dk}
	for e in entries:
		start, end = e.get("from_time"), e.get("to_time")
		if not start or not end:
			continue

		week = _week_start(start)
		if e.get("workstation"):
			windows = book.windows(
				e.workstation,
				frappe.utils.add_days(week, -1),
				frappe.utils.add_days(week, 8),
			)
			within, _outside = vardiya.overlap_minutes(start, end, windows)
		else:
			within = flt(e.get("downtime"))

		code = e.get("custom_durma_kodu") or _("Belirsiz")
		key = (week, code)
		b = buckets.setdefault(
			key,
			{
				"kayit": 0,
				"minutes": 0.0,
				"aciklamasiz": 0,
				"pasif": 0,
			},
		)
		b["kayit"] += 1
		b["minutes"] += within
		if not str(e.get("remarks") or "").strip():
			b["aciklamasiz"] += 1
		info = codes.get(code) or {}
		if info.get("aktif") == 0:
			b["pasif"] += 1

		planned_flag = "planned" if info.get("planli") else "unplanned"
		wt = week_totals.setdefault(week, {"planned": 0.0, "unplanned": 0.0})
		wt[planned_flag] += within

	rows = []
	for (week, code), b in buckets.items():
		planned = bool((codes.get(code) or {}).get("planli"))
		wt = week_totals.get(week) or {}
		# Pay, kaydın kendi tipi içinde hesaplanır: plansız kayıplar planlı
		# duruşlarla (mola, vardiya sonu) karşılaştırılmaz.
		total = wt.get("planned" if planned else "unplanned") or 0.0
		pay = round(b["minutes"] / total * 100.0, 1) if total else 0.0

		warns = []
		if b["pasif"]:
			warns.append(_("Pasif kod ({0})").format(b["pasif"]))
		if b["aciklamasiz"]:
			warns.append(_("Açıklama yok ({0})").format(b["aciklamasiz"]))
		if (
			pay >= SINGLE_CODE_WARN_PCT
			and not planned
			and b["minutes"] / 60.0 >= SINGLE_CODE_WARN_MIN_H
		):
			warns.append(_("Plansız kaybın %{0}'i").format(int(round(pay))))

		rows.append(
			{
				"hafta": _week_label(week),
				"week_start": str(week),
				"durma_kodu": code,
				"kod_tipi": _("Planlı") if planned else _("Plansız"),
				"kayit": b["kayit"],
				"vardiya_ici_saat": round(b["minutes"] / 60.0, 2),
				"pay": pay,
				"aciklamasiz": b["aciklamasiz"],
				"uyari": ", ".join(warns),
			}
		)

	# En yeni hafta üstte; her hafta içinde uyarılı satırlar en üstte
	# (e-posta özetinde sorunlar ilk bakışta görünsün), sonra süreye göre.
	rows.sort(
		key=lambda r: (
			-getdate(r["week_start"]).toordinal(),  # yeni hafta üstte
			0 if r["uyari"] else 1,                 # uyarılı satır önce
			-r["vardiya_ici_saat"],
		)
	)
	weeks = sorted(week_totals.keys(), reverse=True)
	return rows, weeks


def _code_map():
	"""kod -> {"aktif": 0/1, "planli": 0/1}. Tek sorgu, satır başına sorgu yok."""
	meta = frappe.get_meta("Durma Kodu")
	fields = ["name"]
	fields.append("custom_aktif" if meta.has_field("custom_aktif") else "name")
	fields.append("custom_planli" if meta.has_field("custom_planli") else "name")

	out = {}
	for r in frappe.get_all("Durma Kodu", fields=fields, limit_page_length=0):
		out[r["name"]] = {
			"aktif": cint(r.get("custom_aktif", 1)),
			"planli": cint(r.get("custom_planli", 0)),
		}
	return out


# ---------------------------------------------------------------------------
# grafik / mesaj
# ---------------------------------------------------------------------------


def _build_chart(rows, weeks):
	"""Haftalık, kod bazında yığılmış çubuk (en büyük 6 plansız kod)."""
	if not rows:
		return None

	totals = {}
	for r in rows:
		if r["kod_tipi"] != _("Plansız"):
			continue
		totals[r["durma_kodu"]] = totals.get(r["durma_kodu"], 0.0) + r["vardiya_ici_saat"]
	top = [c for c, _ in sorted(totals.items(), key=lambda kv: -kv[1])[:6]]
	if not top:
		return None

	labels = [_week_label(w) for w in sorted(weeks)]
	lookup = {}
	for r in rows:
		lookup[(r["week_start"], r["durma_kodu"])] = r["vardiya_ici_saat"]

	datasets = []
	for code in top:
		datasets.append(
			{
				"name": code,
				"values": [
					lookup.get((str(w), code), 0.0) for w in sorted(weeks)
				],
			}
		)

	return {"data": {"labels": labels, "datasets": datasets}, "type": "bar"}


def _build_message(rows, weeks, from_date, to_date):
	"""Rapor üstünde görünen veri kalitesi özeti."""
	total_entries = sum(r["kayit"] for r in rows)
	pasif = sum(
		1 for r in rows if _("Pasif kod") in (r["uyari"] or "")
	)
	aciklamasiz = sum(r["aciklamasiz"] for r in rows)
	unplanned_h = sum(
		r["vardiya_ici_saat"] for r in rows if r["kod_tipi"] == _("Plansız")
	)

	def badge(label, value, ok):
		color = "#0f766e" if ok else "#b91c1c"
		mark = "✓" if ok else "!"
		return (
			f"<span style='display:inline-block;margin:2px 10px 2px 0'>"
			f"<b style='color:{color}'>{mark} {label}</b>: {value}</span>"
		)

	parts = [
		f"<div style='font-size:12px;line-height:1.6'>",
		f"<b>{_('Dönem')}:</b> {from_date.strftime('%d.%m.%Y')} – "
		f"{to_date.strftime('%d.%m.%Y')} &nbsp;·&nbsp; "
		f"<b>{_('Kayıt')}:</b> {total_entries} &nbsp;·&nbsp; "
		f"<b>{_('Plansız (vardiya içi)')}:</b> {round(unplanned_h, 1)} {_('saat')}",
		"<br>",
		badge(_("Pasif kod kullanımı"), pasif, pasif == 0),
		badge(_("Açıklamasız kayıt"), aciklamasiz, aciklamasiz == 0),
		badge(_("Hafta sayısı"), len(weeks), True),
		"</div>",
	]
	return "".join(parts)
