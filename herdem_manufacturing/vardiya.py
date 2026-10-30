# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# İş merkezi vardiya tanımları ve otomatik vardiya sonu.
# ------------------------------------------------------
# Her iş merkezi kendi vardiya yapısını taşır:
#
#   * Tek vardiya (gün içi, 07:30-17:30 / 9 saat net) -> varsayılan
#   * 2 veya 3 vardiya               -> Workstation "Working Hours" tablosunda
#                                       birden fazla satır
#
# Vardiya satırları ERPNext'in kendi `Workstation Working Hour` child
# tablosundadır; böylece çekirdek kapasite hesabı da aynı tanımı kullanır.
# Bu modül üzerine iki bilgi ekler:
#
#   custom_vardiya_adi      : "1. Vardiya", "Gün İçi", ...
#   custom_planli_mola_dk   : vardiya içindeki planlı mola (dakika)
#
# Net planlanan süre = (bitiş - başlangıç) - planlı mola.
#
# Otomatik vardiya sonu
# ---------------------
# Vardiya bittiğinde açık kalan "vardiya sonu" duruş kaydı (D14) ertesi
# vardiyaya kadar açık kalıyor ve gece/hafta sonu duruş gibi birikiyordu
# (son 30 günde 938 saat). `auto_close_shift_end_downtimes` bu kayıtları
# vardiya bitiş anında kapatır. Yalnızca Durma Kodu'nda "Vardiya Sonu Kodu"
# işaretli kayıtlar ve "otomatik vardiya sonu" açık iş merkezleri etkilenir.

from datetime import datetime, timedelta

import frappe
from frappe.utils import (
	add_days,
	cint,
	flt,
	get_datetime,
	getdate,
	now_datetime,
	nowdate,
	to_timedelta,
)

DEFAULT_SHIFT_NAME = "Gün İçi"
# Şirket standardı tek vardiya: 07:30 - 17:30, 60 dk planlı mola => 9 saat net.
DEFAULT_START = "07:30:00"
DEFAULT_END = "17:30:00"
DEFAULT_BREAK_MINS = 60.0
DEFAULT_DAILY_HOURS = 9.0

WEEKDAY_SETS = {
	"Hafta İçi (Pzt-Cum)": {0, 1, 2, 3, 4},
	"Pazartesi-Cumartesi": {0, 1, 2, 3, 4, 5},
	"Her Gün": {0, 1, 2, 3, 4, 5, 6},
}
DEFAULT_WORKING_DAYS = "Hafta İçi (Pzt-Cum)"


def is_enabled():
	"""Vardiya alanları bu sitede kurulu mu?"""
	if not frappe.db.exists("DocType", "Workstation"):
		return False
	meta = frappe.get_meta("Workstation")
	return meta.has_field("custom_vardiya_tipi") and meta.has_field("custom_calisma_gunleri")


# ---------------------------------------------------------------------------
# Vardiya tanımları
# ---------------------------------------------------------------------------


def _shift_rows(workstation):
	if not frappe.db.exists("DocType", "Workstation Working Hour"):
		return []
	return frappe.get_all(
		"Workstation Working Hour",
		filters={"parent": workstation, "parenttype": "Workstation", "parentfield": "working_hours"},
		fields=[
			"idx",
			"start_time",
			"end_time",
			"enabled",
			"custom_vardiya_adi",
			"custom_planli_mola_dk",
		],
		order_by="idx asc",
	)


def _to_minutes(value):
	return to_timedelta(value).total_seconds() / 60.0


