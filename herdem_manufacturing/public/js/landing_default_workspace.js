// Desk landing: honor the user's `default_workspace`.
//
// Frappe renders the app picker (Page "desktop") whenever the desk root
// (/desk with no route) renders, regardless of the `Default Workspace` set
// on the User document -- that field is only consulted by the website-side
// `get_home_page()` today. Staff users who have picked a Default Workspace
// should land straight in it; everyone else (none on this site) keeps the
// app picker.
//
// Wrapping `frappe.router.render` here instead of patching frappe core:
// app_include_js runs after the router object is defined but before boot
// completes, so the wrapper is in place when the first route renders. If
// Frappe ever starts honoring the field, `frappe.workspaces[slug]` routing
// still matches and the wrapper becomes a no-op (it only redirects the
// *empty* route, which core would already have replaced).
(() => {
	if (!window.frappe || !frappe.router || frappe.router.__herdem_landing_patched) return;
	frappe.router.__herdem_landing_patched = true;

	const original_render = frappe.router.render;

	frappe.router.render = function () {
		if (!this.current_route || !this.current_route[0]) {
			const def = (frappe.boot.user || {}).default_workspace;
			if (def && def.name) {
				// Same slug the router uses to key boot.allowed_workspaces.
				const slug = frappe.router.slug(def.name);
				if (slug && frappe.workspaces[slug]) {
					frappe.set_route(slug);
					return;
				}
			}
		}
		return original_render.call(this);
	};
})();
