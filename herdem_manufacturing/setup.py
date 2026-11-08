# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Idempotent setup that runs after every migrate.
#
# The Downtime Entry feature is requested for erbend.herdem.com (and our 1:1
# copy, erb.herdem.com) only, so we create its Custom Fields / Dashboard /
# Workspace only there, and disable the reports on every other site. The site
# check itself lives in herdem_manufacturing/__init__.py.

import json

import frappe
from frappe.utils import cint

from herdem_manufacturing import manufacturing_enabled

REPORT_NAME = "Durma Analizi"
# İş merkezi verimliliği (OEE): aynı veri üzerine kurulu olduğu için Durma
# Analizi ile birlikte yalnızca erbend'de etkinleştirilir.
OEE_REPORT_NAME = "İş Merkezi Verimlilik"
TREND_REPORT_NAME = "Verimlilik Trendi"
COMPONENTS_REPORT_NAME = "Verimlilik Bileşenleri"
OEE_DASHBOARD_NAME = "Verimlilik Analizi"
# Standalone efficiency workspace, later merged into the combined
# "Durma-Verimlilik" workspace. Kept only so existing sites can clean it up.
OEE_WORKSPACE_LABEL = "Verimlilik Analizi"
DASHBOARD_NAME = "Üretim Durma Analizi"
# Combined downtime + efficiency workspace (was "Durma Analizi").
WORKSPACE_LABEL = "Durma-Verimlilik"
LEGACY_WORKSPACE_LABEL = "Durma Analizi"
# Content block id of the horizontal rule separating the downtime and
# efficiency sections of the combined workspace.
SEPARATOR_BLOCK_ID = "herdem_downtime_separator"
# Live downtime board: a Desk page + a full-screen web page (see api.get_active_downtimes).
DESK_PAGE_NAME = "durma-panosu"
WEB_PAGE_ROUTE = "/downtime-dashboard"

# Frappe's Link dropdown fetches at most this many rows
# (System Settings -> Link Field Results Limit, default 10, hard max 50). The
# Downtime Entry "Durma Kodu" Link field must list every Durma Kodu row, so
# raise it on erbend. Example: 20 Durma Kodu codes were only showing 10.
LINK_RESULTS_LIMIT = 50

# ---------------------------------------------------------------------------
# Ad-hoc / off-plan work: "Fason İşlem" (parts brought from outside) and
# "Acil İşlem" (internal emergency jobs). Each is a dedicated (non-stock) item;
# a Job Card on the chosen workstation is opened through api.create_adhoc_job,
# so these jobs feed the live downtime board and the machine time exactly like
# planned production.
# ---------------------------------------------------------------------------
ADHOC_ITEM_GROUP = "Fason ve Acil İşlemler"
ADHOC_ITEM_CODES = ["FASON İŞLEM", "ACİL İŞLEM"]
# BOM raw material: a Work Order requires a BOM in this ERPNext build, and a BOM
# requires at least one raw material. This item is only a placeholder (the WO is
# created with skip_transfer, so nothing is ever transferred/consumed).
ADHOC_INPUT_ITEM = "İŞLEM GİRDİSİ"

ADHOC_WO_FIELDS = [
	{
		"fieldname": "custom_islem_tipi",
		"label": "İşlem Tipi",
		"fieldtype": "Select",
		"options": "Fason İşlem\nAcil İşlem",
		"insert_after": "production_item",
		"read_only": 1,
		"in_standard_filter": 1,
	},
	{
		"fieldname": "custom_parca_item",
		"label": "Parça / İş (Malzeme)",
		"fieldtype": "Link",
		"options": "Item",
		"insert_after": "custom_islem_tipi",
	},
	{
		"fieldname": "custom_parca",
		"label": "Parça / İş",
		"fieldtype": "Data",
		"insert_after": "custom_parca_item",
		"read_only": 1,
		"description": "custom_parca_item seçilince '<ürün kodu> - <ürün adı>' olarak otomatik yazılır.",
	},
	{
		"fieldname": "custom_isteyen",
		"label": "İsteyen Kişi",
		"fieldtype": "Data",
		"insert_after": "custom_parca",
	},
	{
		"fieldname": "custom_musteri_tedarikci",
		"label": "Müşteri / Tedarikçi",
		"fieldtype": "Data",
		"insert_after": "custom_isteyen",
	},
	{
		"fieldname": "custom_gelen_parca",
		"label": "Gelen Parça",
		"fieldtype": "Data",
		"insert_after": "custom_musteri_tedarikci",
	},
	{
		"fieldname": "custom_ilgili_uretim_emri",
		"label": "İlgili Üretim Emri",
		"fieldtype": "Link",
		"options": "Work Order",
		"insert_after": "custom_gelen_parca",
	},
	{
		"fieldname": "custom_ilgili_is_emri",
		"label": "İlgili İş Emri",
		"fieldtype": "Link",
		"options": "Job Card",
		"insert_after": "custom_ilgili_uretim_emri",
	},
	{
		"fieldname": "custom_islem_aciklama",
		"label": "Açıklama",
		"fieldtype": "Small Text",
		"insert_after": "custom_ilgili_is_emri",
	},
]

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

# ---------------------------------------------------------------------------
# Vardiya yapısı ve planlı / plansız duruş
# ---------------------------------------------------------------------------
# İş merkezleri ilk etapta "gün içi / tek vardiya / 8 saat" olarak kurulur;
# 2 veya 3 vardiya gereken iş merkezlerinde "Working Hours" tablosuna ek satır
# eklenir (bkz. vardiya.py).
WORKSTATION_SHIFT_FIELDS = [
	{
		"fieldname": "custom_vardiya_tipi",
		"label": "Vardiya Tipi",
		"fieldtype": "Select",
		"options": "Gün İçi (Tek Vardiya)\nÇoklu Vardiya",
		"default": "Gün İçi (Tek Vardiya)",
		"reqd": 1,
		"insert_after": "total_working_hours",
		"in_standard_filter": 1,
		"description": "Çoklu vardiyada aşağıdaki Working Hours tablosuna 2 veya 3 satır girin.",
	},
	{
		"fieldname": "custom_calisma_gunleri",
		"label": "Çalışma Günleri",
		"fieldtype": "Select",
		"options": "Hafta İçi (Pzt-Cum)\nPazartesi-Cumartesi\nHer Gün",
		"default": "Hafta İçi (Pzt-Cum)",
		"insert_after": "custom_vardiya_tipi",
	},
	{
		"fieldname": "custom_otomatik_vardiya_sonu",
		"label": "Vardiya Sonunda Duruşu Otomatik Kapat",
		"fieldtype": "Check",
		"default": "1",
		"insert_after": "custom_calisma_gunleri",
		"description": "Vardiya bitişinde açık kalan vardiya sonu (D14) duruş kaydı otomatik kapatılır.",
	},
]

