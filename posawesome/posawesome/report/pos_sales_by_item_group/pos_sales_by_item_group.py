# POS Sales by Item Group
# Script Report for ERPNext v15 + POS Awesome (POS Invoice based)
#
# Rows: one per Item Group (or per Item, using the "Group By" filter)
# Measures: qty sold, baskets, net sales (excl. tax), % of total shop sales,
#           previous-period sales and % change
# Chart: top 10 by net sales

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, getdate, today


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	by_item = filters.group_by == "Item"

	current = get_sales(filters, by_item)
	prev_filters, prev_label = get_comparison_period(filters)
	previous = get_sales(prev_filters, by_item)
	overall_total = get_overall_total(filters)

	data = build_rows(current, previous, overall_total, currency)
	columns = get_columns(by_item, prev_label)
	chart = get_chart(data, by_item, currency)
	summary = get_report_summary(filters, data, overall_total, prev_label, currency)

	return columns, data, None, chart, summary


# ---------------------------------------------------------------- filters


def validate_filters(filters):
	if not filters.company:
		frappe.throw(_("Please select a Company"))

	filters.from_date = getdate(filters.from_date or today())
	filters.to_date = getdate(filters.to_date or filters.from_date)
	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date"))

	if filters.group_by not in ("Item Group", "Item"):
		filters.group_by = "Item Group"

	# Item Group is a tree: selecting a group also includes all its sub-groups
	if filters.get("item_group"):
		bounds = frappe.db.get_value("Item Group", filters.item_group, ["lft", "rgt"], as_dict=True)
		if not bounds:
			frappe.throw(_("Item Group {0} not found").format(filters.item_group))
		filters.ig_lft = bounds.lft
		filters.ig_rgt = bounds.rgt


def get_conditions(filters, include_item_group=True):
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
	if include_item_group and filters.get("item_group"):
		conditions.append(
			"""pii.item_group in (
				select ig_f.name from `tabItem Group` ig_f
				where ig_f.lft >= %(ig_lft)s and ig_f.rgt <= %(ig_rgt)s
			)"""
		)
	return " and ".join(conditions)


def get_comparison_period(filters):
	"""Single day -> same weekday last week. Range -> the period of equal length just before it."""
	days = date_diff(filters.to_date, filters.from_date) + 1
	prev = frappe._dict(filters)
	if days == 1:
		prev.from_date = prev.to_date = add_days(filters.from_date, -7)
		label = _("Same Day Last Week")
	else:
		prev.to_date = add_days(filters.from_date, -1)
		prev.from_date = add_days(filters.from_date, -days)
		label = _("Previous {0} Days").format(days)
	return prev, label


# ---------------------------------------------------------------- data


def get_sales(filters, by_item):
	if by_item:
		select = """
			pii.item_code as row_key,
			pii.item_code,
			max(pii.item_name) as item_name,
			max(pii.item_group) as item_group,
			max(pii.stock_uom) as stock_uom,
		"""
		join = ""
		group_by = "pii.item_code"
	else:
		select = """
			pii.item_group as row_key,
			pii.item_group,
			max(ig.parent_item_group) as parent_item_group,
			count(distinct pii.item_code) as items_sold,
		"""
		join = "left join `tabItem Group` ig on ig.name = pii.item_group"
		group_by = "pii.item_group"

	return frappe.db.sql(
		f"""
		select
			{select}
			sum(pii.stock_qty) as qty,
			sum(pii.base_net_amount) as net_sales,
			count(distinct pi.name) as baskets
		from `tabPOS Invoice Item` pii
		inner join `tabPOS Invoice` pi on pi.name = pii.parent
		{join}
		where {get_conditions(filters)}
		group by {group_by}
		""",
		filters,
		as_dict=True,
	)


def get_overall_total(filters):
	"""Total shop net sales for the period, ignoring the Item Group filter (the base for % of total)."""
	result = frappe.db.sql(
		f"""
		select sum(pii.base_net_amount)
		from `tabPOS Invoice Item` pii
		inner join `tabPOS Invoice` pi on pi.name = pii.parent
		where {get_conditions(filters, include_item_group=False)}
		""",
		filters,
	)
	return flt(result[0][0]) if result else 0


# ---------------------------------------------------------------- rows


