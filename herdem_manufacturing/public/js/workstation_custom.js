// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt
//
// Workstation dashboard customization.
//
// Adds Job Card "Pause" / "Resume" buttons and shows the Job Card `project`
// on the Workstation dashboard. This used to live directly in
// erpnext/manufacturing/doctype/workstation/workstation.js; it now patches
// `WorkstationDashboard.prototype` from outside erpnext core.
//
// Loaded through hooks.doctype_js = {"Workstation": "public/js/workstation_custom.js"}.

frappe.provide("frappe.templates");

const herdem_workstation_job_card_template = `
<style>
	.job-card-link {
		min-height: 100px;
	}

	.section-head-job-card {
		margin-bottom: 0px;
		padding-bottom: 0px;
	}
</style>

<div style = "max-height: 700px; overflow-y: auto;">
{% $.each(data, (idx, d) => { %}
	<div class="row form-dashboard-section job-card-link form-links border-gray-200" data-name="{{d.name}}">
		<div class="section-head section-head-job-card">
			{{ d.operation }} - {{ d.production_item }}{% if (d.item_name && d.item_name !== d.production_item) { %} - {{ d.item_name }}{% } %} - {{ d.project }}
			<span class="ml-2 collapse-indicator-job mb-1" style="">
				{{frappe.utils.icon("es-line-down", "sm", "mb-1")}}
			</span>
		</div>
		<div class="row form-section" style="width:100%;margin-bottom:10px">
			<div class="form-column col-sm-2">
				<div class="frappe-control" title="{{__('Job Card')}}" style="text-decoration:underline">
					{{ d.job_card_link }}
				</div>
				<div class="frappe-control" title="{{__('Work Order')}}" style="text-decoration:underline">
					{{ d.work_order_link }}
				</div>
				{% if(d.pdf_files) { %}
					{% $.each(d.pdf_files, (i, f) => { %}
					<div class="frappe-control herdem-pdf-link" title="{{__('Teknik Resim')}}" style="font-size:11px;">
						<a href="{{ f.file_url }}" target="_blank" rel="noopener">
							{{ "Teknik Resim : " + f.file_name }}
						</a>
					</div>
					{% }); %}
				{% } %}
			</div>
			<div class="form-column col-sm-2">
				<div class="frappe-control timer" title="{{__('Timer')}}" style="text-align:center;font-size:14px;" data-job-card = {{escape(d.name)}}>
					<span class="hours">00</span>
					<span class="colon">:</span>
					<span class="minutes">00</span>
					<span class="colon">:</span>
					<span class="seconds">00</span>
				</div>

				{% if(d.status === "Open") { %}
					<div class="frappe-control" title="{{__('Expected Start Date')}}" style="text-align:center;font-size:11px;padding-top: 4px;">
						{{ frappe.format(d.expected_start_date, { fieldtype: 'Datetime' }) }}
					</div>
				{% } else { %}
					<div class="frappe-control" title="{{__('Expected End Date')}}" style="text-align:center;font-size:11px;padding-top: 4px;">
						{{ frappe.format(d.expected_end_date, { fieldtype: 'Datetime' }) }}
					</div>
				{% } %}

			</div>
			<div class="form-column col-sm-2">
				<div class="frappe-control job-card-status" title="{{__('Status')}}" style="background:{{d.status_color}};text-align:center;border-radius:var(--border-radius-full)">
					{{ d.status }}
				</div>
			</div>
			<div class="form-column col-sm-2">
				<div class="frappe-control" title="{{__('Qty to Manufacture')}}">
					<div class="progress" title = "{{d.progress_title}}">
						<div class="progress-bar progress-bar-success" style="width: {{d.progress_percent}}%">
						</div>
					</div>
				</div>
				<div class="frappe-control" style="text-align: center; font-size: 10px;">
					{{ d.for_quantity }} / {{ d.total_completed_qty }}
				</div>
			</div>
			{% if(d.downtime) { %}
			<div class="form-column col-sm-2 text-center">
				<div class="frappe-control herdem-downtime-info" style="font-size:11px;line-height:1.4;color:var(--text-on-danger, #dd412e);word-break:break-word;">
					{% if(d.downtime.is_open === false) { %}
						<div style="font-size:10px;color:var(--text-muted);">{{ __("Son duruş") }}</div>
					{% } %}
					<div><strong>{{ d.downtime.durma_kodu }}</strong></div>
					<div>{{ d.downtime.remarks }}</div>
					<div>{{ d.downtime.link }}</div>
				</div>
			</div>
			{% } else { %}
			<div class="form-column col-sm-2"></div>
			{% } %}
			<div class="form-column col-sm-2 text-center">
				<button style="width: 85px;" class="btn btn-default btn-start {% if(d.status !== "Open") { %} hide {% } %}" job-card="{{d.name}}"> {{__("Start")}} </button>
				<button style="width: 85px;" class="btn btn-default btn-complete {% if(d.status === "Open") { %} hide {% } %}" job-card="{{d.name}}" pending-qty="{{d.for_quantity - d.transferred_qty}}"> {{__("Complete")}} </button>
				<button style="width: 85px;" class="btn btn-default btn-pause {% if(d.status === "On Hold" || d.status === "Open") { %} hide {% } %}" job-card="{{d.name}}"> {{__("Pause")}} </button>
				<button style="width: 85px;" class="btn btn-default btn-resume {% if(d.status === "Work In Progress" || d.status === "Open") { %} hide {% } %}" job-card="{{d.name}}"> {{__("Resume")}} </button>
			</div>
		</div>

		<div class="section-body section-body-job-card form-section hide">
			<hr>
			<div class="row">
				<div class="form-column col-sm-2">
					{{ __("Raw Materials") }}
				</div>
				{% if(d.make_material_request) { %}
					<div class="form-column col-sm-10 text-right">
						<button class="btn btn-default btn-xs make-material-request" job-card="{{d.name}}">{{ __("Material Request") }}</button>
					</div>
				{% } %}
			</div>

			{% if(d.raw_materials) { %}
			<table class="table table-bordered table-condensed">
				<thead>
					<tr>
						<th style="width: 5%" class="table-sr">Sr</th>

						<th style="width: 15%">{{ __("Item") }}</th>
						<th style="width: 15%">{{ __("Warehouse") }}</th>
						<th style="width: 10%">{{__("UOM")}}</th>
						<th style="width: 15%">{{__("Item Group")}}</th>
						<th style="width: 20%" >{{__("Required Qty")}}</th>
						<th style="width: 20%" >{{__("Transferred Qty")}}</th>
					</tr>
				</thead>
				<tbody>

				{% $.each(d.raw_materials, (row_index, child_row) => { %}
					<tr>
						<td class="table-sr">{{ row_index+1 }}</td>
						{% if(child_row.item_code === child_row.item_name) { %}
							<td>{{ child_row.item_code }}</td>
						{% } else { %}
							<td>{{ child_row.item_code }}: {{child_row.item_name}}</td>
						{% } %}
						<td>{{ child_row.source_warehouse }}</td>
						<td>{{ child_row.uom }}</td>
						<td>{{ child_row.item_group }}</td>
						<td>{{ child_row.required_qty }}</td>
						<td>{{ child_row.transferred_qty }}</td>
					</tr>
				{% }); %}

				</tbody>
			{% } %}

			</table>
		</div>

	</div>
{% }); %}
</div>
`;