WORKING_HOUR_SHIFT_FIELDS = [
	{
		"fieldname": "custom_vardiya_adi",
		"label": "Vardiya Adı",
		"fieldtype": "Data",
		"insert_after": "end_time",
		"in_list_view": 1,
		"columns": 3,
	},
	{
		"fieldname": "custom_planli_mola_dk",
		"label": "Planlı Mola (dk)",
		"fieldtype": "Float",
		"default": "0",
		"insert_after": "custom_vardiya_adi",
		"in_list_view": 1,
		"columns": 2,
		"description": "Vardiya içindeki çay/yemek molası. Planlanan süreden düşülür.",
	},
]

DURMA_KODU_FLAGS = [
	{
		"fieldname": "custom_planli",
		"label": "Planlı Duruş",
		"fieldtype": "Check",
		"default": "0",
		"insert_after": "durma_kodu_aciklama",
		"in_list_view": 1,
		"columns": 2,
		"description": "Planlı duruşlar (mola, planlı bakım, eğitim, vardiya sonu) üretim kaybı sayılmaz.",
	},
	{
		"fieldname": "custom_vardiya_sonu",
		"label": "Vardiya Sonu Kodu",
		"fieldtype": "Check",
		"default": "0",
		"insert_after": "custom_planli",
		"in_list_view": 1,
		"columns": 2,
		"description": "Bu kodla açılan duruş, vardiya bitişinde otomatik kapatılır.",
	},
	{
		"fieldname": "custom_aktif",
		"label": "Aktif",
		"fieldtype": "Check",
		"default": "1",
		"insert_after": "custom_vardiya_sonu",
		"in_list_view": 1,
		"in_standard_filter": 1,
		"columns": 1,
		"description": "Pasif kodlar operatörün duruş nedeni listesinde görünmez; geçmiş kayıtlar korunur.",
	},
]

# Yeni duruş kodları (kanıta dayalı).
# D12 "Diğer Sebepler" kayıtları incelendiğinde operatörlerin yazdığı
# açıklamalar bu üç nedene oturuyordu; kod sözlüğünde karşılığı yoktu.
# Bu yüzden herkes en yakın (ama yanlış) kodu seçiyordu.
DURMA_KODU_NEW_CODES = [
	{
		"name": "D20:NUMUNE / DENEME ÜRETİMİ",
		"aciklama": "Numune / deneme parçası işleme",
		"planli": 0,
		"vardiya_sonu": 0,
	},
	{
		"name": "D21:İŞ DEĞİŞİMİ / SETUP",
		"aciklama": "Yeni işe hazırlık, kalıp/takım bağlama, program yükleme",
		"planli": 0,
		"vardiya_sonu": 0,
	},
	{
		"name": "D22:İBADET / CUMA MOLASI",
		"aciklama": "Cuma ve ibadet molası (planlı)",
		"planli": 1,
		"vardiya_sonu": 0,
	},
]

# İlk kurulumda pasife alınacak kodlar. Yalnızca custom_aktif alanı ilk kez
# oluşturulduğunda uygulanır; sonrasında yönetici alanı serbestçe değiştirir.
DEACTIVATED_DURMA_KODLARI = {"D12"}

# Sözlüğün tamamı: erbend'de UI ile büyütülmüştü; yeni siteler (kartek vb.)
# yalnızca NEW_CODES ile değil tam sözlükle başlasın diye kaynak koda alındı.
DURMA_KODU_MASTER = [
	{"name": "D01:PERİYODİK BAKIM", "aciklama": "Planlı bakım — makine bakım ekibinde",
	 "planli": 1, "vardiya_sonu": 0},
	{"name": "D02:SIFIRLAMA/PROGRAMLAMA", "aciklama": "Tezgâh sıfırlama, yeni program hazırlama",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D03:MAKİNE ARIZA", "aciklama": "Makine arızalandı; bakım çağrıldı",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D04:MALZEME/SİPARİŞ YOK", "aciklama": "İşlenecek malzeme/sipariş elde değil",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D05:PERSONEL YOK", "aciklama": "Tezgâhta operatör yok",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D06:TAKIM/ELMAS DEĞİŞTİRME", "aciklama": "Aşınan takım/ucu ile değiştirme",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D07:TEMİZLİK", "aciklama": "Tezgâh ve çevre temizliği",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D08:ELEKTRİK KESİNTİSİ", "aciklama": "Elektrik kesintisi (fabrika/şebeke)",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D09:HAVA KESİNTİSİ", "aciklama": "Kompresör / basınçlı hava kesintisi",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D10:ÇAY/YEMEK MOLASI", "aciklama": "Planlı çay/yemek molası",
	 "planli": 1, "vardiya_sonu": 0},
	{"name": "D11:EĞİTİM TOPLANTI", "aciklama": "Planlı eğitim veya toplantı",
	 "planli": 1, "vardiya_sonu": 0},
	{"name": "D12:DİĞER SEBEPLER", "aciklama": "Kaldırıldı — lütfen geçerli bir neden seçin",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D13:HATALI İŞLEM", "aciklama": "Yanlış işlenen parçanın düzeltilmesi / tamiri",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D14:VARDİYA SONU", "aciklama": "Vardiya bitti; iş sonraki vardiyaya devredildi",
	 "planli": 1, "vardiya_sonu": 1},
	{"name": "D15:FASON PARÇA İŞLEME",
	 "aciklama": "Dış atölyeye (fason) verilen parçanın işlenme süresi",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D16:REVİZYON PARÇA GELMESİ", "aciklama": "Revize parçanın gelmesi bekleniyor",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D17:ARA OPERASYON", "aciklama": "İki operasyon arasında ara işlem bekleme",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D18:TASARIM HATASI",
	 "aciklama": "Tasarım hatası / proje revizyonu nedeniyle bekleme",
	 "planli": 0, "vardiya_sonu": 0},
	{"name": "D19:MALZEME HATASI", "aciklama": "Hatalı veya kusurlu malzeme nedeniyle durma",
	 "planli": 0, "vardiya_sonu": 0},
]