def _shift_defs(workstation, fallback_daily_hours=DEFAULT_DAILY_HOURS):
	"""Vardiya tanımları (dakika cinsinden).

	Hiç satır yoksa tek vardiyalı varsayılan (07:30-17:30, 60 dk mola = 9 saat)
	kullanılır; `fallback_daily_hours` verilirse net süre ona eşitlenir.
	"""
	defs = []
	for row in _shift_rows(workstation):
		if row.get("enabled") is not None and not cint(row.get("enabled")):
			continue
		if row.get("start_time") is None or row.get("end_time") is None:
			# 00:00:00 geçerli bir saat; falsy kontrolü kullanılmamalı
			continue

		start_min = _to_minutes(row.start_time)
		end_min = _to_minutes(row.end_time)
		gross = end_min - start_min
		if gross <= 0:
			# Gece yarısını aşan vardiya (ör. 22:00 -> 06:00)
			gross += 24 * 60
		break_mins = min(flt(row.get("custom_planli_mola_dk")), max(gross - 1, 0))
		defs.append(
			{
				"name": row.get("custom_vardiya_adi") or f"Vardiya {row.get('idx')}",
				"start_min": start_min,
				"end_min": end_min,
				"gross_mins": gross,
				"break_mins": break_mins,
				"net_mins": gross - break_mins,
			}
		)

	if defs:
		return defs

	start_min = _to_minutes(DEFAULT_START)
	end_min = _to_minutes(DEFAULT_END)
	gross_mins = end_min - start_min
	if gross_mins <= 0:
		gross_mins += 24 * 60
	# Yedek hesapta net süre, brüt süreyi aşamaz.
	net = min(flt(fallback_daily_hours) * 60.0, gross_mins)
	return [
		{
			"name": DEFAULT_SHIFT_NAME,
			"start_min": start_min,
			"end_min": end_min,
			"gross_mins": gross_mins,
			"break_mins": gross_mins - net,
			"net_mins": net,
		}
	]


def working_days(workstation):
	pattern = None
	if is_enabled():
		pattern = frappe.db.get_value("Workstation", workstation, "custom_calisma_gunleri")
	return WEEKDAY_SETS.get(pattern or DEFAULT_WORKING_DAYS, WEEKDAY_SETS[DEFAULT_WORKING_DAYS])


class ShiftBook:
	"""İş merkezi vardiya pencereleri (tek istek içinde önbellekli)."""

	def __init__(self, fallback_daily_hours=DEFAULT_DAILY_HOURS):
		self.fallback_daily_hours = flt(fallback_daily_hours) or DEFAULT_DAILY_HOURS
		self._defs = {}
		self._days = {}
		self._windows = {}

	def defs(self, workstation):
		if workstation not in self._defs:
			self._defs[workstation] = _shift_defs(workstation, self.fallback_daily_hours)
		return self._defs[workstation]

	def days(self, workstation):
		if workstation not in self._days:
			self._days[workstation] = working_days(workstation)
		return self._days[workstation]

	def windows(self, workstation, from_date, to_date):
		"""[(date, start_dt, end_dt, net_mins, name)] aralıktaki tüm vardiyalar."""
		key = (workstation, str(from_date), str(to_date))
		if key in self._windows:
			return self._windows[key]

		defs = self.defs(workstation)
		days = self.days(workstation)
		out = []
		day = getdate(from_date)
		last = getdate(to_date)
		while day <= last:
			if day.weekday() in days:
				for d in defs:
					start = datetime.combine(day, datetime.min.time()) + timedelta(minutes=d["start_min"])
					end = datetime.combine(day, datetime.min.time()) + timedelta(minutes=d["end_min"])
					if end <= start:
						end += timedelta(days=1)
					out.append(
						{
							"date": day,
							"start": start,
							"end": end,
							"net_mins": d["net_mins"],
							"name": d["name"],
						}
					)
			day = add_days(day, 1)

		self._windows[key] = out
		return out

	def planned_minutes(self, workstation, from_date, to_date):
		return sum(w["net_mins"] for w in self.windows(workstation, from_date, to_date))

	def window_at(self, workstation, moment):
		"""Verilen anı kapsayan vardiya (yoksa None)."""
		day = getdate(moment)
		for w in self.windows(workstation, add_days(day, -1), add_days(day, 1)):
			if w["start"] <= moment < w["end"]:
				return w
		return None

	def shift_end_before(self, workstation, moment):
		"""Verilen andan önce biten en son vardiya bitişi."""
		day = getdate(moment)
		ends = [
			w["end"]
			for w in self.windows(workstation, add_days(day, -2), add_days(day, 1))
			if w["end"] <= moment
		]
		return max(ends) if ends else None