function herdem_patch_workstation_dashboard() {
	if (window.__herdem_workstation_patched || typeof WorkstationDashboard === "undefined") {
		return;
	}
	window.__herdem_workstation_patched = true;

	const proto = WorkstationDashboard.prototype;

	// Use our API so that the Job Card `project` field is available in the
	// template, and keep the full list around for client-side search.
	proto.prepapre_dashboard = function () {
		frappe.call({
			method: "herdem_manufacturing.api.get_job_cards",
			args: {
				workstation: this.frm.doc.name,
			},
			callback: (r) => {
				if (r.message) {
					this.job_cards = r.message;
					this.herdem_all_job_cards = r.message;
					this.render_job_cards();
				}
			},
		});
	};

	// Filter the listed job cards by Job Card No, Work Order No, product
	// code/name and project (all fields provided by herdem_manufacturing.api).
	proto.herdem_filter_job_cards = function () {
		let cards = this.herdem_all_job_cards || this.job_cards || [];
		const term = (this.herdem_search_term || "").toLowerCase().trim();
		if (!term) {
			return cards;
		}
		const terms = term.split(/\s+/);
		return cards.filter((d) => {
			const haystack = [d.name, d.work_order, d.production_item, d.item_name, d.project]
				.filter(Boolean)
				.join(" ")
				.toLowerCase();
			return terms.every((t) => haystack.includes(t));
		});
	};

	proto.render_job_cards = function () {
		let me = this;

		// Search box (kept while filtering so the input keeps focus).
		if (!this.$wrapper.find(".herdem-job-card-search").length) {
			this.$wrapper.html(
				`<div class="mb-3"><input type="text" class="form-control herdem-job-card-search" autocomplete="off"
					placeholder="${__("Ara: İş Emri No / Üretim Emri No / Ürün Kodu / Ürün Adı / Proje No")}"
					value="${escape(this.herdem_search_term || "")}"></div>
				<div class="herdem-job-card-list"></div>`
			);
			this.$wrapper
				.find(".herdem-job-card-search")
				.on(
					"input",
					frappe.utils.debounce(function () {
						me.herdem_search_term = $(this).val();
						me.render_job_card_list();
					}, 300)
				);
		}

		this.render_job_card_list();
	};

	proto.render_job_card_list = function () {
		let template = frappe.render_template(herdem_workstation_job_card_template, {
			data: this.herdem_filter_job_cards(),
		});

		this.$wrapper.find(".herdem-job-card-list").html(template);
		this.prepare_timer();
		this.toggle_job_card();
		this.bind_events();
	};

	const original_bind_events = proto.bind_events;
	proto.bind_events = function () {
		original_bind_events.call(this);

		// `.off` guards against a duplicated binding while the old core patch is
		// still present (skills/`bench update` transition period).
		this.$wrapper.find(".btn-pause").off("click").on("click", (e) => {
			let job_card = $(e.currentTarget).attr("job-card");
			this.pause_job(job_card);
		});

		this.$wrapper.find(".btn-resume").off("click").on("click", (e) => {
			let job_card = $(e.currentTarget).attr("job-card");
			this.resume_job(job_card);
		});
	};

	// The Reason dropdown is filled from the `Durma Kodu` DocType, so a new
	// downtime code added there shows up in the dialog without a code change.
	// The feature is erbend-only (see overrides/workstation.py); other sites
	// keep the previous Link field.
	const HERDEM_DURMA_KODU_SITES = ["erbend.herdem.com"];

	function herdem_reason_field() {
		if (!HERDEM_DURMA_KODU_SITES.includes(frappe.boot.sitename)) {
			return Promise.resolve({
				fieldtype: "Link",
				label: __("Reason"),
				fieldname: "reason",
				reqd: 1,
				default: "",
				options: "Durma Kodu",
			});
		}

		return frappe.db
			.get_list("Durma Kodu", {
				fields: ["name"],
				filters: { custom_aktif: 1 },
				limit: 0,
				order_by: "name asc",
			})
			.then((records) => ({
				fieldtype: "Select",
				label: __("Reason"),
				fieldname: "reason",
				reqd: 1,
				default: "",
				// Leading empty option forces an explicit choice.
				options: [""].concat((records || []).map((d) => d.name)).join("\n"),
			}));
	}

	proto.pause_job = function (job_card) {
		frappe.model.with_doctype("Job Card Time Log").then(() => {
			herdem_reason_field().then((reason_field) => {
				let me = this;
				let fields = [
					reason_field,
					{
						label: "Explanation",
						fieldname: "explanation",
						fieldtype: "Data",
						reqd: 1,
						description: __(
							"Kısa ve somut yazın: ne oldu, ne bekleniyordu? (ör. 'kalıp değişimi', 'malzeme gelmedi')"
						),
					},
					{
						fieldtype: "Datetime",
						label: __("End Time"),
						fieldname: "end_time",
						reqd: 1,
						default: frappe.datetime.now_datetime(),
					},
				];
				frappe.prompt(fields, (data) => {
					if (data.reason === "") {
						frappe.throw(__("Select a reason"));
					} else if ((data.explanation || "").trim().length < 3) {
						frappe.throw(
							__(
								"Açıklama zorunlu: duruşun nedenini birkaç kelimeyle yazın."
							)
						);
					} else {
						this.frm.call({
							method: "pause_job",
							doc: this.frm.doc,
							args: {
								job_card: job_card,
								complete_time: data.end_time,
								status: "On Hold",
								completed_qty: 0,
								durma_nedeni: "Duruş",
								durma_kodu: data.reason,
								explanation: data.explanation,
							},
							callback: function (r) {
								if (r.message) {
									me.job_cards = [r.message];
									me.prepare_timer();
									me.update_job_card_details();
									me.frm.reload_doc();
								}
							},
						});
					}
				});
			});
		});
	};

	proto.resume_job = function (job_card) {
		let me = this;
		frappe.prompt(
			[
				{
					fieldtype: "Datetime",
					label: __("Start Time"),
					fieldname: "start_time",
					reqd: 1,
					default: frappe.datetime.now_datetime(),
				},
				{
					label: __("Operator"),
					fieldname: "employee",
					fieldtype: "Link",
					options: "Employee",
				},
			],
			(data) => {
				this.frm.call({
					method: "resume_job",
					doc: this.frm.doc,
					args: {
						job_card: job_card,
						from_time: data.start_time,
						employee: data.employee,
					},
					callback(r) {
						if (r.message) {
							me.job_cards = [r.message];
							me.prepare_timer();
							me.update_job_card_details();
							me.frm.reload_doc();
						}
					},
				});
			},
			__("Enter Value"),
			__("Resume Job")
		);
	};

	// Keep Pause / Resume button visibility in sync when a job card status changes.
	const original_update_job_card_details = proto.update_job_card_details;
	proto.update_job_card_details = function () {
		original_update_job_card_details.call(this);

		this.job_cards.forEach((data) => {
			let $card = this.$wrapper.find(`[data-name='${data.name}']`);

			if (data.status === "Work In Progress") {
				$card.find(".btn-pause").removeClass("hide");
				$card.find(".btn-resume").addClass("hide");
			} else if (data.status === "On Hold") {
				$card.find(".btn-pause").addClass("hide");
				$card.find(".btn-resume").removeClass("hide");
			} else {
				$card.find(".btn-pause").addClass("hide");
				$card.find(".btn-resume").addClass("hide");
			}
		});
	};
}