# ---------------------------------------------------------------------------
# erbend'de UI ile açılmış, kodda eksik kalan alanlar (durma kodu akışının
# çalışması için şart): Downtime Entry.custom_durma_kodu olmadan Durma Analizi
# ve Downtime otomasyonu üretime kapatılır. Yeni sitelerde de aynı şekilde
# kurulur; mevcut sitelerde (erbend) alanlar var olduğu için no-op'tur.
# ---------------------------------------------------------------------------
UI_PARITY_FIELDS = {
	"Downtime Entry": [
		{
			"fieldname": "custom_durma_kodu",
			"label": "Durma Kodu",
			"fieldtype": "Link",
			"options": "Durma Kodu",
			"reqd": 1,
			"in_list_view": 1,
			"insert_after": "stop_reason",
		},
		{
			"fieldname": "custom_malzemeürünler",
			"label": "Malzeme/Ürünler",
			"fieldtype": "Link",
			"options": "Item",
			"insert_after": "custom_durma_kodu",
		},
		{
			"fieldname": "custom_malzeme_adı",
			"label": "Malzeme Adı",
			"fieldtype": "Data",
			"read_only": 1,
			"in_list_view": 1,
			"fetch_from": "custom_malzemeürünler.item_name",
			"insert_after": "custom_malzemeürünler",
		},
	],
	"Job Card Time Log": [
		{
			"fieldname": "custom_çalışan_adı",
			"label": "Çalışan Adı",
			"fieldtype": "Data",
			"fetch_from": "employee.employee_name",
			"insert_after": "employee",
		},
		{
			"fieldname": "aciklama_operasyon",
			"label": "Açıklama Operasyon",
			"fieldtype": "Data",
			"insert_after": "operation",
		},
		{
			"fieldname": "durma_nedeni",
			"label": "Üretim/Duruş",
			"fieldtype": "Select",
			"options": "Üretim Bitirme\nDuruş",
			"insert_after": "aciklama_operasyon",
		},
		{
			"fieldname": "custom_table_durma_kodu",
			"label": "Durma Kodu",
			"fieldtype": "Link",
			"options": "Durma Kodu",
			"insert_after": "durma_nedeni",
		},
		# Eski sabit listeli alan: geçmiş time log'larda veri var; yeni akış
		 # custom_table_durma_kodu Link'ini kullanır, bu yüzden gizli tutulur.
		{
			"fieldname": "durma_kodu",
			"label": "Eski-Durma Kodu",
			"fieldtype": "Select",
			"hidden": 1,
			"options": (
				"D00: İŞ BİTİRME\nD01: PERİYODİK BAKIM\nD02: SIFIRLAMA/PROGRAMLAMA\n"
				"D03: MAKİNA ARIZA\nD04: MALZEME/SİPARİŞ YOK\nD05: PERSONEL YOK\n"
				"D06: TAKIM/ELMAS DEĞİŞTİRME\nD07: TEMİZLİK\nD08: ELEKTRİK KESİNTİSİ\n"
				"D09: HAVA KESİNTİSİ\nD10: ÇAY/YEMEK MOLASI\nD11: EĞİTİM/TOPLANTI\n"
				"D12: DİĞER SEBEPLER\nD13: HATALI İŞLEM\nD14: VARDİYA SONU\n"
				"D15: MESAİ SONU\nD16: REVİZYON PARÇA GELMESİ\nD17: TASARIM HATASI\n"
				"D18: MALZEME HATASI"
			),
			"insert_after": "to_time",
		},
	],
	"Job Card": [
		{
			"fieldname": "ld_urun_kodu",
			"label": "Ürün Kodu",
			"fieldtype": "Data",
			"read_only": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"fetch_from": "work_order.production_item",
			"insert_after": "bom_no",
		},
		{
			"fieldname": "ld_urun_adi",
			"label": "Ürün Adı / Açıklama",
			"fieldtype": "Data",
			"read_only": 1,
			"fetch_from": "work_order.item_name",
			"insert_after": "ld_urun_kodu",
		},
	],
}

# Seriler erbend'deki ile aynı kalsın (URE-/ISE-/DT-); PS üzerinden, böylece
# Custom Field sahipliği karışmaz.
UI_PARITY_SERIES = {
	"Work Order": "URE-.YY.-.",
	"Job Card": "ISE-.YY.-.",
	"Downtime Entry": "DT-.YY.-",
}

DOWNTIME_PLAN_FIELDS = [
	{
		"fieldname": "custom_planli_durus",
		"label": "Planlı Duruş",
		"fieldtype": "Check",
		"read_only": 1,
		"insert_after": "custom_durma_kodu",
		"in_standard_filter": 1,
	},
	{
		"fieldname": "custom_vardiya_sonu_kaydi",
		"label": "Vardiya Sonu Kaydı",
		"fieldtype": "Check",
		"read_only": 1,
		"insert_after": "custom_planli_durus",
	},
]

# İlk kurulumda planlı sayılacak durma kodları (kod ön eki: D01, D14 ...)
PLANNED_DURMA_KODLARI = {"D01", "D10", "D11", "D14", "D22"}
SHIFT_END_DURMA_KODLARI = {"D14"}

# Varsayılan tek vardiya: 07:30-17:30, 60 dk mola -> günde 9 saat net
DEFAULT_SHIFT = {
	"start_time": "07:30:00",
	"end_time": "17:30:00",
	"hours": 10.0,
	"custom_vardiya_adi": "Gün İçi",
	"custom_planli_mola_dk": 60.0,
}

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

# Haftalık duruş kodu dağılımı + veri kalitesi özeti.
# Yeni kod sözlüğünün (D20–D22) sahada doğru kullanılıp kullanılmadığını izler;
# pasif kod kullanımı ve açıklamasız kayıt varsa e-posta bunu gösterir.
WEEKLY_CODE_REPORT = "Haftalık Duruş Kodu Dağılımı"
# Haftalık özetin alıcıları. İlk sıradaki üretim onay makamıdır.
WEEKLY_CODE_DIGEST_RECIPIENTS = [
	"furkanyildiz@erbend.com",
	"herdem@herdem.com",
	"mustafa@erbend.com",
]

WEEKLY_CODE_DIGEST = {
	"description": (
		"<p><b>Nasıl okunur?</b> Satırlar hafta &times; duruş kodu kırılımındadır. "
		"<b>Hafta Payı</b>, kaydın kendi tipi (planlı / plansız) içindeki payıdır; "
		"planlı duruşlar plansız kayıpla karşılaştırılmaz.</p>"
		"<p><b>Uyarı sütununda şu üç şey aranır:</b></p>"
		"<ul>"
		"<li><b>Pasif kod</b> &mdash; kaldırılmış bir kod kullanılmış (arayüz atlanmış olabilir).</li>"
		"<li><b>Açıklama yok</b> &mdash; operatör duruş nedenini yazmamış.</li>"
		"<li><b>Plansız kaybın %X'i</b> &mdash; tek kod haftaya hâkim; kod seçimi özensiz olabilir.</li>"
		"</ul>"
		"<p>Bu sütun tamamen boşsa veri kalitesi normaldir. Raporun tamamı için "
		"aşağıdaki bağlantıyı kullanın.</p>"
	),
	# Alıcılar: üretim onay makamı (Furkan Yıldız), ERP/veri sahibi (Hüseyin
	# Erdem) ve üretim yönetimi (Mustafa Bilir). Auto Email Report alıcıları
	# boşluk/yeni satır ile ayrılır; virgül ayırıcıyı temizlemez (çekirdekteki
	# replace() sonucu atanmıyor) ve doğrulama hatası verir.
	"email_to": "\n".join(WEEKLY_CODE_DIGEST_RECIPIENTS),
	"day_of_week": "Monday",
}

