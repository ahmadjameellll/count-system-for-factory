"""
employees/employees_db.py — چینی لۆجیکی HR و مووچەدان
=======================================================
سیستەمی ئەکاونتینگی کارگەی ئاوی بوتڵکراو

قانوونی بنەڕەتی:
  • کارمەندەکانی جێگیر — مووچەی بنەڕەتیی مانگانە
  • خولی مانگانە (Payroll Cycle): کاتێک بکرێت، مووچەی هەموو
    کارمەندە چالاکەکان لەکاتدا کەمدەکرێت
  • هەر مانگ تەنها یەک جار دەتوانرێت کرا بێت (UNIQUE cycle_month)
  • salary_payments: تۆماری تاکەکەسی هەر خولێک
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

logger = logging.getLogger("employees_db")


# ──────────────────────────────────────────────────────
# کلاسەکانی هەڵە
# ──────────────────────────────────────────────────────

class EmployeeNotFoundError(Exception):
    pass

class DuplicateEmployeeError(Exception):
    pass

class PayrollAlreadyRunError(Exception):
    """دەنرخێت کاتێک خولی ئەو مانگە پێشتر کرابوو."""
    pass

class NoActiveEmployeesError(Exception):
    pass


# ──────────────────────────────────────────────────────
# کلاسی نموونە
# ──────────────────────────────────────────────────────

class Employee:
    __slots__ = (
        "id", "name", "role", "phone",
        "base_salary", "joined_date",
        "is_active", "notes",
        "created_at", "updated_at",
    )

    def __init__(self, row: dict):
        self.id          = row["id"]
        self.name        = row["name"]
        self.role        = row.get("role") or "کارمەند"
        self.phone       = row.get("phone") or ""
        self.base_salary = to_decimal(row["base_salary"])
        self.joined_date = row.get("joined_date") or ""
        self.is_active   = bool(row["is_active"])
        self.notes       = row.get("notes") or ""
        self.created_at  = row.get("created_at", "")
        self.updated_at  = row.get("updated_at", "")

    def __repr__(self):
        return f"<Employee id={self.id} name='{self.name}' salary={self.base_salary}>"


class PayrollCycle:
    __slots__ = (
        "id", "cycle_month", "total_salaries",
        "employee_count", "status", "notes", "executed_at",
    )

    def __init__(self, row: dict):
        self.id             = row["id"]
        self.cycle_month    = row["cycle_month"]
        self.total_salaries = to_decimal(row["total_salaries"])
        self.employee_count = row["employee_count"]
        self.status         = row["status"]
        self.notes          = row.get("notes") or ""
        self.executed_at    = row.get("executed_at") or ""

    @property
    def month_label(self) -> str:
        """نموونە: 2025-06 → حوزەیران 2025"""
        try:
            y, m = self.cycle_month.split("-")
            months_ku = {
                "01": "کانوونی دووەم", "02": "شوبات",
                "03": "ئازار",          "04": "نیسان",
                "05": "ئایار",          "06": "حوزەیران",
                "07": "تەممووز",        "08": "ئاب",
                "09": "ئەیلوول",        "10": "تشرینی یەکەم",
                "11": "تشرینی دووەم",   "12": "کانوونی یەکەم",
            }
            return f"{months_ku.get(m, m)} {y}"
        except Exception:
            return self.cycle_month


# ──────────────────────────────────────────────────────
# CRUD — کارمەندەکان
# ──────────────────────────────────────────────────────

def create_employee(
    name: str,
    role: str = "کارمەند",
    phone: str = "",
    base_salary: float = 0.0,
    joined_date: Optional[str] = None,
    notes: str = "",
) -> Employee:
    """
    کارمەندێکی نوێ تۆمار دەکات.

    Raises:
        DuplicateEmployeeError: ناوی کارمەند دووبارەیە
        ValueError: ناو بەتاڵە یان مووچە نەرێنییە
    """
    name = name.strip()
    if not name:
        raise ValueError("ناوی کارمەند نابێت بەتاڵ بێت")

    salary = to_decimal(base_salary)
    if salary < 0:
        raise ValueError("مووچە ناکارێت نەرێنی بێت")

    existing = fetch_one(
        "SELECT id FROM employees WHERE name = ? COLLATE NOCASE", (name,)
    )
    if existing:
        raise DuplicateEmployeeError(f"ناوی «{name}» پێشتر تۆمارکراوە")

    jdate = joined_date or datetime.now().strftime("%Y-%m-%d")

    with db_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO employees (name, role, phone, base_salary, joined_date, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, role.strip(), phone.strip(), float(salary), jdate, notes.strip()),
        )
        new_id = cursor.lastrowid

    logger.info("کارمەندی نوێ تۆمارکرا: id=%s name='%s' salary=%s", new_id, name, salary)
    return get_employee_by_id(new_id)


def get_employee_by_id(emp_id: int) -> Employee:
    row = fetch_one("SELECT * FROM employees WHERE id = ?", (emp_id,))
    if not row:
        raise EmployeeNotFoundError(f"کارمەندی ژمارە {emp_id} نەدۆزرایەوە")
    return Employee(row)


def get_all_employees(include_inactive: bool = False) -> list[Employee]:
    if include_inactive:
        rows = fetch_all("SELECT * FROM employees ORDER BY name COLLATE NOCASE")
    else:
        rows = fetch_all(
            "SELECT * FROM employees WHERE is_active=1 ORDER BY name COLLATE NOCASE"
        )
    return [Employee(r) for r in rows]


def update_employee(
    emp_id: int,
    name: Optional[str] = None,
    role: Optional[str] = None,
    phone: Optional[str] = None,
    base_salary: Optional[float] = None,
    notes: Optional[str] = None,
) -> Employee:
    """
    زانیاری کارمەند نوێ دەکاتەوە.
    تەنها فیلدە دیاریکراوەکان دەگۆڕێن.
    """
    emp = get_employee_by_id(emp_id)

    new_name   = name.strip()       if name is not None   else emp.name
    new_role   = role.strip()       if role is not None   else emp.role
    new_phone  = phone.strip()      if phone is not None  else emp.phone
    new_salary = to_decimal(base_salary) if base_salary is not None else emp.base_salary
    new_notes  = notes.strip()      if notes is not None  else emp.notes

    if new_name != emp.name:
        dup = fetch_one(
            "SELECT id FROM employees WHERE name=? COLLATE NOCASE AND id!=?",
            (new_name, emp_id),
        )
        if dup:
            raise DuplicateEmployeeError(f"ناوی «{new_name}» پێشتر تۆمارکراوە")

    if new_salary < 0:
        raise ValueError("مووچە ناکارێت نەرێنی بێت")

    with db_transaction() as conn:
        conn.execute(
            """
            UPDATE employees
            SET name=?, role=?, phone=?, base_salary=?, notes=?,
                updated_at=strftime('%Y-%m-%d %H:%M:%S','now','localtime')
            WHERE id=?
            """,
            (new_name, new_role, new_phone, float(new_salary), new_notes, emp_id),
        )

    logger.info("زانیاری کارمەند نوێکرایەوە: id=%s", emp_id)
    return get_employee_by_id(emp_id)


def deactivate_employee(emp_id: int) -> bool:
    """ڕەشکردنەوەی نەرم — تۆمارەکان ناسڕێنەوە."""
    emp = get_employee_by_id(emp_id)
    with db_transaction() as conn:
        conn.execute(
            """
            UPDATE employees SET is_active=0,
                updated_at=strftime('%Y-%m-%d %H:%M:%S','now','localtime')
            WHERE id=?
            """,
            (emp_id,),
        )
    logger.warning("کارمەند ناچالاک کرا: id=%s name='%s'", emp_id, emp.name)
    return True


def reactivate_employee(emp_id: int) -> bool:
    with db_transaction() as conn:
        conn.execute(
            "UPDATE employees SET is_active=1, updated_at=strftime('%Y-%m-%d %H:%M:%S','now','localtime') WHERE id=?",
            (emp_id,),
        )
    return True


# ──────────────────────────────────────────────────────
# دڵی سیستەم — خولی مووچەدانی مانگانە
# ──────────────────────────────────────────────────────

def run_payroll_cycle(
    year: int,
    month: int,
    notes: str = "",
) -> PayrollCycle:
    """
    ██████████████████████████████████████████████
    دەستپێکردنی خولی نوێی مانگانە
    ██████████████████████████████████████████████

    ئەنجامدانەکان (هەموو ئاتۆمیک):
      1. پشتڕاستکردنەوە کە ئەو مانگە پێشتر نەکرابوو
      2. بیستنی هەموو کارمەندە چالاکەکان و مووچەکانیان
      3. دروستکردنی تۆماری payroll_cycles
      4. نووسینی salary_payments بۆ هەر کارمەند
      5. گەڕاندنەوەی تۆماری خولەکە

    Raises:
        PayrollAlreadyRunError  — ئەگەر مانگەکە پێشتر کرابوو
        NoActiveEmployeesError  — ئەگەر هیچ کارمەندێکی چالاک نەبوو
    """
    cycle_month = f"{year:04d}-{month:02d}"

    # ── پشتڕاستکردنەوەی دووبارەنەبوون ──────────────────
    existing = fetch_one(
        "SELECT id FROM payroll_cycles WHERE cycle_month=? AND status='COMPLETED'",
        (cycle_month,),
    )
    if existing:
        raise PayrollAlreadyRunError(
            f"خولی {cycle_month} پێشتر کرابووە (id={existing['id']})"
        )

    # ── بیستنی کارمەندە چالاکەکان ──────────────────────
    employees = get_all_employees(include_inactive=False)
    if not employees:
        raise NoActiveEmployeesError("هیچ کارمەندێکی چالاک نەدۆزرایەوە")

    total = sum(emp.base_salary for emp in employees)
    now_str = datetime.now().strftime("%Y-%m-%d")

    with db_transaction() as conn:
        # ── دروستکردنی تۆماری خول ──────────────────────
        cur = conn.execute(
            """
            INSERT INTO payroll_cycles
                (cycle_month, total_salaries, employee_count, status, notes)
            VALUES (?, ?, ?, 'COMPLETED', ?)
            """,
            (cycle_month, float(total), len(employees), notes),
        )
        cycle_id = cur.lastrowid

        # ── نووسینی تۆماری مووچەی هەر کارمەند ────────
        for emp in employees:
            conn.execute(
                """
                INSERT INTO salary_payments
                    (cycle_id, employee_id, amount_paid, payment_date)
                VALUES (?, ?, ?, ?)
                """,
                (cycle_id, emp.id, float(emp.base_salary), now_str),
            )

    logger.info(
        "خولی مووچەدان کرا: cycle=%s employees=%s total=%s",
        cycle_month, len(employees), total,
    )

    row = fetch_one("SELECT * FROM payroll_cycles WHERE id=?", (cycle_id,))
    return PayrollCycle(row)


def get_payroll_history(limit: int = 24) -> list[PayrollCycle]:
    """مێژووی خولەکانی مووچەدان دەگەڕێنێتەوە."""
    rows = fetch_all(
        "SELECT * FROM payroll_cycles ORDER BY cycle_month DESC LIMIT ?",
        (limit,),
    )
    return [PayrollCycle(r) for r in rows]


def get_payroll_cycle_detail(cycle_id: int) -> list[dict]:
    """
    تۆماری تاکەکەسی مووچەدانی خولێک دەگەڕێنێتەوە.
    """
    return fetch_all(
        """
        SELECT
            e.name          AS employee_name,
            e.role          AS employee_role,
            sp.amount_paid,
            sp.payment_date
        FROM salary_payments sp
        JOIN employees e ON e.id = sp.employee_id
        WHERE sp.cycle_id = ?
        ORDER BY e.name COLLATE NOCASE
        """,
        (cycle_id,),
    )


def get_current_payroll_preview() -> dict:
    """
    پێشبینی خولی داهاتوو — بدون ئەنجامدان.
    بۆ نمایشدان لەسەر UI پێش کلیک کردنی دوگمە.
    """
    employees = get_all_employees()
    total = sum(emp.base_salary for emp in employees)
    now = datetime.now()
    cycle_month = f"{now.year:04d}-{now.month:02d}"

    already_run = fetch_one(
        "SELECT id FROM payroll_cycles WHERE cycle_month=? AND status='COMPLETED'",
        (cycle_month,),
    )

    return {
        "cycle_month":    cycle_month,
        "employee_count": len(employees),
        "total_salaries": total,
        "already_run":    already_run is not None,
        "employees":      employees,
    }


def get_total_salary_this_month() -> Decimal:
    """کۆی مووچەی مانگی ئێستا دەگەڕێنێتەوە (بۆ داشبۆرد)."""
    now = datetime.now()
    cycle_month = f"{now.year:04d}-{now.month:02d}"
    row = fetch_one(
        "SELECT COALESCE(total_salaries,0) AS t FROM payroll_cycles WHERE cycle_month=? AND status='COMPLETED'",
        (cycle_month,),
    )
    return to_decimal(row["t"] if row else 0)


def search_employees(keyword: str) -> list[Employee]:
    kw = f"%{keyword.strip()}%"
    rows = fetch_all(
        """
        SELECT * FROM employees
        WHERE is_active=1
          AND (name LIKE ? COLLATE NOCASE
               OR role LIKE ? COLLATE NOCASE
               OR phone LIKE ?)
        ORDER BY name COLLATE NOCASE
        """,
        (kw, kw, kw),
    )
    return [Employee(r) for r in rows]


def get_employee_payroll_history(emp_id: int) -> list[dict]:
    """مێژووی مووچەدانی کارمەندێکی دیاریکراو دەگەڕێنێتەوە."""
    return fetch_all(
        """
        SELECT
            pc.cycle_month,
            sp.amount_paid,
            sp.payment_date,
            pc.status
        FROM salary_payments sp
        JOIN payroll_cycles pc ON pc.id = sp.cycle_id
        WHERE sp.employee_id = ?
        ORDER BY pc.cycle_month DESC
        """,
        (emp_id,),
    )
