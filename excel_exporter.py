"""
excel_exporter.py — ئەکسپۆرتی Excel بۆ هەموو بەشەکانی سیستەم
==============================================================
سیستەمی کارگەی ئاوی بوتڵکراو

تایبەتمەندییەکان:
  • هەر بەش فایلی Excel-ی تایبەت بە خۆی هەیە
  • فایلی تەواو (All-in-One) لەگەڵ شیتی جیاواز
  • ستایلی جوان: سەرستون رەنگین، کۆی ئاخر، Auto-Filter
  • ژمارەکان بە فاریزە، بەرواری دروست
  • RTL بۆ کوردی
"""

from __future__ import annotations
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, numbers
)
from openpyxl.utils import get_column_letter

from database import fetch_all, fetch_one, to_decimal, get_system_meta

EXPORTS_DIR = Path(__file__).parent / "exports"
EXPORTS_DIR.mkdir(exist_ok=True)

MONTHS_KU = [
    "کانوونی دووەم","شوبات","ئازار","نیسان","ئایار","حوزەیران",
    "تەممووز","ئاب","ئەیلوول","تشرینی یەکەم","تشرینی دووەم","کانوونی یەکەم"
]

# ── رەنگەکان ─────────────────────────────────────────────
COLORS = {
    "primary":   "0F3460",
    "accent":    "533483",
    "teal":      "0D7377",
    "green":     "1E8449",
    "red":       "C0392B",
    "orange":    "E67E22",
    "purple":    "6C3483",
    "gold":      "B7950B",
    "white":     "FFFFFF",
    "light_row": "EBF5FB",
    "dark_row":  "D6EAF8",
    "total_bg":  "D5F5E3",
    "warning":   "FADBD8",
}

# ── یارمەتیدەرەکانی ستایل ────────────────────────────────

def _fill(hex_color: str) -> PatternFill:
    return PatternFill("solid", fgColor=hex_color)

def _font(bold=False, size=11, color="000000", italic=False) -> Font:
    return Font(bold=bold, size=size, color=color, italic=italic, name="Calibri")

def _align(horizontal="right", vertical="center", wrap=False) -> Alignment:
    return Alignment(horizontal=horizontal, vertical=vertical,
                     wrap_text=wrap, readingOrder=2)  # RTL

def _border_thin() -> Border:
    s = Side(style="thin", color="CCCCCC")
    return Border(left=s, right=s, top=s, bottom=s)

def _border_medium() -> Border:
    s = Side(style="medium", color="999999")
    return Border(left=s, right=s, top=s, bottom=s)