// Off-plan / ad-hoc work is requested for erbend.herdem.com only (see
// setup.ensure_adhoc_job_setup). The buttons open a Work Order + Job Card for
// the "FASON İŞLEM" / "ACİL İŞLEM" item of the current workstation.
const HERDEM_ADHOC_SITES = ["erbend.herdem.com"];

function herdem_add_adhoc_buttons(frm) {
	if (!HERDEM_ADHOC_SITES.includes(frappe.boot.sitename)) {
		return;
	}
	const group = __("Fason / Acil İşlem");
	if (!frm.custom_buttons || !frm.custom_buttons[__("Fason İşlem")]) {
		frm.add_custom_button(
			__("Fason İşlem"),
			() => herdem_open_adhoc_dialog(frm, "Fason İşlem"),
			group
		);
	}
	if (!frm.custom_buttons || !frm.custom_buttons[__("Acil İşlem")]) {
		frm.add_custom_button(
			__("Acil İşlem"),
			() => herdem_open_adhoc_dialog(frm, "Acil İşlem"),
			group
		);
	}
}

function herdem_open_adhoc_dialog(frm, islem_tipi) {
	const is_fason = islem_tipi === "Fason İşlem";

	const fields = [
		{
			fieldtype: "Link",
			fieldname: "operation",
			options: "Operation",
			label: __("Operasyon"),
			reqd: 1,
		},
		{ fieldtype: "Data", fieldname: "parca", label: __("Parça / İş"), reqd: 1 },
		{ fieldtype: "Float", fieldname: "qty", label: __("Adet"), default: 1, reqd: 1 },
	];

	if (is_fason) {
		fields.push(
			{ fieldtype: "Data", fieldname: "musteri_tedarikci", label: __("Müşteri / Tedarikçi") },
			{ fieldtype: "Data", fieldname: "gelen_parca", label: __("Gelen Parça") }
		);
	} else {
		fields.push(
			{
				fieldtype: "Link",
				fieldname: "ilgili_uretim_emri",
				options: "Work Order",
				label: __("İlgili Üretim Emri"),
			},
			{
				fieldtype: "Link",
				fieldname: "ilgili_is_emri",
				options: "Job Card",
				label: __("İlgili İş Emri"),
			}
		);
	}

	fields.push(
		{ fieldtype: "Data", fieldname: "isteyen", label: __("İsteyen Kişi") },
		{ fieldtype: "Small Text", fieldname: "aciklama", label: __("Açıklama") }
	);

	const dialog = new frappe.ui.Dialog({
		title: `${islem_tipi} - ${frm.doc.name}`,
		fields: fields,
		primary_action_label: __("Oluştur"),
		primary_action(values) {
			frappe.call({
				method: "herdem_manufacturing.api.create_adhoc_job",
				args: Object.assign({ workstation: frm.doc.name, islem_tipi: islem_tipi }, values),
				freeze: true,
				freeze_message: __("İş emri oluşturuluyor..."),
				callback: (r) => {
					if (!r.message) {
						return;
					}
					dialog.hide();
					frappe.show_alert({
						message: __("Oluşturuldu: İş Emri {0}", [r.message.job_card]),
						indicator: "green",
					});
					frm.reload_doc();
				},
			});
		},
	});

	dialog.show();
}

