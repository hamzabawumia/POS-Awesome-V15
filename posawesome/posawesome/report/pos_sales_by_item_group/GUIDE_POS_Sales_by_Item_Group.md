# POS Sales by Item Group: Installation Guide

App: POS Awesome (your fork `hamzabawumia/POS-Awesome-V15`, branch `develop`)
Frappe / ERPNext: v15
Module: **POSAwesome**
Report name: **POS Sales by Item Group**

---

## 1. Summary of changes

| Type | Count | Details |
|---|---|---|
| New files | 4 (+1 shared) | The new script report (see section 2) |
| Edited existing files | **0** | None of your code was touched, including the Daily POS Sales Summary |
| Deleted files | **0** | Nothing removed |
| DocType changes | **0** | No fields added to or changed on any DocType |
| New DocTypes | **0** | None. A *Report* is a record, not a DocType |
| hooks.py changes | **0** | Not needed |

The report only **reads** from `POS Invoice`, `POS Invoice Item` and `Item Group`. It never writes,
so your POS screen, invoicing and closing are unaffected.

---

## 2. Files to copy (folder `1_NEW_FILES_copy_as_is/`)

Copy each file to the **same path** inside your app (`apps/posawesome/`):

| # | Path inside your app | Purpose |
|---|---|---|
| 1 | `posawesome/posawesome/report/__init__.py` | Empty file. **Already there if you installed the Daily POS Sales Summary.** If so, skip it (or overwrite, since it's empty either way) |
| 2 | `posawesome/posawesome/report/pos_sales_by_item_group/__init__.py` | Empty file. Makes the report folder a Python package |
| 3 | `posawesome/posawesome/report/pos_sales_by_item_group/pos_sales_by_item_group.json` | The Report record. `bench migrate` reads this and creates the report |
| 4 | `posawesome/posawesome/report/pos_sales_by_item_group/pos_sales_by_item_group.py` | Server logic (283 lines) |
| 5 | `posawesome/posawesome/report/pos_sales_by_item_group/pos_sales_by_item_group.js` | Filters and the red/green colouring of Change % (68 lines) |

Resulting structure:

```
apps/posawesome/posawesome/posawesome/report/
├── __init__.py
├── daily_pos_sales_summary/          (from the previous package, unchanged)
└── pos_sales_by_item_group/          ← NEW
    ├── __init__.py
    ├── pos_sales_by_item_group.js
    ├── pos_sales_by_item_group.json
    └── pos_sales_by_item_group.py
```

---

## 3. Installation: choose ONE option

### Option A: Copy the files, then migrate (simplest)

1. Copy the files as shown in section 2.
2. Run:
   ```bash
   cd ~/frappe-bench
   bench --site yoursite.local migrate
   bench --site yoursite.local clear-cache
   ```
3. Hard-refresh the browser (Ctrl+Shift+R).
4. Open `/app/query-report/POS Sales by Item Group`.

### Option B: Create the report in the Desk UI, then paste code

1. Developer mode must be on (`bench --site yoursite.local set-config developer_mode 1`).
2. Go to **`/app/report/new`** and fill in:

   | Field | Value |
   |---|---|
   | Report Name | `POS Sales by Item Group` (exact spelling, because the JS file uses this name) |
   | Ref DocType | `POS Invoice` |
   | Report Type | `Script Report` |
   | Is Standard | `Yes` |
   | Module | `POSAwesome` |

3. **Roles** table: `System Manager`, `Sales Manager`, `Accounts Manager` (adjust to suit).
4. **Save**. Frappe creates `posawesome/posawesome/report/pos_sales_by_item_group/` with placeholder files.
5. Replace the contents of the generated `.py` with file #4 and the `.js` with file #5.
   Ignore file #3, because the UI made its own `.json`.
6. `bench --site yoursite.local clear-cache`, hard-refresh, and open the report.

> Use one option, not both.

### Then commit to your repo

```bash
cd ~/frappe-bench/apps/posawesome
git checkout develop
git add posawesome/posawesome/report/pos_sales_by_item_group posawesome/posawesome/report/__init__.py
git commit -m "Add POS Sales by Item Group script report"
git push origin develop
```

---

## 4. What the report does

### Filters

| Filter | Required | Default | Notes |
|---|---|---|---|
| Company | Yes | Your default company | |
| From Date / To Date | Yes | Today | Both inclusive, on `posting_date` |
| POS Profile | No | All | Only profiles of the selected company |
| Cashier | No | All | The invoice `owner` (user logged into POS Awesome) |
| Item Group | No | All | **Includes all sub-groups.** Picking "Beverages" also brings in "Soft Drinks", "Juices", etc. |
| Group By | Yes | Item Group | `Item Group` = one row per group. `Item` = one row per item |

### Columns

**Group By = Item Group:**
Item Group · Parent Group · Items Sold (distinct items) · Qty Sold · Baskets · Net Sales ·
% of Total Sales · Previous-period Sales · Change %

**Group By = Item:**
Item · Item Name · Item Group · UOM · Qty Sold · Baskets · Net Sales · Avg Price ·
% of Total Sales · Previous-period Sales · Change %

- **Baskets** is the number of invoices that included that group/item.
- **Net Sales** is excluding tax, after any invoice-level discount (`base_net_amount`).
- **% of Total Sales** is the share of **all** shop sales in the period, even when you filter by Item Group.
  So "Bakery = 12%" always means 12% of the whole shop.
- **Previous period**: one day selected → same weekday last week. A range → the same number of days
  immediately before it. The column header tells you which.
- **Change %** is green for growth and red for decline. Blank means nothing sold in the previous period.
- Groups or items that **sold last period but nothing this period** still appear, with 0 sales and
  −100%, so you can spot what has stopped selling.
- Rows are sorted by Net Sales, highest first.

### Summary cards
Net Sales · Qty Sold · Item Groups (or Items) Sold · Share of Total Shop Sales (only when an Item Group
filter is set) · % change vs previous period.

### Chart
Top 10 groups (or items) by Net Sales.

### Data rules
- Only **submitted** POS Invoices (`docstatus = 1`), including consolidated ones. Reads POS Invoice only,
  so there's no double counting with Sales Invoice.
- Returns excluded (`is_return = 0`) as a safeguard.
- Item group is taken **as recorded on the invoice line at the time of sale**. If you later move an item
  to a different group, past sales stay under the old group.
- Qty is in **stock UOM**. In Item Group view the qty adds up across items, so if a group mixes units
  (e.g. pieces and kg) treat the group qty as a rough figure and use Net Sales for comparison.
- No gross profit yet. That needs cost data; see section 7.

---

## 5. Code map: `pos_sales_by_item_group.py`

| Starts at line | Function | What it does |
|---|---|---|
| 14 | `execute()` | Entry point. Gets current and previous-period sales, builds columns, rows, chart, cards |
| 36 | `validate_filters()` | Requires Company. Defaults dates. Checks From ≤ To. Defaults Group By. Looks up the Item Group's tree range (line 53) |
| 57 | `get_conditions()` | Shared WHERE clause. The Item Group sub-group condition is at lines 68–74 |
| 78 | `get_comparison_period()` | Works out the last-week / previous-period dates |
| 95 | `get_sales()` | The main query: qty (line 120), net sales (line 121), baskets, grouped by item group or item |
| 134 | `get_overall_total()` | Total shop sales ignoring the Item Group filter (line 141), used for % of Total |
| 151 | `build_rows()` | Matches current to previous period. Adds rows that only sold last period (line 160). Sorts |
| 174 | `make_row()` | Calculates Avg Price, % of Total, Change % for one row |
| 189 | `get_columns()` | Column sets for the two Group By modes |
| 232 | `get_chart()` | Top 10 bar chart |
| 250 | `get_report_summary()` | Summary cards |

**`pos_sales_by_item_group.js`:** filters at lines 4–57 (Item Group filter at line 43, Group By at
line 50). Change % colouring at lines 59–67.

---

## 6. Checks performed

- Compared against your `develop` branch: **only new files added, 0 modified, 0 deleted**.
  The Daily POS Sales Summary files are untouched.
- The Python file compiles. JS passes `node --check`. JSON is valid.
- All 11 functions listed in section 5 are present.
- Ran the row, percentage, comparison, chart and summary logic with sample data:
  - 500 of 1,000 total sales → 50%
  - previous 400 → now 300 → −25%
  - a group that sold only last week shows as 0 and −100%
  - a 30-day range is labelled "Previous 30 Days"
- **Not yet run against a live ERPNext database.** If you get an error, send me the error text from
  the browser or the `bench start` terminal.

---

## 7. Possible next steps

- **Gross profit by item group:** POS Invoices don't post stock or cost until they're consolidated
  at closing. The cost lives on the consolidated **Sales Invoice** (`incoming_rate`). A GP report would
  read the consolidated Sales Invoices for closed days. This can be a separate report.
- **Brand filter / Group by Brand**, if you use Brands.

---

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Report not found after migrate | Check the paths in section 2 and that both `__init__.py` files exist |
| Blank page / no filters | Name doesn't exactly match `POS Sales by Item Group`, or old JS is cached. Hard-refresh |
| "Not permitted" | Your user lacks a role in the Report's Roles table |
| Item Group filter shows nothing | No submitted POS sales in that group or its sub-groups for those dates |
| Group qty looks odd | Items in that group use different stock UOMs. See section 4, Data rules |