def _style_header_row(ws, row: int, cols: int, bg: str = "primary"):
    """ستایلی سەرستون."""
    for col in range(1, cols + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill    = _fill(COLORS[bg])
        cell.font    = _font(bold=True, color="FFFFFF", size=11)
        cell.alignment = _align("center")
        cell.border  = _border_thin()

def _style_data_row(ws, row: int, cols: int, idx: int = 0,
                    amount_cols: list = None):
    """ستایلی ڕیزی داتا — تاکدووک."""
    bg = COLORS["light_row"] if idx % 2 == 0 else COLORS["dark_row"]
    for col in range(1, cols + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill      = _fill(bg)
        cell.font      = _font(size=10)
        cell.alignment = _align("right")
        cell.border    = _border_thin()
        if amount_cols and col in amount_cols:
            cell.number_format = '#,##0'
            cell.alignment     = _align("left")

def _style_total_row(ws, row: int, cols: int, amount_cols: list = None):
    """ستایلی ڕیزی کۆ."""
    for col in range(1, cols + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill      = _fill(COLORS["total_bg"])
        cell.font      = _font(bold=True, size=11, color="1E8449")
        cell.alignment = _align("right")
        cell.border    = _border_medium()
        if amount_cols and col in amount_cols:
            cell.number_format = '#,##0'
            cell.alignment     = _align("left")

def _add_title(ws, title: str, subtitle: str, cols: int, bg: str = "primary"):
    """ناوی شیت لە سەرەوە."""
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=cols)
    c1 = ws.cell(1, 1, title)
    c1.fill = _fill(COLORS[bg])
    c1.font = _font(bold=True, size=14, color="FFFFFF")
    c1.alignment = _align("center")

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=cols)
    c2 = ws.cell(2, 1, subtitle)
    c2.fill = _fill(COLORS["accent"])
    c2.font = _font(size=10, color="FFFFFF", italic=True)
    c2.alignment = _align("center")
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 20

def _auto_width(ws, min_w=12, max_w=40):
    """پانی ستونەکان خودکار دیاری دەکات."""
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            try:
                val = str(cell.value or "")
                max_len = max(max_len, len(val))
            except Exception:
                pass
        ws.column_dimensions[col_letter].width = max(min_w, min(max_w, max_len + 4))

def _freeze(ws, row=4, col=1):
    ws.freeze_panes = ws.cell(row=row, column=col)

def _add_auto_filter(ws, row: int, cols: int):
    ws.auto_filter.ref = f"A{row}:{get_column_letter(cols)}{row}"

def _set_rtl(ws):
    ws.sheet_view.rightToLeft = True


# ══════════════════════════════════════════════════════════
# شیتی وەکیلەکان
# ══════════════════════════════════════════════════════════

def _sheet_agents(wb: Workbook, factory: str):
    ws = wb.create_sheet("وەکیلەکان")
    _set_rtl(ws)
    now = datetime.now().strftime("%Y-%m-%d")
    COLS = 7
    _add_title(ws, f"لیستی وەکیلەکان — {factory}", f"بەروار: {now}", COLS, "teal")

    headers = ["#", "ناوی وەکیل", "تەلەفۆن", "ناونیشان",
               "کۆی فرۆشتن", "کۆی پارەدان", "باڵانس (د.ع)"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "teal")
    _add_auto_filter(ws, 3, COLS)
    _freeze(ws, row=4)

    rows = fetch_all("""
        SELECT a.id, a.name, a.phone, a.address, a.balance,
               COALESCE(SUM(CASE WHEN al.txn_type='SALE'   THEN al.amount ELSE 0 END),0) AS total_sales,
               COALESCE(SUM(CASE WHEN al.txn_type='CREDIT' THEN al.amount ELSE 0 END),0) AS total_paid
        FROM agents a
        LEFT JOIN agent_ledger al ON al.agent_id=a.id
        WHERE a.is_active=1
        GROUP BY a.id
        ORDER BY a.name
    """)

    total_sales = Decimal("0"); total_paid = Decimal("0"); total_bal = Decimal("0")
    AMOUNT_COLS = [5, 6, 7]

    for idx, r in enumerate(rows):
        row_n = idx + 4
        sales = to_decimal(r["total_sales"])
        paid  = to_decimal(r["total_paid"])
        bal   = to_decimal(r["balance"])
        total_sales += sales; total_paid += paid; total_bal += bal

        ws.cell(row_n, 1, idx + 1)
        ws.cell(row_n, 2, r["name"])
        ws.cell(row_n, 3, r["phone"] or "—")
        ws.cell(row_n, 4, r["address"] or "—")
        ws.cell(row_n, 5, float(sales))
        ws.cell(row_n, 6, float(paid))
        ws.cell(row_n, 7, float(bal))
        _style_data_row(ws, row_n, COLS, idx, AMOUNT_COLS)

        # باڵانسی نەرێنی سووری
        if bal < 0:
            ws.cell(row_n, 7).font = _font(bold=True, color=COLORS["red"])
        elif bal > 0:
            ws.cell(row_n, 7).font = _font(bold=True, color=COLORS["green"])

    # ڕیزی کۆ
    tot_row = len(rows) + 4
    ws.cell(tot_row, 1, "کۆ")
    ws.cell(tot_row, 2, f"{len(rows)} وەکیل")
    ws.cell(tot_row, 5, float(total_sales))
    ws.cell(tot_row, 6, float(total_paid))
    ws.cell(tot_row, 7, float(total_bal))
    _style_total_row(ws, tot_row, COLS, AMOUNT_COLS)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# شیتی مامەڵەکانی وەکیلەکان
# ══════════════════════════════════════════════════════════

def _sheet_agent_ledger(wb: Workbook):
    ws = wb.create_sheet("لێجەری وەکیلەکان")
    _set_rtl(ws)
    COLS = 7
    _add_title(ws, "مێژووی هەموو مامەڵەکانی وەکیلەکان",
               f"بەروار: {datetime.now().strftime('%Y-%m-%d')}", COLS, "teal")

    headers = ["#", "ناوی وەکیل", "بەروار", "جۆری مامەڵە", "مەبەڵەغ", "باڵانس دوا", "وەسف"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "teal")
    _add_auto_filter(ws, 3, COLS)
    _freeze(ws, 4)

    TXN_LABELS = {"SALE":"فرۆشتن","CREDIT":"پارەی دراو","DEBIT":"گەڕانەوە","ADJUSTMENT":"چاکسازی"}
    rows = fetch_all("""
        SELECT al.*, a.name AS agent_name
        FROM agent_ledger al
        JOIN agents a ON a.id=al.agent_id
        ORDER BY al.txn_date DESC, al.created_at DESC
        LIMIT 2000
    """)
    AMOUNT_COLS = [5, 6]
    for idx, r in enumerate(rows):
        row_n = idx + 4
        ws.cell(row_n, 1, idx + 1)
        ws.cell(row_n, 2, r["agent_name"])
        ws.cell(row_n, 3, r["txn_date"])
        ws.cell(row_n, 4, TXN_LABELS.get(r["txn_type"], r["txn_type"]))
        ws.cell(row_n, 5, float(to_decimal(r["amount"])))
        ws.cell(row_n, 6, float(to_decimal(r["balance_after"])))
        ws.cell(row_n, 7, r["description"])
        _style_data_row(ws, row_n, COLS, idx, AMOUNT_COLS)

        color = {"SALE": COLORS["orange"], "CREDIT": COLORS["green"],
                 "DEBIT": COLORS["red"], "ADJUSTMENT": COLORS["purple"]}.get(r["txn_type"])
        if color:
            ws.cell(row_n, 4).font = _font(bold=True, color=color)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# شیتی کارمەندەکان
# ══════════════════════════════════════════════════════════

def _sheet_employees(wb: Workbook, factory: str):
    ws = wb.create_sheet("کارمەندەکان")
    _set_rtl(ws)
    COLS = 6
    _add_title(ws, f"لیستی کارمەندەکان — {factory}",
               f"بەروار: {datetime.now().strftime('%Y-%m-%d')}", COLS, "accent")

    headers = ["#", "ناوی کارمەند", "پۆست", "تەلەفۆن",
               "مووچەی مانگانە (د.ع)", "بەرواری کارەکەی"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "accent")
    _add_auto_filter(ws, 3, COLS)
    _freeze(ws, 4)

    rows = fetch_all("SELECT * FROM employees WHERE is_active=1 ORDER BY name")
    total_sal = Decimal("0")
    AMOUNT_COLS = [5]

    for idx, r in enumerate(rows):
        row_n = idx + 4
        sal = to_decimal(r["base_salary"])
        total_sal += sal
        ws.cell(row_n, 1, idx + 1)
        ws.cell(row_n, 2, r["name"])
        ws.cell(row_n, 3, r["role"] or "کارمەند")
        ws.cell(row_n, 4, r["phone"] or "—")
        ws.cell(row_n, 5, float(sal))
        ws.cell(row_n, 6, r["joined_date"] or "—")
        _style_data_row(ws, row_n, COLS, idx, AMOUNT_COLS)

    tot_row = len(rows) + 4
    ws.cell(tot_row, 1, "کۆ")
    ws.cell(tot_row, 2, f"{len(rows)} کارمەند")
    ws.cell(tot_row, 5, float(total_sal))
    _style_total_row(ws, tot_row, COLS, AMOUNT_COLS)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# شیتی مێژووی مووچەدان
# ══════════════════════════════════════════════════════════

def _sheet_payroll(wb: Workbook):
    ws = wb.create_sheet("مێژووی مووچەدان")
    _set_rtl(ws)
    COLS = 5
    _add_title(ws, "مێژووی خولەکانی مووچەدان",
               f"بەروار: {datetime.now().strftime('%Y-%m-%d')}", COLS, "accent")

    headers = ["مانگ", "ژمارەی کارمەند", "کۆی مووچە (د.ع)", "کات", "حاڵەت"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "accent")
    _freeze(ws, 4)

    rows = fetch_all("SELECT * FROM payroll_cycles ORDER BY cycle_month DESC")
    total = Decimal("0")
    AMOUNT_COLS = [3]

    def month_label(cm):
        try:
            y, m = cm.split("-")
            return f"{MONTHS_KU[int(m)-1]}  {y}"
        except Exception:
            return cm

    for idx, r in enumerate(rows):
        row_n = idx + 4
        sal = to_decimal(r["total_salaries"])
        total += sal
        ws.cell(row_n, 1, month_label(r["cycle_month"]))
        ws.cell(row_n, 2, r["employee_count"])
        ws.cell(row_n, 3, float(sal))
        ws.cell(row_n, 4, r["executed_at"][:16] if r["executed_at"] else "—")
        ws.cell(row_n, 5, "تەواو" if r["status"] == "COMPLETED" else r["status"])
        _style_data_row(ws, row_n, COLS, idx, AMOUNT_COLS)

    tot_row = len(rows) + 4
    ws.cell(tot_row, 1, "کۆی گشتی")
    ws.cell(tot_row, 2, len(rows))
    ws.cell(tot_row, 3, float(total))
    _style_total_row(ws, tot_row, COLS, AMOUNT_COLS)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# شیتی خەرجییەکان
# ══════════════════════════════════════════════════════════

def _sheet_expenses(wb: Workbook, factory: str):
    ws = wb.create_sheet("خەرجییەکان")
    _set_rtl(ws)
    COLS = 7
    _add_title(ws, f"خەرجییەکانی کارگە — {factory}",
               f"بەروار: {datetime.now().strftime('%Y-%m-%d')}", COLS, "orange")

    headers = ["#", "بەروار", "جۆر", "وەسف", "فرۆشیار", "پسووڵە", "مەبەڵەغ (د.ع)"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "orange")
    _add_auto_filter(ws, 3, COLS)
    _freeze(ws, 4)

    rows = fetch_all("""
        SELECT e.*, ec.name AS cat_name
        FROM expenses e
        LEFT JOIN expense_categories ec ON ec.id=e.category_id
        ORDER BY e.expense_date DESC
    """)
    total = Decimal("0")
    AMOUNT_COLS = [7]

    for idx, r in enumerate(rows):
        row_n = idx + 4
        amt = to_decimal(r["amount"])
        total += amt
        ws.cell(row_n, 1, idx + 1)
        ws.cell(row_n, 2, r["expense_date"])
        ws.cell(row_n, 3, r["cat_name"] or "—")
        ws.cell(row_n, 4, r["description"])
        ws.cell(row_n, 5, r["vendor"] or "—")
        ws.cell(row_n, 6, r["receipt_ref"] or "—")
        ws.cell(row_n, 7, float(amt))
        _style_data_row(ws, row_n, COLS, idx, AMOUNT_COLS)

    tot_row = len(rows) + 4
    ws.cell(tot_row, 1, "کۆ")
    ws.cell(tot_row, 2, f"{len(rows)} تۆمار")
    ws.cell(tot_row, 7, float(total))
    _style_total_row(ws, tot_row, COLS, AMOUNT_COLS)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# شیتی خەرجی کومپانیا
# ══════════════════════════════════════════════════════════

def _sheet_company_expenses(wb: Workbook):
    ws = wb.create_sheet("خەرجی کومپانیا")
    _set_rtl(ws)
    COLS = 6
    _add_title(ws, "خەرجی کومپانیا — پارەی دەرچوو",
               f"بەروار: {datetime.now().strftime('%Y-%m-%d')}", COLS, "purple")

    headers = ["#", "بەروار", "بڕی پارە (د.ع)", "هۆکار", "بۆ کێ", "تێبینی"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "purple")
    _add_auto_filter(ws, 3, COLS)
    _freeze(ws, 4)

    try:
        rows = fetch_all("SELECT * FROM company_expenses ORDER BY expense_date DESC")
    except Exception:
        rows = []

    total = Decimal("0")
    AMOUNT_COLS = [3]

    for idx, r in enumerate(rows):
        row_n = idx + 4
        amt = to_decimal(r["amount"])
        total += amt
        ws.cell(row_n, 1, idx + 1)
        ws.cell(row_n, 2, r["expense_date"])
        ws.cell(row_n, 3, float(amt))
        ws.cell(row_n, 4, r["reason"])
        ws.cell(row_n, 5, r["recipient"] or "—")
        ws.cell(row_n, 6, r.get("notes") or "—")
        _style_data_row(ws, row_n, COLS, idx, AMOUNT_COLS)

    tot_row = len(rows) + 4
    ws.cell(tot_row, 1, "کۆ")
    ws.cell(tot_row, 3, float(total))
    _style_total_row(ws, tot_row, COLS, AMOUNT_COLS)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# شیتی داشبۆردی ساڵانە
# ══════════════════════════════════════════════════════════

def _sheet_annual_dashboard(wb: Workbook, year: int):
    ws = wb.create_sheet(f"داشبۆردی {year}")
    _set_rtl(ws)
    COLS = 6
    _add_title(ws, f"داشبۆردی ساڵانە — {year}",
               f"بەروار: {datetime.now().strftime('%Y-%m-%d')}", COLS, "primary")

    headers = ["مانگ", "داهاتی وەکیلەکان", "کۆی مووچە",
               "خەرجی کارگە", "خەرجی کومپانیا", "قازانجی خاڵص"]
    for i, h in enumerate(headers, 1):
        ws.cell(3, i, h)
    _style_header_row(ws, 3, COLS, "primary")
    _freeze(ws, 4)
    AMOUNT_COLS = [2, 3, 4, 5, 6]

    yr = str(year)
    t_income = Decimal("0"); t_sal = Decimal("0")
    t_exp = Decimal("0");    t_comp = Decimal("0")

    for m in range(1, 13):
        ms = f"{year:04d}-{m:02d}"
        r1 = fetch_one("SELECT COALESCE(SUM(amount),0) AS t FROM agent_ledger WHERE txn_type='CREDIT' AND strftime('%Y-%m',txn_date)=?", (ms,))
        r2 = fetch_one("SELECT COALESCE(total_salaries,0) AS t FROM payroll_cycles WHERE cycle_month=? AND status='COMPLETED'", (ms,))
        r3 = fetch_one("SELECT COALESCE(SUM(amount),0) AS t FROM expenses WHERE strftime('%Y-%m',expense_date)=?", (ms,))
        try:
            r4 = fetch_one("SELECT COALESCE(SUM(amount),0) AS t FROM company_expenses WHERE strftime('%Y-%m',expense_date)=?", (ms,))
        except Exception:
            r4 = {"t": 0}

        income = to_decimal(r1["t"] if r1 else 0)
        sal    = to_decimal(r2["t"] if r2 else 0)
        exp    = to_decimal(r3["t"] if r3 else 0)
        comp   = to_decimal(r4["t"] if r4 else 0)
        net    = income - sal - exp - comp

        row_n = m + 3
        ws.cell(row_n, 1, MONTHS_KU[m - 1])
        ws.cell(row_n, 2, float(income))
        ws.cell(row_n, 3, float(sal))
        ws.cell(row_n, 4, float(exp))
        ws.cell(row_n, 5, float(comp))
        ws.cell(row_n, 6, float(net))
        _style_data_row(ws, row_n, COLS, m, AMOUNT_COLS)

        if net < 0:
            ws.cell(row_n, 6).font = _font(bold=True, color=COLORS["red"])
        elif net > 0:
            ws.cell(row_n, 6).font = _font(bold=True, color=COLORS["green"])

        t_income += income; t_sal += sal; t_exp += exp; t_comp += comp

    # ڕیزی کۆی ساڵانە
    tot_row = 16
    t_net = t_income - t_sal - t_exp - t_comp
    ws.cell(tot_row, 1, f"کۆی {year}")
    ws.cell(tot_row, 2, float(t_income))
    ws.cell(tot_row, 3, float(t_sal))
    ws.cell(tot_row, 4, float(t_exp))
    ws.cell(tot_row, 5, float(t_comp))
    ws.cell(tot_row, 6, float(t_net))
    _style_total_row(ws, tot_row, COLS, AMOUNT_COLS)
    nc = COLORS["green"] if t_net >= 0 else COLORS["red"]
    ws.cell(tot_row, 6).font = _font(bold=True, color=nc)
    _auto_width(ws)


# ══════════════════════════════════════════════════════════
# ئەکسپۆرتی تاکەکانە — هەر بەش فایلی خۆی
# ══════════════════════════════════════════════════════════

def export_agents(output_path: Optional[str] = None) -> str:
    factory = get_system_meta("factory_name") or "کارگەی ئاوی بوتڵکراو"
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(EXPORTS_DIR / f"وەکیلەکان_{ts}.xlsx")
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_agents(wb, factory)
    _sheet_agent_ledger(wb)
    wb.save(output_path)
    return output_path


def export_employees(output_path: Optional[str] = None) -> str:
    factory = get_system_meta("factory_name") or "کارگەی ئاوی بوتڵکراو"
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(EXPORTS_DIR / f"کارمەندەکان_{ts}.xlsx")
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_employees(wb, factory)
    _sheet_payroll(wb)
    wb.save(output_path)
    return output_path


def export_expenses(output_path: Optional[str] = None) -> str:
    factory = get_system_meta("factory_name") or "کارگەی ئاوی بوتڵکراو"
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(EXPORTS_DIR / f"خەرجییەکان_{ts}.xlsx")
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_expenses(wb, factory)
    _sheet_company_expenses(wb)
    wb.save(output_path)
    return output_path


def export_annual(year: Optional[int] = None, output_path: Optional[str] = None) -> str:
    if not year:
        year = datetime.now().year
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(EXPORTS_DIR / f"داشبۆردی_ساڵانە_{year}_{ts}.xlsx")
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_annual_dashboard(wb, year)
    wb.save(output_path)
    return output_path


# ══════════════════════════════════════════════════════════
# فایلی تەواو — هەموو شیتەکان
# ══════════════════════════════════════════════════════════

def export_all_in_one(year: Optional[int] = None,
                      output_path: Optional[str] = None) -> str:
    """
    فایلی Excel-ی تەواو لەگەڵ هەموو شیتەکان.
    Sheet 1: داشبۆردی ساڵانە
    Sheet 2: وەکیلەکان
    Sheet 3: لێجەری وەکیلەکان
    Sheet 4: کارمەندەکان
    Sheet 5: مێژووی مووچەدان
    Sheet 6: خەرجییەکان
    Sheet 7: خەرجی کومپانیا
    """
    if not year:
        year = datetime.now().year
    factory = get_system_meta("factory_name") or "کارگەی ئاوی بوتڵکراو"

    if not output_path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(EXPORTS_DIR / f"ڕاپۆرتی_تەواو_{year}_{ts}.xlsx")

    wb = Workbook()
    wb.remove(wb.active)

    _sheet_annual_dashboard(wb, year)
    _sheet_agents(wb, factory)
    _sheet_agent_ledger(wb)
    _sheet_employees(wb, factory)
    _sheet_payroll(wb)
    _sheet_expenses(wb, factory)
    _sheet_company_expenses(wb)

    wb.save(output_path)
    return output_path