frappe.ui.form.on("Workstation", {
	onload(frm) {
		herdem_patch_workstation_dashboard();
	},
	refresh(frm) {
		herdem_patch_workstation_dashboard();
		herdem_add_adhoc_buttons(frm);
		herdem_show_shift_summary(frm);
	},
	validate(frm) {
		herdem_validate_shift(frm);
	},
});

// Vardiya tipi ve çalışma saatleri zorunlu: yeni bir iş merkezi vardiyasız
// kaydedilirse kapasite/OEE hesapları sessizce yedeğe düşer. Sunucu tarafında
// da aynı kontrol vardır (overrides/workstation.py); buradaki kontrol, boş
// bırakılan satırı sunucu "şimdiki saat" ile doldurmadan önce yakalar.
function herdem_validate_shift(frm) {
	if (!frm.doc.custom_vardiya_tipi) {
		frappe.throw(__("Vardiya Tipi zorunludur."));
	}

	const rows = (frm.doc.working_hours || []).filter(
		(r) => r.enabled === undefined || r.enabled
	);
	if (!rows.length) {
		frappe.throw(
			__(
				"En az bir çalışma saati girmelisiniz. Working Hours tablosuna vardiyanın başlangıç ve bitiş saatini ekleyin."
			)
		);
	}

	rows.forEach((r) => {
		if (!r.start_time || !r.end_time) {
			frappe.throw(
				__("Row #{0}: Başlangıç ve bitiş saati zorunludur.", [r.idx])
			);
		}
	});
}