DOWNTIME_REPORTS = [
	{"report_name": "Durma İş Merkezi Özeti", "ref_doctype": "Downtime Entry"},
	{"report_name": "Durma Neden Özeti", "ref_doctype": "Downtime Entry"},
	{"report_name": WEEKLY_CODE_REPORT, "ref_doctype": "Downtime Entry"},
	{"report_name": OEE_REPORT_NAME, "ref_doctype": "Job Card"},
	{"report_name": TREND_REPORT_NAME, "ref_doctype": "Job Card"},
	{"report_name": COMPONENTS_REPORT_NAME, "ref_doctype": "Job Card"},
]
# after_migrate'de DOWNTIME_SITES disindaki sitelerde pasifleştirilecek raporlar
MANAGED_REPORTS = [REPORT_NAME] + [spec["report_name"] for spec in DOWNTIME_REPORTS]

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

# ---------------------------------------------------------------------------
# Verimlilik (OEE) panosu: ayrı bir "Verimlilik Analizi" dashboard'u.
# Grafikler ilgili script report'ların döndürdüğü grafikleri kullanır.
# ---------------------------------------------------------------------------
OEE_CHARTS = [
	{
		"chart_name": "İş Merkezi OEE",
		"chart_type": "Report",
		"report_name": OEE_REPORT_NAME,
		"use_report_chart": 1,
		"type": "Bar",
		"is_public": 1,
		"filters_json": "{}",
		"color": "#8b5cf6",
	},
	{
		"chart_name": "Günlük OEE Trendi",
		"chart_type": "Report",
		"report_name": TREND_REPORT_NAME,
		"use_report_chart": 1,
		"type": "Line",
		"is_public": 1,
		"filters_json": "{}",
		"color": "#2490ef",
	},
	{
		"chart_name": "Verimlilik Bileşenleri",
		"chart_type": "Report",
		"report_name": COMPONENTS_REPORT_NAME,
		"use_report_chart": 1,
		"type": "Bar",
		"is_public": 1,
		"filters_json": "{}",
		"color": "#29cd42",
	},
]

OEE_NUMBER_CARDS = [
	{
		"label": "Bu Ay Ortalama OEE",
		"type": "Custom",
		"document_type": "Job Card",
		"method": "herdem_manufacturing.api.get_oee_this_month",
		"is_public": 1,
		"color": "#8b5cf6",
	},
	{
		"label": "Bu Ay Kullanılabilirlik",
		"type": "Custom",
		"document_type": "Job Card",
		"method": "herdem_manufacturing.api.get_availability_this_month",
		"is_public": 1,
		"color": "#2490ef",
	},
	{
		"label": "Bu Ay Performans",
		"type": "Custom",
		"document_type": "Job Card",
		"method": "herdem_manufacturing.api.get_performance_this_month",
		"is_public": 1,
		"color": "#29cd42",
	},
]


def ensure_durma_kodu_doctype():
	"""Create the "Durma Kodu" master the downtime flow links to.

	On erbend it was built in the UI (custom DocType, Stock module); new sites
	joined via ``herdem_manufacturing_enabled`` have no DB to inherit it from,
	so keep the definition here. Idempotent: existing DocType is left untouched.
	"""
	if frappe.db.exists("DocType", "Durma Kodu"):
		return
	doc = frappe.get_doc(
		{
			"doctype": "DocType",
			"name": "Durma Kodu",
			"module": "Stock",
			"custom": 1,
			"autoname": "field:durma_kodu",
			"naming_rule": "By fieldname",
			"track_changes": 1,
			"search_fields": "durma_kodu, durma_kodu_aciklama",
			"sort_field": "modified",
			"sort_order": "DESC",
			"fields": [
				{
					"fieldname": "durma_kodu",
					"fieldtype": "Data",
					"label": "Durma Kodu",
					"unique": 1,
					"in_list_view": 1,
					"reqd": 1,
				},
				{
					"fieldname": "durma_kodu_aciklama",
					"fieldtype": "Data",
					"label": "Durma Kodu Aciklama",
					"in_list_view": 1,
				},
			],
		}
	)
	doc.insert(ignore_permissions=True)


def after_migrate():
	if manufacturing_enabled():
		ensure_durma_kodu_doctype()
		ensure_downtime_custom_fields()
		ensure_ui_parity_fields()
		ensure_po_revision_fields()
		ensure_po_approver_role_permissions()
		ensure_downtime_reports()
		ensure_oee_dashboard()
		ensure_downtime_dashboard()
		ensure_link_field_results_limit()
		ensure_adhoc_job_setup()
		ensure_shift_setup()
		ensure_weekly_code_digest()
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
				"ref_doctype": spec.get("ref_doctype", "Downtime Entry"),
				"report_type": "Script Report",
				"is_standard": "Yes",
				"module": "Herdem Manufacturing",
				"disabled": 0,
			}
		)
		for role in REPORT_ROLES:
			report.append("roles", {"role": role})
		report.insert(ignore_permissions=True)


def ensure_weekly_code_digest():
	"""Haftalık duruş kodu dağılımı e-postasını kurar/günceller (idempotent).

	Pazartesi sabahı son 7 günün kod dağılımı ve veri kalitesi özeti gider.
	Alıcı listesi bir kurum politikasıdır: burada tanımlı liste ile kayıttaki
	liste farklıysa senkronlanır. Böylece onay makamı değiştiğinde tek yerden
	(WEEKLY_CODE_DIGEST_RECIPIENTS) güncellemek yeterli olur.
	"""
	if not frappe.db.exists("Report", WEEKLY_CODE_REPORT):
		return

	existing = frappe.db.get_value(
		"Auto Email Report", {"report": WEEKLY_CODE_REPORT}, "name"
	)
	if existing:
		doc = frappe.get_doc("Auto Email Report", existing)
		if (doc.email_to or "").split() != WEEKLY_CODE_DIGEST_RECIPIENTS:
			doc.email_to = WEEKLY_CODE_DIGEST["email_to"]
			doc.save(ignore_permissions=True)
		return

	doc = frappe.new_doc("Auto Email Report")
	doc.report = WEEKLY_CODE_REPORT
	doc.user = "Administrator"
	doc.enabled = 1
	doc.email_to = WEEKLY_CODE_DIGEST["email_to"]
	doc.frequency = "Weekly"
	doc.day_of_week = WEEKLY_CODE_DIGEST["day_of_week"]
	doc.format = "HTML"
	doc.from_date_field = "from_date"
	doc.to_date_field = "to_date"
	doc.dynamic_date_period = "Weekly"
	doc.filters = "{}"
	doc.description = WEEKLY_CODE_DIGEST["description"]
	doc.insert(ignore_permissions=True)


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


def ensure_ui_parity_fields():
	"""erbend'de UI ile açılmış alanları koddan da kurar (idempotent).

	Özellikle Downtime Entry.custom_durma_kodu olmadan Durma Analizi raporu ve
	Plant Floor durma otomasyonu yeni sitelerde çalışmaz.
	"""
	for doctype, specs in UI_PARITY_FIELDS.items():
		for spec in specs:
			_ensure_custom_field(spec, doctype)
	for doctype, series in UI_PARITY_SERIES.items():
		_ensure_property_setter(doctype, "naming_series", "options", series, "Text")
		_ensure_property_setter(doctype, "naming_series", "default", series, "Text")
	# Eski neden alanı Durma Kodu ile değiştirildi; zorunlu olduğundan
	# varsayılanıyla gizli kalır.
	_ensure_property_setter("Downtime Entry", "stop_reason", "hidden", "1")
	_ensure_property_setter("Downtime Entry", "stop_reason", "default", "Other", "Text")
	for doctype in UI_PARITY_FIELDS:
		frappe.clear_cache(doctype=doctype)


