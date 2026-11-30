# Daily POS Sales Summary
# Script Report for ERPNext v15 + POS Awesome (POS Invoice based)
#
# Rows: one per POS Profile + Cashier
# Summary cards: totals, transactions, average basket, comparison with previous period
# Chart: sales by hour

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, fmt_money, get_fullname, getdate, today

# What the customer actually paid (respects rounding when enabled)
TOTAL_EXPR = (
	"if(ifnull(pi.base_rounded_total, 0) = 0, pi.base_grand_total, pi.base_rounded_total)"
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")

	invoices = get_invoices(filters)
	payments = get_payments(filters)
	item_qty = get_item_qty(filters)

	modes = sorted({p.mode_of_payment for p in payments})
	columns = get_columns(modes)
	data = build_rows(invoices, payments, item_qty, modes, currency)
	chart = get_hourly_chart(invoices, currency)
	summary = get_report_summary(filters, invoices, item_qty, currency)

	return columns, data, None, chart, summary


# ---------------------------------------------------------------- filters


def validate_filters(filters):
	if not filters.company:
		frappe.throw(_("Please select a Company"))

	filters.from_date = getdate(filters.from_date or today())
	filters.to_date = getdate(filters.to_date or filters.from_date)

	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date"))


def get_conditions(filters):
	conditions = [
		"pi.docstatus = 1",  # submitted, incl. consolidated
		"pi.is_return = 0",  # defensive: you don't do returns today
		"pi.company = %(company)s",
		"pi.posting_date between %(from_date)s and %(to_date)s",
	]
	if filters.get("pos_profile"):
		conditions.append("pi.pos_profile = %(pos_profile)s")
	if filters.get("cashier"):
		conditions.append("pi.owner = %(cashier)s")
	return " and ".join(conditions)


# ---------------------------------------------------------------- data


def get_invoices(filters):
	return frappe.db.sql(
		f"""
		select
			pi.name, pi.pos_profile, pi.owner,
			hour(pi.posting_time) as hour,
			pi.base_net_total,
			pi.base_total_taxes_and_charges,
			{TOTAL_EXPR} as invoice_total,
			ifnull(pi.base_change_amount, 0) as base_change_amount,
			ifnull(pi.outstanding_amount, 0) as outstanding_amount
		from `tabPOS Invoice` pi
		where {get_conditions(filters)}
		""",
		filters,
		as_dict=True,
	)


def get_payments(filters):
	return frappe.db.sql(
		f"""
		select
			sip.parent, sip.mode_of_payment, sip.base_amount,
			mop.type as mop_type
		from `tabSales Invoice Payment` sip
		inner join `tabPOS Invoice` pi
			on pi.name = sip.parent and sip.parenttype = 'POS Invoice'
		left join `tabMode of Payment` mop
			on mop.name = sip.mode_of_payment
		where {get_conditions(filters)}
			and sip.base_amount != 0
		""",
		filters,
		as_dict=True,
	)


def get_item_qty(filters):
	rows = frappe.db.sql(
		f"""
		select pii.parent, sum(pii.stock_qty) as qty
		from `tabPOS Invoice Item` pii
		inner join `tabPOS Invoice` pi on pi.name = pii.parent
		where {get_conditions(filters)}
		group by pii.parent
		""",
		filters,
		as_dict=True,
	)
	return {r.parent: flt(r.qty) for r in rows}


# ---------------------------------------------------------------- rows


def mode_field(mode_of_payment):
	return "mop_" + frappe.scrub(mode_of_payment)


def build_rows(invoices, payments, item_qty, modes, currency):
	payments_by_invoice = {}
	for p in payments:
		payments_by_invoice.setdefault(p.parent, []).append(p)

	groups = {}
	for inv in invoices:
		key = (inv.pos_profile, inv.owner)
		row = groups.get(key)
		if not row:
			row = groups[key] = frappe._dict(
				pos_profile=inv.pos_profile,
				cashier=inv.owner,
				cashier_name=get_fullname(inv.owner),
				invoices=0,
				items_qty=0.0,
				net_sales=0.0,
				tax=0.0,
				total=0.0,
				change_given=0.0,
				credit=0.0,
				currency=currency,
			)
			for m in modes:
				row[mode_field(m)] = 0.0

		row.invoices += 1
		row.items_qty += flt(item_qty.get(inv.name))
		row.net_sales += flt(inv.base_net_total)
		row.tax += flt(inv.base_total_taxes_and_charges)
		row.total += flt(inv.invoice_total)
		row.credit += flt(inv.outstanding_amount)

		# The payment row holds the amount tendered; change goes back out of the cash drawer.
		change = flt(inv.base_change_amount)
		row.change_given += change
		inv_payments = payments_by_invoice.get(inv.name, [])
		cash_payment = next((p for p in inv_payments if p.mop_type == "Cash"), None)

		for p in inv_payments:
			amount = flt(p.base_amount)
			if change and p is cash_payment:
				amount -= change
			row[mode_field(p.mode_of_payment)] += amount

	for row in groups.values():
		row.avg_basket = row.total / row.invoices if row.invoices else 0
		row.items_per_basket = row.items_qty / row.invoices if row.invoices else 0

	return sorted(groups.values(), key=lambda r: (r.pos_profile or "", r.cashier_name or ""))


def get_columns(modes):
	def currency_col(label, fieldname, width=120):
		return {
			"label": label,
			"fieldname": fieldname,
			"fieldtype": "Currency",
			"options": "currency",
			"width": width,
		}

	columns = [
		{"label": _("POS Profile"), "fieldname": "pos_profile", "fieldtype": "Link", "options": "POS Profile", "width": 150},
		{"label": _("Cashier"), "fieldname": "cashier", "fieldtype": "Link", "options": "User", "width": 180},
		{"label": _("Cashier Name"), "fieldname": "cashier_name", "fieldtype": "Data", "width": 140},
		{"label": _("Invoices"), "fieldname": "invoices", "fieldtype": "Int", "width": 80},
		{"label": _("Items Sold"), "fieldname": "items_qty", "fieldtype": "Float", "width": 90},
		{"label": _("Items / Basket"), "fieldname": "items_per_basket", "fieldtype": "Float", "precision": 1, "width": 100},
		currency_col(_("Net Sales"), "net_sales"),
		currency_col(_("Tax"), "tax", 100),
		currency_col(_("Total"), "total"),
		currency_col(_("Avg Basket"), "avg_basket", 110),
	]
	for m in modes:
		columns.append(currency_col(m, mode_field(m)))
	columns += [
		currency_col(_("Change Given"), "change_given", 110),
		currency_col(_("Credit (Unpaid)"), "credit", 120),
		{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "hidden": 1},
	]
	return columns


# ---------------------------------------------------------------- chart & summary


def get_hourly_chart(invoices, currency):
	if not invoices:
		return None

	sales_by_hour = {}
	for d in invoices:
		h = int(d.hour or 0)
		sales_by_hour[h] = sales_by_hour.get(h, 0) + flt(d.invoice_total)

	hours = range(min(sales_by_hour), max(sales_by_hour) + 1)
	return {
		"data": {
			"labels": [f"{h:02d}:00" for h in hours],
			"datasets": [{"name": _("Sales"), "values": [sales_by_hour.get(h, 0) for h in hours]}],
		},
		"type": "bar",
		"fieldtype": "Currency",
		"currency": currency,
		"height": 240,
	}


def get_comparison_period(filters):
	"""Single day -> same weekday last week. Range -> the period of equal length just before it."""
	days = date_diff(filters.to_date, filters.from_date) + 1
	prev = frappe._dict(filters)
	if days == 1:
		prev.from_date = prev.to_date = add_days(filters.from_date, -7)
		label = _("same day last week")
	else:
		prev.to_date = add_days(filters.from_date, -1)
		prev.from_date = add_days(filters.from_date, -days)
		label = _("previous {0} days").format(days)
	return prev, label


def get_period_total(filters):
	result = frappe.db.sql(
		f"select sum({TOTAL_EXPR}) from `tabPOS Invoice` pi where {get_conditions(filters)}",
		filters,
	)
	return flt(result[0][0]) if result else 0


def get_report_summary(filters, invoices, item_qty, currency):
	count = len(invoices)
	net = sum(flt(d.base_net_total) for d in invoices)
	tax = sum(flt(d.base_total_taxes_and_charges) for d in invoices)
	total = sum(flt(d.invoice_total) for d in invoices)
	qty = sum(flt(item_qty.get(d.name)) for d in invoices)

	prev_filters, prev_label = get_comparison_period(filters)
	prev_total = get_period_total(prev_filters)

	summary = [
		{"value": net, "label": _("Net Sales"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": tax, "label": _("Tax Collected"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": total, "label": _("Total Sales"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": count, "label": _("Transactions"), "datatype": "Int", "indicator": "Blue"},
		{"value": total / count if count else 0, "label": _("Average Basket"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": qty / count if count else 0, "label": _("Items per Basket"), "datatype": "Float", "indicator": "Blue"},
	]

	if prev_total:
		change_pct = (total - prev_total) / prev_total * 100
		summary.append(
			{
				"value": change_pct,
				"label": _("vs {0} ({1})").format(prev_label, fmt_money(prev_total, currency=currency)),
				"datatype": "Percent",
				"indicator": "Green" if change_pct >= 0 else "Red",
			}
		)
	return summary
