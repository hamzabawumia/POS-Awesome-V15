# Daily POS Sales Summary: Installation Guide

App: POS Awesome (your fork `hamzabawumia/POS-Awesome-V15`, branch `develop`)
Frappe / ERPNext: v15
Module: **POSAwesome** (your app's existing module, from `posawesome/modules.txt`)

---

## 1. Summary of changes

| Type | Count | Details |
|---|---|---|
| New files | 5 | The new script report (see section 2) |
| Edited existing files | **0** | None of your code was touched |
| Deleted files | **0** | Nothing removed |
| DocType changes | **0** | No fields added to or changed on any DocType |
| New DocTypes | **0** | None. A *Report* is a record, not a DocType |
| hooks.py changes | **0** | Not needed. Frappe finds reports by folder |

Your existing workflows (POS screen, invoicing, closing, API) are unaffected. The report only **reads**
from `POS Invoice`, `POS Invoice Item`, `Sales Invoice Payment` and `Mode of Payment`. It never writes.

---

## 2. Files to copy (folder `1_NEW_FILES_copy_as_is/`)

Copy each file to the **same path** inside your app (`apps/posawesome/`):

| # | Path inside your app | Purpose |
|---|---|---|
| 1 | `posawesome/posawesome/report/__init__.py` | Empty file. Makes `report/` a Python package. The `report/` folder did **not** exist in your app before |
| 2 | `posawesome/posawesome/report/daily_pos_sales_summary/__init__.py` | Empty file. Makes the report folder a Python package |
| 3 | `posawesome/posawesome/report/daily_pos_sales_summary/daily_pos_sales_summary.json` | The Report record definition. `bench migrate` reads this and creates the report in the database |
| 4 | `posawesome/posawesome/report/daily_pos_sales_summary/daily_pos_sales_summary.py` | Server logic: queries, totals, chart, summary cards (287 lines) |
| 5 | `posawesome/posawesome/report/daily_pos_sales_summary/daily_pos_sales_summary.js` | Filters shown at the top of the report (43 lines) |

Resulting structure:

```
apps/posawesome/posawesome/posawesome/
├── api/                      (existing, unchanged)
├── doctype/                  (existing, unchanged)
├── overrides/                (existing, unchanged)
├── page/                     (existing, unchanged)
├── workspace/                (existing, unchanged)
└── report/                   ← NEW
    ├── __init__.py
    └── daily_pos_sales_summary/
        ├── __init__.py
        ├── daily_pos_sales_summary.js
        ├── daily_pos_sales_summary.json
        └── daily_pos_sales_summary.py
```

---

## 3. Installation: choose ONE option

### Option A: Copy the files, then migrate (simplest)

1. Copy the 5 files as shown in section 2.
2. Run:
   ```bash
   cd ~/frappe-bench
   bench --site yoursite.local migrate
   bench --site yoursite.local clear-cache
   ```
3. Hard-refresh the browser (Ctrl+Shift+R).
4. Open `/app/query-report/Daily POS Sales Summary`.

### Option B: Create the report in the Desk UI, then paste code

Use this if you prefer the UI. Frappe generates the folder and the `.json` for you.

1. Make sure developer mode is on:
   ```bash
   bench --site yoursite.local set-config developer_mode 1
   bench --site yoursite.local clear-cache
   ```
2. In Desk go to **`/app/report/new`** and fill in:

   | Field | Value |
   |---|---|
   | Report Name | `Daily POS Sales Summary` (exact spelling, because the JS file uses this name) |
   | Ref DocType | `POS Invoice` |
   | Report Type | `Script Report` |
   | Is Standard | `Yes` |
   | Module | `POSAwesome` |

3. In the **Roles** table add: `System Manager`, `Sales Manager`, `Accounts Manager`
   (add or remove roles to suit you, e.g. a "Shop Manager" role if you have one).
4. **Save**. Frappe creates `posawesome/posawesome/report/daily_pos_sales_summary/` with
   placeholder `.py` and `.js` files and the `.json`.
5. Open the generated `daily_pos_sales_summary.py`, delete its placeholder contents and paste in
   the contents of file #4. Do the same for the `.js` with file #5.
   (Ignore file #3, the `.json`. The UI already created your own.)
6. `bench --site yoursite.local clear-cache`, hard-refresh, and open the report.

> **Don't do both options.** If you already created this report earlier under a different
> module, delete that Report record (`/app/report/Daily POS Sales Summary` → ⋯ → Delete) before
> running Option A, or you'll get a conflict.

### Then commit to your repo

```bash
cd ~/frappe-bench/apps/posawesome
git checkout develop
git add posawesome/posawesome/report
git commit -m "Add Daily POS Sales Summary script report"
git push origin develop
```

---

## 4. What the report does

**Filters:** Company (required), From Date, To Date (both default to today), POS Profile, Cashier.

**Summary cards (top):** Net Sales · Tax Collected · Total Sales · Transactions · Average Basket ·
Items per Basket · % change vs comparison period.
- One day selected → compared with the **same weekday last week**.
- A range selected → compared with the **same number of days immediately before** it.

**Chart:** Sales by hour of day (for staffing).

**Table:** one row per POS Profile + Cashier:
Invoices, Items Sold, Items/Basket, Net Sales, Tax, Total, Avg Basket, **one column per Mode of
Payment** (cash shown net of change), Change Given, Credit (Unpaid).

**Data rules:**
- Only **submitted** POS Invoices (`docstatus = 1`), including ones already consolidated at closing.
- Reads **POS Invoice only**, never Sales Invoice, so consolidated sales are never double counted.
- Returns are excluded (`is_return = 0`). You don't use returns today, so this is a safeguard.
- "Total" uses the rounded total when rounding is on, otherwise the grand total.
- Cashier = the invoice's `owner` (the user logged into POS Awesome).
- Change is subtracted from the payment row whose **Mode of Payment → Type = Cash**.
  Make sure your cash mode of payment has Type set to *Cash*.

---

## 5. Code map: `daily_pos_sales_summary.py` (line numbers)

| Lines | Function | What it does |
|---|---|---|
| 13–15 | `TOTAL_EXPR` | SQL expression: rounded total if used, otherwise grand total |
| 18–33 | `execute()` | Entry point Frappe calls. Returns columns, data, chart, summary |
| 39–47 | `validate_filters()` | Requires Company. Defaults dates to today. Checks From ≤ To |
| 50–61 | `get_conditions()` | Shared WHERE clause (submitted, not return, company, dates, profile, cashier) |
| 67–83 | `get_invoices()` | Invoice-level totals + hour of sale |
| 86–102 | `get_payments()` | Payment rows per invoice with mode of payment type |
| 105–120 | `get_item_qty()` | Total stock qty sold per invoice |
| 123–124 | `mode_field()` | Turns "Mobile Money" into a column fieldname `mop_mobile_money` |
| 127–176 | `build_rows()` | Groups by POS Profile + Cashier. Nets change off cash |
| 179–211 | `get_columns()` | Column definitions, incl. one column per mode of payment |
| 214–233 | `get_hourly_chart()` | Bar chart of sales per hour |
| 236–247 | `get_comparison_period()` | Works out last-week / previous-period dates |
| 250–255 | `get_period_total()` | Total sales for the comparison period |
| 258–287 | `get_report_summary()` | The summary cards |

`daily_pos_sales_summary.js` (lines 3–43): defines the 5 filters. POS Profile is limited to
the selected Company.

---

## 6. Checks performed

- Compared against your `develop` branch: **5 added, 0 modified, 0 deleted**.
- `report/` folder did not previously exist, so there's no collision with anything of yours.
- Python file compiles (`py_compile`). JS passes `node --check`. JSON is valid.
- All 13 functions plus `TOTAL_EXPR` listed in section 5 are present.
- Not yet run against a live ERPNext database. If you get an error when opening the report,
  copy the error text (shown in the browser, or in the `bench start` terminal) and send it to me.

---

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Report not found after migrate | Files not at the exact path, or `__init__.py` files missing. Check section 2 |
| Blank page / no filters | Report name doesn't exactly match `Daily POS Sales Summary`, or old JS is cached. Hard-refresh |
| "Not permitted" | Your user lacks the roles in the Report's Roles table. Add a role in `/app/report/Daily POS Sales Summary` |
| Cash column too high | Your cash Mode of Payment's Type isn't set to *Cash*, so change wasn't subtracted |
| No data | Check Company/date filters. Only submitted POS Invoices are counted |