# ---------------------------------------------------------------------------
# Satınalma siparişi revizyon alanları (idempotent)
# ---------------------------------------------------------------------------

# Revizyon akışı yalnızca Purchase Order onay workflow'u kurulu sitelerde
# anlamlıdır (erb.herdem.com). Diğer sitelere alan eklemeyiz.
PO_REVISION_FIELDS = [
	{
		"fieldname": "custom_po_revizyon_notu",
		"label": "Revizyon Gerekçesi",
		"fieldtype": "Small Text",
		"insert_after": "custom_po_onay_tarihi",
		"read_only": 1,
		"no_copy": 1,
		"print_hide": 1,
	},
	{
		"fieldname": "custom_po_revizyon_yeni",
		"label": "Revizyon Siparişi",
		"fieldtype": "Link",
		"options": "Purchase Order",
		"insert_after": "custom_po_revizyon_notu",
		"read_only": 1,
		"no_copy": 1,
		"print_hide": 1,
		"description": "Bu sipariş revize edildiyse yerine oluşturulan yeni sipariş.",
	},
]


def ensure_po_revision_fields():
	"""Revizyon gerekçesi ve eski→yeni sipariş bağlantısı alanlarını kurar."""
	if not frappe.db.exists("Workflow", {"document_type": "Purchase Order", "is_active": 1}):
		return

	if not frappe.db.exists(
		"Custom Field", {"dt": "Purchase Order", "fieldname": "custom_po_onay_tarihi"}
	):
		return

	changed = False
	for spec in PO_REVISION_FIELDS:
		changed = _ensure_custom_field(spec, "Purchase Order") or changed
	if changed:
		frappe.clear_cache(doctype="Purchase Order")


PO_APPROVER_ROLE = "Satınalma Onay Yetkilisi"
PO_APPROVER_PERMS = {
	"read": 1,
	"write": 1,
	"submit": 1,
	"cancel": 1,
	"amend": 1,
	"print": 1,
	"email": 1,
}
# Sipariş onaylanırken ERPNext'in validate akışı bu kayıtları okur (tedarikçi
# detayı, ürün, muhasebe hesabı, şirket). Rol tek başına yeterli olsun diye
# yalnızca okuma izni verilir.
PO_APPROVER_SUPPORT_DOCTYPES = ("Supplier", "Item", "Account", "Company")


def ensure_po_approver_role_permissions():
	"""`Satınalma Onay Yetkilisi` rolüne Purchase Order izinlerini verir.

	Rol yalnızca bu sitede tanımlıdır; yoksa hiçbir şey yapılmaz. Yetkililerin
	başka roller (Purchase User/Manager) almasına gerek kalmadan siparişi
	görüp onaylayabilmesi için gereklidir.
	"""
	if not frappe.db.exists("Role", PO_APPROVER_ROLE):
		return
	if not frappe.db.exists("Workflow", {"document_type": "Purchase Order", "is_active": 1}):
		return

	# Custom DocPerm varsa Frappe standart DocPerm'ların yerine yalnızca bunları
	# kullanır. Bu yüzden önce mevcut standart izinlerin tamamını kopyala;
	# aksi hâlde tek satır eklemek diğer rollerin izinlerini siler.
	from frappe.permissions import setup_custom_perms

	setup_custom_perms("Purchase Order")

	if not frappe.db.exists(
		"Custom DocPerm",
		{"parent": "Purchase Order", "parenttype": "DocType", "role": PO_APPROVER_ROLE},
	):
		perm = frappe.new_doc("Custom DocPerm")
		perm.update(
			{
				"parent": "Purchase Order",
				"parenttype": "DocType",
				"parentfield": "permissions",
				"role": PO_APPROVER_ROLE,
				"permlevel": 0,
				**PO_APPROVER_PERMS,
			}
		)
		perm.insert(ignore_permissions=True)
		frappe.clear_cache(doctype="Purchase Order")

	# Onay sırasında ERPNext tedarikçi/ürün/hesap/şirket kayıtlarını okur.
	for doctype in PO_APPROVER_SUPPORT_DOCTYPES:
		if frappe.db.exists(
			"Custom DocPerm",
			{"parent": doctype, "parenttype": "DocType", "role": PO_APPROVER_ROLE},
		):
			continue
		setup_custom_perms(doctype)
		perm = frappe.new_doc("Custom DocPerm")
		perm.update(
			{
				"parent": doctype,
				"parenttype": "DocType",
				"parentfield": "permissions",
				"role": PO_APPROVER_ROLE,
				"permlevel": 0,
				"read": 1,
			}
		)
		perm.insert(ignore_permissions=True)
		frappe.clear_cache(doctype=doctype)


# ---------------------------------------------------------------------------
# Vardiya kurulumu (idempotent)
# ---------------------------------------------------------------------------


def _ensure_custom_field(spec, doctype, module="Herdem Manufacturing"):
	"""(yeniden) oluşturur; alan yeni eklendiyse True döner."""
	if frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": spec["fieldname"]}):
		return False

	cf = frappe.new_doc("Custom Field")
	cf.update(spec)
	cf.dt = doctype
	cf.module = module
	cf.insert(ignore_permissions=True)
	return True


def _set_custom_field_props(doctype, fieldname, props):
	"""Mevcut bir Custom Field'ın özelliklerini (ör. reqd) günceller."""
	name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname})
	if not name:
		return False

	cf = frappe.get_doc("Custom Field", name)
	changed = False
	for key, value in props.items():
		if cf.get(key) != value:
			cf.set(key, value)
			changed = True

	if changed:
		cf.save(ignore_permissions=True)
		frappe.clear_cache(doctype=doctype)
	return changed


def _ensure_property_setter(doctype, fieldname, prop, value, property_type="Check"):
	"""Standart bir alana Property Setter ile özellik ekler (idempotent)."""
	filters = {
		"doc_type": doctype,
		"field_name": fieldname,
		"property": prop,
		"doctype_or_field": "DocField",
	}
	name = frappe.db.get_value("Property Setter", filters)
	if name:
		if frappe.db.get_value("Property Setter", name, "value") == value:
			return False
		ps = frappe.get_doc("Property Setter", name)
		ps.value = value
		ps.property_type = property_type
		ps.save(ignore_permissions=True)
	else:
		ps = frappe.new_doc("Property Setter")
		ps.update(
			{
				**filters,
				"property_type": property_type,
				"value": value,
			}
		)
		ps.insert(ignore_permissions=True)

	frappe.clear_cache(doctype=doctype)
	return True