def overlap_minutes(start, end, windows):
	"""Bir zaman aralığının vardiya pencereleriyle kesişimi (dk)."""
	total = (end - start).total_seconds() / 60.0
	if total <= 0:
		return 0.0, 0.0

	within = 0.0
	for w in windows:
		inner_start = max(start, w["start"])
		inner_end = min(end, w["end"])
		if inner_end > inner_start:
			within += (inner_end - inner_start).total_seconds() / 60.0
	return within, max(total - within, 0.0)


# ---------------------------------------------------------------------------
# Durma kodu bayrakları
# ---------------------------------------------------------------------------


def _code_prefix(value):
	return str(value or "").split(":")[0].strip().upper()


def code_flags(durma_kodu):
	"""(planlı, vardiya_sonu) bayrakları."""
	if not durma_kodu or not frappe.db.exists("DocType", "Durma Kodu"):
		return 0, 0

	meta = frappe.get_meta("Durma Kodu")
	if not meta.has_field("custom_planli"):
		return 0, 0

	row = frappe.db.get_value(
		"Durma Kodu",
		durma_kodu,
		["custom_planli", "custom_vardiya_sonu"]
		if meta.has_field("custom_vardiya_sonu")
		else ["custom_planli"],
		as_dict=True,
	)
	if not row:
		return 0, 0
	return cint(row.get("custom_planli")), cint(row.get("custom_vardiya_sonu"))


def is_shift_end_code(durma_kodu):
	return bool(code_flags(durma_kodu)[1])


# ---------------------------------------------------------------------------
# Otomatik vardiya sonu
# ---------------------------------------------------------------------------


def _auto_close_enabled(workstation):
	if not is_enabled():
		return False
	if not cint(frappe.db.get_value("Workstation", workstation, "custom_otomatik_vardiya_sonu")):
		return False
	return bool(_shift_rows(workstation))


def shift_close_time(workstation, from_time, now=None):
	"""Vardiya sonu kaydı hangi anda kapatılmalı?

	* Duruş, bitmiş bir vardiyanın içinde başladıysa  -> o vardiyanın bitişi
	* Duruş, vardiyanın bitişinden sonra başladıysa   -> başlangıç anı
	  (planlı süre dışı; süre 0 olur, kayıt bilgi olarak kalır)
	* Duruş hâlâ süren bir vardiyanın içindeyse       -> None (açık bırak)
	"""
	from_time = get_datetime(from_time)
	now = get_datetime(now) if now else now_datetime()

	book = ShiftBook()
	window = book.window_at(workstation, from_time)
	if window:
		return window["end"] if window["end"] <= now else None

	# Vardiya dışında başlamış: kendisinden önce biten bir vardiya varsa
	# planlı süre dışıdır; süre sayılmaz.
	if book.shift_end_before(workstation, from_time):
		return from_time
	return None


def auto_close_shift_end_downtimes():
	"""Zamanlanmış görev: vardiya sonu duruşlarını vardiya bitişinde kapat.

	Her 10 dakikada çalışır. Yalnızca:
	  * Durma Kodu "Vardiya Sonu Kodu" işaretli,
	  * iş merkezi "otomatik vardiya sonu" açık,
	  * vardiyası bitmiş
	açık kayıtlar kapatılır.
	"""
	if not is_enabled() or not frappe.db.exists("DocType", "Downtime Entry"):
		return {"closed": 0}

	meta = frappe.get_meta("Downtime Entry")
	if not meta.has_field("custom_vardiya_sonu_kaydi"):
		return {"closed": 0}

	rows = frappe.get_all(
		"Downtime Entry",
		filters={
			"to_time": ["is", "not set"],
			"docstatus": ["<", 2],
			"custom_vardiya_sonu_kaydi": 1,
		},
		fields=["name", "workstation", "from_time"],
		limit_page_length=0,
	)
	if not rows:
		return {"closed": 0}

	now = now_datetime()
	closed = []
	for row in rows:
		if not row.workstation or not _auto_close_enabled(row.workstation):
			continue
		close_at = shift_close_time(row.workstation, row.from_time, now)
		if not close_at:
			continue

		dt = frappe.get_doc("Downtime Entry", row.name)
		dt.to_time = max(get_datetime(close_at), get_datetime(row.from_time) + timedelta(minutes=1))
		dt.flags.ignore_mandatory = True
		dt.flags.ignore_permissions = True
		dt.save(ignore_permissions=True)
		closed.append(row.name)

		if len(closed) >= 200:
			break

	if closed:
		frappe.db.commit()
		from herdem_manufacturing.overrides.workstation import _sync_workstation_status

		for workstation in {r.workstation for r in rows if r.workstation}:
			_sync_workstation_status(workstation)

	return {"closed": len(closed)}


