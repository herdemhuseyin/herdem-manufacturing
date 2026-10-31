__version__ = "0.1.0"

import frappe
from frappe.utils import cint

# Herdem uretim uyarlamalari (durma kodu akisi, OEE/durma panolari, script
# raporlari, vardiya kurallari) yalnizca burada sayilan sitelerde aktiftir:
#   erbend.herdem.com -> mustersin kendi canli sistemi
#   erb.herdem.com    -> ayni sistemin bu sunucudaki 1:1 kopyasi (2026-10-31)
#
# Baska bir kopya/amacli site kodu degistirmeden dahil olmak icin site_config.json
# icine su satiri ekler:  "herdem_manufacturing_enabled": 1
# Boylece tekrarlanan restore'lar ya da gecici dogrulama siteleri kod degisikligi
# gerektirmez.
MANUFACTURING_SITES = {"erbend.herdem.com", "erb.herdem.com"}


def manufacturing_enabled() -> bool:
	"""Bu sitede Herdem uretim uyarlamalari aktif mi?"""
	return frappe.local.site in MANUFACTURING_SITES or cint(
		frappe.conf.get("herdem_manufacturing_enabled")
	)