// Vardiya özeti: günlük net planlanan süre ve vardiya sayısı.
// OEE "Planlanan" süresi bu tanımdan gelir (bkz. herdem_manufacturing/vardiya.py).
function herdem_show_shift_summary(frm) {
	if (!frm.doc || frm.doc.__islocal) return;

	const rows = (frm.doc.working_hours || []).filter(
		(r) => r.start_time != null && r.end_time != null && (r.enabled === undefined || r.enabled)
	);
	if (!rows.length) {
		frm.dashboard.add_indicator(__("Vardiya tanımı yok - OEE yedek süresi kullanılır"), "orange");
		return;
	}

	let net = 0;
	rows.forEach((r) => {
		const gross = herdem_time_to_minutes(r.end_time) - herdem_time_to_minutes(r.start_time);
		net += (gross > 0 ? gross : 0) - (r.custom_planli_mola_dk || 0);
	});
	const hours = Math.max(net, 0) / 60;

	let label = __("Vardiya: {0} x {1} sa", [rows.length, flt(hours, 1)]);
	frm.dashboard.add_indicator(label, rows.length > 1 ? "purple" : "blue");

	if (frm.doc.custom_vardiya_tipi === "Çoklu Vardiya" && rows.length < 2) {
		frm.dashboard.add_indicator(__("Çoklu vardiya seçili ama tek satır var"), "orange");
	}
}

function herdem_time_to_minutes(value) {
	if (!value) return 0;
	const parts = String(value).split(":");
	return (parseInt(parts[0], 10) || 0) * 60 + (parseInt(parts[1], 10) || 0);
}
