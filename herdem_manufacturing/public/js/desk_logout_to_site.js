// Desk logout: land on the public website instead of the login screen.
//
// Core behaviour (v16 desk bundle): `frappe.app.logout()` confirms, calls
// the `logout` RPC, then `redirect_to_login()` which hardcodes
// `/login?redirect-to=<current path>` -- so staff end up staring at the
// login form after signing out. kartek.herdem.com now doubles as the
// Kartek Soğutma corporate site, and the product decision is that signing
// out returns visitors to the storefront (`/`), from where the "Giriş"
// button goes back to /login?redirect-to=%2Fapp.
//
// Scope: only the kartek.herdem.com hostname. erb.herdem.com shares this
// app and must keep the stock behaviour, hence the hostname guard (same
// reasoning as landing_default_workspace.js: patch in place, no core edits).
//
// Session expiry is intentionally NOT touched: that flow shows its own
// dialog and should keep sending users to the login page to sign back in.
(() => {
	if (window.location.hostname !== "kartek.herdem.com") return;

	const wrap = () => {
		if (!window.frappe || !frappe.Application || !frappe.Application.prototype) {
			return false;
		}
		const proto = frappe.Application.prototype;
		if (proto.logout.__herdem_site_redirect) {
			return true;
		}
		const original = proto.logout;
		proto.logout = function () {
			frappe.confirm(__("Are you sure you want to log out?"), () => {
				frappe.call({
					method: "logout",
					callback: (r) => {
						if (r.exc) return;
						this.logged_out = true;
						// The session is gone; the website renders logged-out.
						window.location.href = "/";
					},
				});
			});
		};
		proto.logout.__herdem_site_redirect = true;
		return true;
	};

	if (wrap()) return;
	// app_include_js may execute before the desk bundle defines the class
	// (defensive; in practice the bundle is parsed first).
	let tries = 0;
	const timer = setInterval(() => {
		if (wrap() || ++tries > 200) clearInterval(timer);
	}, 50);
})();