def ensure_shift_required_fields():
	"""Yeni iş merkezi vardiyasız / çalışma saatleri boş kaydedilemesin.

	* Vardiya Tipi (custom_vardiya_tipi) zorunlu.
	* Working Hours tablosu (`working_hours`) en az bir satır içermeli.
	"""
	_set_custom_field_props("Workstation", "custom_vardiya_tipi", {"reqd": 1})
	_ensure_property_setter("Workstation", "working_hours", "reqd", "1")


def ensure_shift_setup():
	"""İş merkezi vardiya alanları + planlı/plansız duruş bayrakları.

	Kurulum: ilk kez çalıştığında tüm iş merkezleri "gün içi / tek vardiya /
	8 saat" olarak tanımlanır. Sonraki çalıştırmalarda mevcut tanımlar
	korunur; yalnızca eksik alanlar tamamlanır.
	"""
	created_planli = _ensure_custom_field(DURMA_KODU_FLAGS[0], "Durma Kodu")
	_ensure_custom_field(DURMA_KODU_FLAGS[1], "Durma Kodu")
	created_aktif = _ensure_custom_field(DURMA_KODU_FLAGS[2], "Durma Kodu")
	for spec in WORKSTATION_SHIFT_FIELDS:
		_ensure_custom_field(spec, "Workstation")
	for spec in WORKING_HOUR_SHIFT_FIELDS:
		_ensure_custom_field(spec, "Workstation Working Hour")
	for spec in DOWNTIME_PLAN_FIELDS:
		_ensure_custom_field(spec, "Downtime Entry")

	for doctype in ("Durma Kodu", "Workstation", "Workstation Working Hour", "Downtime Entry"):
		frappe.clear_cache(doctype=doctype)

	# Vardiya ve çalışma saatleri zorunlu (yeni iş merkezi boş kaydedilemesin).
	ensure_shift_required_fields()

	if created_planli:
		_seed_durma_kodu_flags()

	_ensure_durma_kodu_codes()
	if created_aktif:
		_deactivate_initial_codes()

	_seed_workstation_shifts()
	_backfill_downtime_plan_flags()


def _seed_durma_kodu_flags():
	"""Planlı / vardiya sonu bayraklarını mevcut durma kodlarına yazar."""
	for row in frappe.get_all("Durma Kodu", fields=["name"], limit_page_length=0):
		code = str(row.name).split(":")[0].strip().upper()
		frappe.db.set_value(
			"Durma Kodu",
			row.name,
			{
				"custom_planli": 1 if code in PLANNED_DURMA_KODLARI else 0,
				"custom_vardiya_sonu": 1 if code in SHIFT_END_DURMA_KODLARI else 0,
			},
			update_modified=False,
		)
	frappe.clear_cache(doctype="Durma Kodu")


def _ensure_durma_kodu_codes():
	"""Eksik duruş kodlarını oluşturur (idempotent).

	Kanıt: D12 "Diğer Sebepler" kayıtlarının açıklamaları numune üretimi, iş
	değişimi/setup ve cuma molasına işaret ediyordu; sözlükte karşılığı yoktu.
	"""
	if not frappe.db.exists("DocType", "Durma Kodu"):
		return

	meta = frappe.get_meta("Durma Kodu")
	has_planli = meta.has_field("custom_planli")
	has_shift_end = meta.has_field("custom_vardiya_sonu")

	for spec in DURMA_KODU_MASTER + DURMA_KODU_NEW_CODES:
		if frappe.db.exists("Durma Kodu", spec["name"]):
			continue
		doc = frappe.new_doc("Durma Kodu")
		doc.durma_kodu = spec["name"]
		doc.durma_kodu_aciklama = spec["aciklama"]
		if has_planli:
			doc.custom_planli = spec["planli"]
		if has_shift_end:
			doc.custom_vardiya_sonu = spec["vardiya_sonu"]
		doc.insert(ignore_permissions=True)
	frappe.clear_cache(doctype="Durma Kodu")


def _deactivate_initial_codes():
	"""İlk kurulumda D12 gibi kolaycı kodları operatör listesinden çıkarır.

	Kayıt silinmez: geçmiş duruşlar koda bağlı kalır, raporlarda görünür.
	Yalnızca yeni duruş bildiriminde seçilemez.
	"""
	for name in frappe.get_all(
		"Durma Kodu", fields=["name"], limit_page_length=0, pluck="name"
	):
		code = str(name).split(":")[0].strip().upper()
		if code in DEACTIVATED_DURMA_KODLARI:
			frappe.db.set_value(
				"Durma Kodu", name, "custom_aktif", 0, update_modified=False
			)
	frappe.clear_cache(doctype="Durma Kodu")


def _seed_workstation_shifts():
	"""Vardiya tanımı olmayan iş merkezlerine varsayılan tek vardiyayı ekler.

	Workstation.save() yerine `db_update_all()` kullanılır: çekirdeğin
	`set_total_working_hours` doğrulaması çalışmaz, mevcut kayıtların
	modified tarihi değişmez.
	"""
	book_defaults = {
		"custom_vardiya_tipi": "Gün İçi (Tek Vardiya)",
		"custom_calisma_gunleri": "Hafta İçi (Pzt-Cum)",
		"custom_otomatik_vardiya_sonu": 1,
	}

	for ws in frappe.get_all("Workstation", fields=["name"], limit_page_length=0):
		doc = frappe.get_doc("Workstation", ws.name)
		changed = False

		for field, value in book_defaults.items():
			if not doc.get(field):
				doc.set(field, value)
				changed = True

		if not doc.get("working_hours"):
			doc.append("working_hours", {**DEFAULT_SHIFT, "enabled": 1})
			doc.total_working_hours = DEFAULT_SHIFT["hours"]
			changed = True
		else:
			for row in doc.get("working_hours"):
				if not row.get("custom_vardiya_adi"):
					row.custom_vardiya_adi = f"Vardiya {row.idx}"
					changed = True

		if changed:
			doc.flags.ignore_validate = True
			doc.flags.ignore_permissions = True
			# db_update_all: yeni vardiya satırlarını da yazar
			doc.db_update_all()
			frappe.db.commit()

	frappe.clear_cache(doctype="Workstation")


def _backfill_downtime_plan_flags():
	"""Eski duruş kayıtlarına planlı / vardiya sonu bayraklarını doldurur.

	Yalnızca bayrağı henüz yazılmamış (NULL) kayıtlar ele alınır; mevcut
	değerler korunur.
	"""
	if not frappe.get_meta("Downtime Entry").has_field("custom_planli_durus"):
		return

	rows = frappe.get_all(
		"Downtime Entry",
		filters={"custom_planli_durus": ["is", "not set"]},
		fields=["name", "custom_durma_kodu"],
		limit_page_length=0,
	)
	if not rows:
		return

	codes = {}
	for r in rows:
		code = str(r.get("custom_durma_kodu") or "").split(":")[0].strip().upper()
		flag = codes.get(code)
		if flag is None:
			flag = (
				1 if code in PLANNED_DURMA_KODLARI else 0,
				1 if code in SHIFT_END_DURMA_KODLARI else 0,
			)
			codes[code] = flag
		frappe.db.set_value(
			"Downtime Entry",
			r.name,
			{"custom_planli_durus": flag[0], "custom_vardiya_sonu_kaydi": flag[1]},
			update_modified=False,
		)
	frappe.clear_cache(doctype="Downtime Entry")


