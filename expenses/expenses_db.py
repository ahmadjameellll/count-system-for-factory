"""
expenses/expenses_db.py — چینی لۆجیکی خەرجییەکانی کارگە
============================================================
سیستەمی ئەکاونتینگی کارگەی ئاوی بوتڵکراو

تایبەتمەندییەکان:
  • تۆمارکردنی خەرجییەکانی مادەی خام، برووسکە، ئەندام، گواستنەوە و هتد
  • جۆربەندیی خەرجی بە expense_categories
  • گەڕان و فلتەر بەپێی بەروار، جۆر، فرۆشیار
  • ئامارەکانی مانگانە و ساڵانە
"""

import logging
from decimal import Decimal
from datetime import datetime
from typing import Optional

from database import (
    db_transaction,
    fetch_all,
    fetch_one,
    to_decimal,
)

logger = logging.getLogger("expenses_db")


# ── کلاسەکانی هەڵە ──────────────────────────────────────

class ExpenseNotFoundError(Exception):
    pass

class CategoryNotFoundError(Exception):
    pass

class InvalidExpenseError(Exception):
    pass


# ── کلاسەکانی نموونە ─────────────────────────────────────

class ExpenseCategory:
    __slots__ = ("id", "name", "description", "is_active")

    def __init__(self, row: dict):
        self.id          = row["id"]
        self.name        = row["name"]
        self.description = row.get("description") or ""
        self.is_active   = bool(row.get("is_active", 1))

    def __repr__(self):
        return f"<ExpenseCategory id={self.id} name='{self.name}'>"


class Expense:
    __slots__ = (
        "id", "category_id", "category_name",
        "amount", "description", "vendor",
        "expense_date", "receipt_ref", "notes",
        "recorded_by", "created_at",
    )

    def __init__(self, row: dict):
        self.id            = row["id"]
        self.category_id   = row.get("category_id")
        self.category_name = row.get("category_name") or "جۆری نەزانراو"
        self.amount        = to_decimal(row["amount"])
        self.description   = row["description"]
        self.vendor        = row.get("vendor") or ""
        self.expense_date  = row.get("expense_date") or ""
        self.receipt_ref   = row.get("receipt_ref") or ""
        self.notes         = row.get("notes") or ""
        self.recorded_by   = row.get("recorded_by") or "سیستەم"
        self.created_at    = row.get("created_at") or ""

    def __repr__(self):
        return f"<Expense id={self.id} amount={self.amount} desc='{self.description[:20]}'>"


# ── فانکشنەکانی جۆرەکان ──────────────────────────────────

def get_all_categories(include_inactive: bool = False) -> list[ExpenseCategory]:
    if include_inactive:
        rows = fetch_all("SELECT * FROM expense_categories ORDER BY name")
    else:
        rows = fetch_all(
            "SELECT * FROM expense_categories WHERE is_active=1 ORDER BY name"
        )
    return [ExpenseCategory(r) for r in rows]


def get_category_by_id(cat_id: int) -> ExpenseCategory:
    row = fetch_one("SELECT * FROM expense_categories WHERE id=?", (cat_id,))
    if not row:
        raise CategoryNotFoundError(f"جۆری خەرجی ژمارە {cat_id} نەدۆزرایەوە")
    return ExpenseCategory(row)


def create_category(name: str, description: str = "") -> ExpenseCategory:
    name = name.strip()
    if not name:
        raise ValueError("ناوی جۆر نابێت بەتاڵ بێت")
    with db_transaction() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO expense_categories (name, description) VALUES (?,?)",
            (name, description.strip()),
        )
    row = fetch_one("SELECT * FROM expense_categories WHERE name=?", (name,))
    return ExpenseCategory(row)


# ── CRUD — خەرجییەکان ────────────────────────────────────

def _fetch_expenses_with_category(
    where_clause: str = "",
    params: tuple = (),
    limit: int = 500,
    order: str = "e.expense_date DESC, e.created_at DESC",
) -> list[Expense]:
    """
    هەموو خەرجییەکان لەگەڵ ناوی جۆرەکەیاندا دەگەڕێنێتەوە.
    JOIN ئەنجام دەدات تا category_name بەردەست بێت.
    """
    where = f"WHERE {where_clause}" if where_clause else ""
    rows = fetch_all(
        f"""
        SELECT e.*, ec.name AS category_name
        FROM expenses e
        LEFT JOIN expense_categories ec ON ec.id = e.category_id
        {where}
        ORDER BY {order}
        LIMIT ?
        """,
        params + (limit,),
    )
    return [Expense(r) for r in rows]