def build_rows(current, previous, overall_total, currency):
	prev_map = {r.row_key: r for r in previous}
	rows = []
	seen = set()

	for r in current:
		seen.add(r.row_key)
		rows.append(make_row(r, flt(r.net_sales), prev_map.get(r.row_key), overall_total, currency))

	# Groups/items that sold in the previous period but not at all in this one
	for key, p in prev_map.items():
		if key in seen:
			continue
		empty = frappe._dict(p)
		empty.qty = 0
		empty.baskets = 0
		empty.items_sold = 0
		rows.append(make_row(empty, 0, p, overall_total, currency))

	rows.sort(key=lambda d: (-flt(d.net_sales), -flt(d.prev_net_sales)))
	return rows


def make_row(r, net_sales, prev, overall_total, currency):
	row = frappe._dict(r)
	row.pop("row_key", None)
	row.net_sales = net_sales
	row.qty = flt(r.qty)
	row.avg_price = net_sales / row.qty if row.qty else 0
	row.pct_of_total = net_sales / overall_total * 100 if overall_total else 0
	row.prev_net_sales = flt(prev.net_sales) if prev else 0
	row.change_pct = (
		(net_sales - row.prev_net_sales) / row.prev_net_sales * 100 if row.prev_net_sales else None
	)
	row.currency = currency
	return row


def get_columns(by_item, prev_label):
	def currency_col(label, fieldname, width=130):
		return {
			"label": label,
			"fieldname": fieldname,
			"fieldtype": "Currency",
			"options": "currency",
			"width": width,
		}

	if by_item:
		columns = [
			{"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 150},
			{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 200},
			{"label": _("Item Group"), "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 140},
			{"label": _("UOM"), "fieldname": "stock_uom", "fieldtype": "Link", "options": "UOM", "width": 70},
		]
	else:
		columns = [
			{"label": _("Item Group"), "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 170},
			{"label": _("Parent Group"), "fieldname": "parent_item_group", "fieldtype": "Link", "options": "Item Group", "width": 150},
			{"label": _("Items Sold"), "fieldname": "items_sold", "fieldtype": "Int", "width": 90},
		]

	columns += [
		{"label": _("Qty Sold"), "fieldname": "qty", "fieldtype": "Float", "width": 100},
		{"label": _("Baskets"), "fieldname": "baskets", "fieldtype": "Int", "width": 80},
		currency_col(_("Net Sales"), "net_sales"),
	]
	if by_item:
		columns.append(currency_col(_("Avg Price"), "avg_price", 110))
	columns += [
		{"label": _("% of Total Sales"), "fieldname": "pct_of_total", "fieldtype": "Percent", "width": 120},
		currency_col(prev_label, "prev_net_sales", 150),
		{"label": _("Change %"), "fieldname": "change_pct", "fieldtype": "Percent", "width": 100},
		{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "hidden": 1},
	]
	return columns


# ---------------------------------------------------------------- chart & summary


def get_chart(data, by_item, currency):
	top = [d for d in data if flt(d.net_sales) > 0][:10]
	if not top:
		return None

	label_field = "item_name" if by_item else "item_group"
	return {
		"data": {
			"labels": [(d.get(label_field) or d.get("item_code") or "")[:25] for d in top],
			"datasets": [{"name": _("Net Sales"), "values": [flt(d.net_sales) for d in top]}],
		},
		"type": "bar",
		"fieldtype": "Currency",
		"currency": currency,
		"height": 260,
	}


def get_report_summary(filters, data, overall_total, prev_label, currency):
	net = sum(flt(d.net_sales) for d in data)
	prev = sum(flt(d.prev_net_sales) for d in data)
	qty = sum(flt(d.qty) for d in data)
	sold = len([d for d in data if flt(d.net_sales) > 0])
	what = _("Items Sold") if filters.group_by == "Item" else _("Item Groups Sold")

	summary = [
		{"value": net, "label": _("Net Sales (excl. tax)"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": qty, "label": _("Qty Sold"), "datatype": "Float", "indicator": "Blue"},
		{"value": sold, "label": what, "datatype": "Int", "indicator": "Blue"},
	]

	if filters.get("item_group"):
		summary.append(
			{
				"value": net / overall_total * 100 if overall_total else 0,
				"label": _("Share of Total Shop Sales"),
				"datatype": "Percent",
				"indicator": "Blue",
			}
		)

	if prev:
		change = (net - prev) / prev * 100
		summary.append(
			{
				"value": change,
				"label": _("vs {0}").format(prev_label),
				"datatype": "Percent",
				"indicator": "Green" if change >= 0 else "Red",
			}
		)
	return summary