def reconcile_shift_end_downtimes(dry_run=True):
	"""Geçmişte açık kalmış vardiya sonu kayıtlarını onarır.

	`bench --site erbend.herdem.com execute \\
	    herdem_manufacturing.vardiya.reconcile_shift_end_downtimes`

	Varsayılan deneme modudur; yazmak için `--kwargs '{"dry_run": false}'`.
	"""
	if not is_enabled():
		return {"dry_run": dry_run, "closed": 0, "log": []}

	rows = frappe.get_all(
		"Downtime Entry",
		filters={
			"to_time": ["is", "not set"],
			"docstatus": ["<", 2],
			"custom_vardiya_sonu_kaydi": 1,
		},
		fields=["name", "workstation", "from_time"],
		limit_page_length=0,
	)

	now = now_datetime()
	log = []
	for row in rows:
		if not row.workstation or not _auto_close_enabled(row.workstation):
			continue
		close_at = shift_close_time(row.workstation, row.from_time, now)
		if not close_at:
			continue
		log.append(
			{
				"name": row.name,
				"workstation": row.workstation,
				"from_time": str(row.from_time),
				"to_time": str(close_at),
			}
		)

	if not dry_run:
		for item in log:
			dt = frappe.get_doc("Downtime Entry", item["name"])
			dt.to_time = max(
				get_datetime(item["to_time"]),
				get_datetime(item["from_time"]) + timedelta(minutes=1),
			)
			dt.flags.ignore_mandatory = True
			dt.flags.ignore_permissions = True
			dt.save(ignore_permissions=True)
		frappe.db.commit()

	return {"dry_run": dry_run, "closed": len(log), "log": log}


# ---------------------------------------------------------------------------
# Özet / kontrol
# ---------------------------------------------------------------------------


def workstation_shift_summary():
	"""Her iş merkezi için günlük planlanan süre ve vardiya yapısı."""
	if not is_enabled():
		return []

	book = ShiftBook()
	today = nowdate()
	out = []
	for row in frappe.get_all(
		"Workstation",
		fields=[
			"name",
			"workstation_name",
			"custom_vardiya_tipi",
			"custom_calisma_gunleri",
			"custom_otomatik_vardiya_sonu",
		],
		order_by="name asc",
		limit_page_length=0,
	):
		defs = book.defs(row.name)
		out.append(
			{
				"workstation": row.name,
				"workstation_name": row.get("workstation_name") or row.name,
				"vardiya_tipi": row.get("custom_vardiya_tipi") or "",
				"calisma_gunleri": row.get("custom_calisma_gunleri") or "",
				"otomatik_vardiya_sonu": cint(row.get("custom_otomatik_vardiya_sonu")),
				"vardiya_sayisi": len(defs),
				"gunluk_planlanan_saat": round(sum(d["net_mins"] for d in defs) / 60.0, 2),
				"vardiyalar": ", ".join(
					f"{d['name']} ({int(d['start_min'] // 60):02d}:{int(d['start_min'] % 60):02d}"
					f"-{int(d['end_min'] // 60):02d}:{int(d['end_min'] % 60):02d}"
					f", {d['net_mins'] / 60.0:.1f} sa)"
					for d in defs
				),
			}
		)
	return out