# ---------------------------------------------------------------------------
# Ad-hoc work setup: FASON İŞLEM / ACİL İŞLEM items + placeholder BOM + the
# Work Order fields that describe the request.
# ---------------------------------------------------------------------------


def _default_company():
	return (
		frappe.db.get_single_value("Global Defaults", "default_company")
		or frappe.defaults.get_global_default("company")
		or frappe.db.get_value("Company", {}, "name")
	)


def _ensure_item_group(name):
	if frappe.db.exists("Item Group", name):
		return name
	parent = "All Item Groups"
	if not frappe.db.exists("Item Group", parent):
		parent = frappe.db.get_value("Item Group", {"is_group": 1}, "name")
	group = frappe.new_doc("Item Group")
	group.item_group_name = name
	group.parent_item_group = parent
	group.is_group = 0
	group.insert(ignore_permissions=True)
	return group.name


def _ensure_item(item_code, item_group):
	if frappe.db.exists("Item", item_code):
		return item_code
	uom = "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_value("UOM", {}, "name")
	item = frappe.new_doc("Item")
	item.item_code = item_code
	item.item_name = item_code
	item.item_group = item_group
	item.stock_uom = uom
	item.is_stock_item = 0
	item.is_sales_item = 0
	item.is_purchase_item = 0
	item.description = item_code
	if frappe.get_meta("Item").has_field("aciklama"):
		item.aciklama = item_code
	item.insert(ignore_permissions=True)
	# Some sites run Stock Settings -> Item Code Series (e.g. kartek's "KT-#####"),
	# which overrides the requested item_code at insert. Rename so the fixed
	# codes the reports/BOms link to actually exist.
	if item.name != item_code:
		frappe.rename_doc("Item", item.name, item_code)
	return item_code


def _ensure_adhoc_bom(item_code):
	"""A Work Order needs a BOM in this build; use one placeholder BOM per item.

	The BOM has no operations (the operation is chosen per ad-hoc job) and a
	single placeholder raw material (never transferred: the WO is created with
	``skip_transfer``).
	"""
	existing = frappe.db.get_value(
		"BOM", {"item": item_code, "is_active": 1, "is_default": 1, "docstatus": 1}, "name"
	)
	if existing:
		return existing

	company = _default_company()
	bom = frappe.new_doc("BOM")
	bom.item = item_code
	bom.quantity = 1
	bom.uom = frappe.db.get_value("Item", item_code, "stock_uom") or "Nos"
	bom.company = company
	bom.currency = frappe.get_cached_value("Company", company, "default_currency")
	bom.conversion_rate = 1
	bom.rm_cost_as_per = "Valuation Rate"
	bom.is_active = 1
	bom.is_default = 1
	bom.with_operations = 0
	bom.append("items", {"item_code": ADHOC_INPUT_ITEM, "qty": 1, "uom": bom.uom, "rate": 0})
	bom.insert(ignore_permissions=True)
	bom.submit()
	return bom.name


def _ensure_adhoc_wo_fields():
	for spec in ADHOC_WO_FIELDS:
		name = frappe.db.exists("Custom Field", {"dt": "Work Order", "fieldname": spec["fieldname"]})
		if name:
			# Metadata-only properties can be synced safely; the column already
			# exists, so no DDL is involved. Field order is synced too because
			# older installs placed "Parça / İş" before "İşlem Tipi".
			updates = {
				key: spec[key]
				for key in ("label", "fieldtype", "options", "read_only", "insert_after", "description")
				if key in spec
			}
			cf = frappe.get_doc("Custom Field", name)
			changed = False
			for key, value in updates.items():
				if (cf.get(key) or None) != (value or None):
					cf.set(key, value)
					changed = True
			if changed:
				cf.flags.ignore_validate = True
				cf.save(ignore_permissions=True)
			continue

		cf = frappe.new_doc("Custom Field")
		cf.update(spec)
		cf.dt = "Work Order"
		cf.module = "Herdem Manufacturing"
		cf.insert(ignore_permissions=True)
	frappe.clear_cache(doctype="Work Order")
	_ensure_adhoc_field_order()


def _ensure_adhoc_field_order():
	"""Keep "İşlem Tipi → Parça / İş (Malzeme) → Parça / İş" in that order.

	Work Order has a `field_order` Property Setter. Once it exists, Frappe
	places fields in exactly that sequence, so a Custom Field added later
	(`custom_parca_item`) would land at the end of the form instead of next to
	the other ad-hoc fields.
	"""
	import json

	name = frappe.db.get_value(
		"Property Setter",
		{"doc_type": "Work Order", "property": "field_order"},
		"name",
	)
	if not name:
		return

	ps = frappe.get_doc("Property Setter", name)
	try:
		order = json.loads(ps.value or "[]")
	except (TypeError, ValueError):
		return

	sequence = ["custom_islem_tipi", "custom_parca_item", "custom_parca"]
	needs_fix = True
	if all(field in order for field in sequence):
		start = order.index("custom_islem_tipi")
		needs_fix = order[start : start + len(sequence)] != sequence

	if needs_fix:
		anchor = "custom_fasonacil_islem"
		rest = [field for field in order if field not in sequence]
		position = rest.index(anchor) + 1 if anchor in rest else len(rest)
		order = rest[:position] + sequence + rest[position:]
		ps.value = json.dumps(order)
		ps.save(ignore_permissions=True)
		frappe.clear_cache(doctype="Work Order")


def ensure_adhoc_job_setup():
	group = _ensure_item_group(ADHOC_ITEM_GROUP)
	_ensure_item(ADHOC_INPUT_ITEM, group)
	for item_code in ADHOC_ITEM_CODES:
		_ensure_item(item_code, group)
		_ensure_adhoc_bom(item_code)
	_ensure_adhoc_wo_fields()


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


def _downtime_shortcut_specs(dashboard_name):
	"""Downtime shortcuts on the combined workspace (order = display order)."""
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
		{
			"type": "Report",
			"link_to": WEEKLY_CODE_REPORT,
			"label": "Haftalık Kod Dağılımı",
			"color": "Yellow",
		},
	]


def _efficiency_shortcut_specs(dashboard_name):
	"""Efficiency (OEE) shortcuts, merged in from the old Verimlilik workspace."""
	return [
		{"type": "Dashboard", "link_to": dashboard_name, "label": "Verimlilik Panosu", "color": "Purple"},
		{"type": "Report", "link_to": OEE_REPORT_NAME, "label": "İş Merkezi Verimlilik", "color": "Blue"},
		{"type": "Report", "link_to": TREND_REPORT_NAME, "label": "Günlük Verimlilik Trendi", "color": "Green"},
		{"type": "Report", "link_to": COMPONENTS_REPORT_NAME, "label": "Verimlilik Bileşenleri", "color": "Orange"},
	]