def create_expense(
    amount: float,
    description: str,
    category_id: Optional[int] = None,
    vendor: str = "",
    expense_date: Optional[str] = None,
    receipt_ref: str = "",
    notes: str = "",
    recorded_by: str = "سیستەم",
) -> Expense:
    """
    خەرجییەکی نوێ تۆمار دەکات.

    Raises:
        InvalidExpenseError: مەبەڵەغ سفر یان نەرێنییە
        CategoryNotFoundError: جۆری خەرجی نەدۆزرایەوە
    """
    description = description.strip()
    if not description:
        raise InvalidExpenseError("وەسفی خەرجی نابێت بەتاڵ بێت")

    amt = to_decimal(amount)
    if amt <= 0:
        raise InvalidExpenseError("مەبەڵەغ دەبێت لە سفر زیاتر بێت")

    # پشتڕاستکردنەوەی بوونی جۆر
    if category_id is not None:
        get_category_by_id(category_id)   # هەڵە دەفرێژێت ئەگەر نەبوو

    edate = expense_date or datetime.now().strftime("%Y-%m-%d")

    with db_transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO expenses
                (category_id, amount, description, vendor,
                 expense_date, receipt_ref, notes, recorded_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (category_id, float(amt), description, vendor.strip(),
             edate, receipt_ref.strip(), notes.strip(), recorded_by),
        )
        new_id = cur.lastrowid

    logger.info("خەرجی نوێ تۆمارکرا: id=%s amount=%s desc='%s'", new_id, amt, description[:30])
    return get_expense_by_id(new_id)


def get_expense_by_id(exp_id: int) -> Expense:
    rows = _fetch_expenses_with_category("e.id=?", (exp_id,), limit=1)
    if not rows:
        raise ExpenseNotFoundError(f"خەرجی ژمارە {exp_id} نەدۆزرایەوە")
    return rows[0]


def update_expense(
    exp_id: int,
    amount: Optional[float] = None,
    description: Optional[str] = None,
    category_id: Optional[int] = None,
    vendor: Optional[str] = None,
    expense_date: Optional[str] = None,
    notes: Optional[str] = None,
) -> Expense:
    """خەرجییەک نوێ دەکاتەوە — تەنها فیلدە دیاریکراوەکان."""
    exp = get_expense_by_id(exp_id)

    new_amt   = to_decimal(amount)        if amount is not None      else exp.amount
    new_desc  = description.strip()       if description is not None else exp.description
    new_cat   = category_id               if category_id is not None else exp.category_id
    new_vend  = vendor.strip()            if vendor is not None      else exp.vendor
    new_date  = expense_date              if expense_date is not None else exp.expense_date
    new_notes = notes.strip()             if notes is not None       else exp.notes

    if new_amt <= 0:
        raise InvalidExpenseError("مەبەڵەغ دەبێت لە سفر زیاتر بێت")

    with db_transaction() as conn:
        conn.execute(
            """
            UPDATE expenses
            SET amount=?, description=?, category_id=?, vendor=?,
                expense_date=?, notes=?
            WHERE id=?
            """,
            (float(new_amt), new_desc, new_cat, new_vend, new_date, new_notes, exp_id),
        )
    logger.info("خەرجی نوێکرایەوە: id=%s", exp_id)
    return get_expense_by_id(exp_id)


def delete_expense(exp_id: int) -> bool:
    """
    خەرجییەک دەسڕێتەوە.
    تەنها بۆ تاسەی داخڵکردنی هەڵە بەکاردێت.
    """
    get_expense_by_id(exp_id)   # پشتڕاستکردنەوەی بوون
    with db_transaction() as conn:
        conn.execute("DELETE FROM expenses WHERE id=?", (exp_id,))
    logger.warning("خەرجی سڕایەوە: id=%s", exp_id)
    return True


# ── فانکشنەکانی خوێندنەوە و ئامار ───────────────────────

