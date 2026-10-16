# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Boot data for the Desk.
#
# The downtime board renderer (public/js/downtime_dashboard.js) is loaded by the
# Desk page (/app/durma-panosu) and the full-screen page (/downtime-dashboard)
# straight from /assets/... . nginx serves those files with
# `Cache-Control: max-age=31536000`, and the script URLs carry no version, so a
# browser would keep the first copy for a year and never show an updated board.
#
# Here we publish the renderer's last-modified time as `?v=<mtime>`, so a normal
# refresh picks up a new build (no hard refresh needed).

import os

import frappe

ASSET_RELATIVE_PATH = ("assets", "herdem_manufacturing", "js", "downtime_dashboard.js")
SOURCE_RELATIVE_PATH = ("public", "js", "downtime_dashboard.js")


def board_asset_version():
	"""Last-modified marker of the downtime board renderer (cache buster)."""
	candidates = []
	try:
		candidates.append(os.path.join(frappe.local.sites_path, *ASSET_RELATIVE_PATH))
	except Exception:
		pass
	try:
		candidates.append(frappe.get_app_path("herdem_manufacturing", *SOURCE_RELATIVE_PATH))
	except Exception:
		pass

	for path in candidates:
		try:
			return str(int(os.path.getmtime(path)))
		except OSError:
			continue
	return "0"


def boot_session(bootinfo):
	bootinfo.herdem_board_asset_version = board_asset_version()