def _workspace_sections(dashboard_name):
	"""The combined workspace, grouped into sections.

	The downtime shortcuts come first, then a horizontal rule and finally the
	efficiency (OEE) shortcuts.
	"""
	return [
		{"kind": "shortcuts", "specs": _downtime_shortcut_specs(dashboard_name)},
		{"kind": "separator"},
		{"kind": "shortcuts", "specs": _efficiency_shortcut_specs(OEE_DASHBOARD_NAME)},
	]


def _workspace_shortcut_specs(dashboard_name):
	"""Flat shortcut list for the combined workspace (deduplicated by label)."""
	specs = []
	seen = set()
	for section in _workspace_sections(dashboard_name):
		for spec in section.get("specs", []):
			if spec["label"] in seen:
				continue
			seen.add(spec["label"])
			specs.append(spec)
	return specs


def _shortcut_block_id(label):
	return "herdem_downtime_" + frappe.scrub(label).replace("_", "-")


def _header_block():
	return {
		"id": "herdem_downtime_hdr",
		"type": "header",
		"data": {"text": f'<span class="h4"><b>{WORKSPACE_LABEL}</b></span>', "col": 12},
	}


def _separator_block():
	"""A horizontal rule between the downtime and efficiency sections."""
	return {"id": SEPARATOR_BLOCK_ID, "type": "paragraph", "data": {"text": "<hr>", "col": 12}}


def _shortcut_block(label):
	return {
		"id": _shortcut_block_id(label),
		"type": "shortcut",
		"data": {"shortcut_name": label, "col": 6},
	}


def _compose_workspace_content(sections, extra_blocks=None):
	content = [_header_block()]
	for section in sections:
		if section["kind"] == "separator":
			content.append(_separator_block())
			continue
		content.extend(_shortcut_block(spec["label"]) for spec in section["specs"])
	content.extend(extra_blocks or [])
	return content


def _merge_legacy_workspaces():
	"""Fold the old standalone Verimlilik workspace into the combined one.

	The efficiency shortcuts now live on "Durma-Verimlilik", so the old
	"Verimlilik Analizi" workspace is removed (its Dashboard and reports are
	untouched) and the downtime workspace is renamed.
	"""
	oee_ws = frappe.db.get_value("Workspace", {"label": OEE_WORKSPACE_LABEL})
	if oee_ws:
		frappe.delete_doc("Workspace", oee_ws, force=True, ignore_permissions=True)

	legacy = frappe.db.get_value("Workspace", {"label": LEGACY_WORKSPACE_LABEL})
	if legacy and not frappe.db.exists("Workspace", WORKSPACE_LABEL):
		frappe.rename_doc("Workspace", legacy, WORKSPACE_LABEL, force=True)
		# Workspace is auto-named from `label`; keep label/title in sync with the
		# new name (rename_doc updates the name but not the field itself).
		frappe.db.set_value(
			"Workspace",
			WORKSPACE_LABEL,
			{"label": WORKSPACE_LABEL, "title": WORKSPACE_LABEL},
		)
	frappe.clear_cache()


def _ensure_workspace(dashboard_name):
	_merge_legacy_workspaces()

	sections = _workspace_sections(dashboard_name)
	specs = _workspace_shortcut_specs(dashboard_name)

	existing = frappe.db.get_value("Workspace", {"label": WORKSPACE_LABEL})
	if existing:
		_sync_workspace(existing, specs, sections)
		return

	ws = frappe.new_doc("Workspace")
	ws.label = WORKSPACE_LABEL
	ws.title = WORKSPACE_LABEL
	ws.module = "Herdem Manufacturing"
	ws.public = 1
	ws.icon = "file"
	ws.sequence_id = 9.0
	ws.content = json.dumps(_compose_workspace_content(sections))
	for spec in specs:
		ws.append("shortcuts", spec)
	ws.insert(ignore_permissions=True)


def _sync_workspace(ws_name, specs, sections):
	"""Keep the combined workspace's shortcuts and content up to date.

	Shortcut rows are added/updated by label. The content is recomposed so the
	blocks follow the section order (downtime, rule, efficiency) while any block
	the user added (e.g. a card) is preserved.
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

	managed_labels = {spec["label"] for spec in specs}
	extra_blocks = []
	for block in content:
		if not isinstance(block, dict):
			extra_blocks.append(block)
			continue
		is_managed_shortcut = (
			block.get("type") == "shortcut"
			and block.get("data", {}).get("shortcut_name") in managed_labels
		)
		if block.get("id") in ("herdem_downtime_hdr", SEPARATOR_BLOCK_ID) or is_managed_shortcut:
			continue
		extra_blocks.append(block)

	new_content = _compose_workspace_content(sections, extra_blocks)
	if json.dumps(new_content, sort_keys=True) != json.dumps(content, sort_keys=True):
		ws.content = json.dumps(new_content)
		changed = True

	if changed:
		ws.flags.ignore_permissions = True
		ws.save(ignore_permissions=True)


# ---------------------------------------------------------------------------
# Verimlilik (OEE) panosu
# ---------------------------------------------------------------------------


def ensure_oee_dashboard():
	chart_names = []
	for spec in OEE_CHARTS:
		name = _ensure_doc("Dashboard Chart", "chart_name", spec["chart_name"], spec)
		_sync_report_chart_filters(name, spec)
		chart_names.append((name, "Full" if "Trendi" in spec["chart_name"] else "Half"))

	card_names = []
	for spec in OEE_NUMBER_CARDS:
		card_names.append(_ensure_doc("Number Card", "label", spec["label"], spec))

	dashboard = {
		"dashboard_name": OEE_DASHBOARD_NAME,
		"is_default": 0,
		"charts": [{"chart": n, "width": w} for n, w in chart_names],
		"cards": [{"card": c} for c in card_names],
	}
	_ensure_doc("Dashboard", "dashboard_name", OEE_DASHBOARD_NAME, dashboard)

	cleanup_stale_chart_filters()
	# The efficiency workspace was merged into "Durma-Verimlilik" (see
	# _merge_legacy_workspaces). The dashboard above stays reachable through the
	# "Verimlilik Panosu" shortcut on that workspace.


def _set_report_disabled(disabled):
	for report_name in MANAGED_REPORTS:
		if frappe.db.exists("Report", report_name):
			frappe.db.set_value("Report", report_name, "disabled", 1 if disabled else 0)
	frappe.clear_cache()


def _ensure_doc(doctype, name_field, name_value, values):
	existing = frappe.db.get_value(doctype, {name_field: name_value})
	if existing:
		return existing
	doc = frappe.new_doc(doctype)
	doc.update(values)
	doc.insert(ignore_permissions=True)
	return doc.name