def get_expenses(
    category_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    keyword: Optional[str] = None,
    limit: int = 300,
) -> list[Expense]:
    """
    خەرجییەکان بەپێی فلتەر دەگەڕێنێتەوە.
    هەموو فلتەرەکان ئارەزوومەندن.
    """
    conditions, params = [], []

    if category_id is not None:
        conditions.append("e.category_id=?"); params.append(category_id)
    if date_from:
        conditions.append("e.expense_date>=?"); params.append(date_from)
    if date_to:
        conditions.append("e.expense_date<=?"); params.append(date_to)
    if keyword:
        kw = f"%{keyword.strip()}%"
        conditions.append("(e.description LIKE ? OR e.vendor LIKE ? OR e.notes LIKE ?)")
        params.extend([kw, kw, kw])

    where = " AND ".join(conditions) if conditions else ""
    return _fetch_expenses_with_category(where, tuple(params), limit=limit)


def get_monthly_expenses_total(year: int, month: int) -> Decimal:
    """کۆی خەرجییەکانی مانگێکی دیاریکراو دەگەڕێنێتەوە."""
    month_str = f"{year:04d}-{month:02d}"
    row = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM expenses WHERE strftime('%Y-%m', expense_date)=?",
        (month_str,),
    )
    return to_decimal(row["t"] if row else 0)


def get_expenses_by_month(year: int, month: int) -> list[Expense]:
    """هەموو خەرجییەکانی مانگێک دەگەڕێنێتەوە."""
    month_str = f"{year:04d}-{month:02d}"
    return _fetch_expenses_with_category(
        "strftime('%Y-%m', e.expense_date)=?", (month_str,)
    )


def get_category_totals(year: int, month: int) -> list[dict]:
    """
    کۆی خەرجی بەپێی جۆر بۆ مانگێکی دیاریکراو.
    بۆ چارتی نمودار و ڕاپۆرت بەکاردێت.
    """
    month_str = f"{year:04d}-{month:02d}"
    return fetch_all(
        """
        SELECT
            ec.id,
            ec.name                                            AS category,
            COALESCE(SUM(e.amount), 0)                        AS total,
            COUNT(e.id)                                        AS item_count,
            COALESCE(MAX(e.expense_date), '—')                AS last_date
        FROM expense_categories ec
        LEFT JOIN expenses e
               ON e.category_id = ec.id
              AND strftime('%Y-%m', e.expense_date) = ?
        WHERE ec.is_active = 1
        GROUP BY ec.id
        ORDER BY total DESC
        """,
        (month_str,),
    )


def get_yearly_monthly_totals(year: int) -> list[dict]:
    """
    کۆی خەرجی بۆ هەر مانگێک لە ساڵێکی دیاریکراو.
    بۆ چارتی ساڵانە بەکاردێت.
    """
    return fetch_all(
        """
        SELECT
            strftime('%m', expense_date) AS month_num,
            COALESCE(SUM(amount), 0)    AS total,
            COUNT(*)                    AS item_count
        FROM expenses
        WHERE strftime('%Y', expense_date) = ?
        GROUP BY month_num
        ORDER BY month_num
        """,
        (str(year),),
    )


def get_top_vendors(year: int, month: int, top_n: int = 5) -> list[dict]:
    """فرۆشیارە زۆرخەرجەکان بۆ مانگێک دەگەڕێنێتەوە."""
    month_str = f"{year:04d}-{month:02d}"
    return fetch_all(
        """
        SELECT
            COALESCE(vendor, 'نەزانراو') AS vendor,
            SUM(amount)                  AS total,
            COUNT(*)                     AS count
        FROM expenses
        WHERE strftime('%Y-%m', expense_date) = ?
          AND vendor IS NOT NULL AND vendor != ''
        GROUP BY vendor
        ORDER BY total DESC
        LIMIT ?
        """,
        (month_str, top_n),
    )


def get_expenses_summary_for_dashboard() -> dict:
    """
    خولاسەی خێرا بۆ داشبۆرد:
      • کۆی ئەم مانگە
      • کۆی ساڵی ئێستا
      • ژمارەی تۆمارەکانی ئەم مانگە
    """
    now = datetime.now()
    this_month = f"{now.year:04d}-{now.month:02d}"
    this_year  = str(now.year)

    month_row = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t, COUNT(*) AS c FROM expenses WHERE strftime('%Y-%m', expense_date)=?",
        (this_month,),
    )
    year_row = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM expenses WHERE strftime('%Y', expense_date)=?",
        (this_year,),
    )

    return {
        "month_total":  to_decimal(month_row["t"] if month_row else 0),
        "month_count":  int(month_row["c"] if month_row else 0),
        "year_total":   to_decimal(year_row["t"] if year_row else 0),
        "month_label":  this_month,
    }
