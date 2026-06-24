"""
database.py — هەستەی ناوەندی بەڕێوەبردنی داتابەیس
==================================================
سیستەمی ئەکاونتینگی کارگەی ئاوی بوتڵکراو

ئەم فایلە یەکتا دەرگای هەموو کانێکشنەکانی SQLite یە.
هیچ مۆدیوڵێکی تر ڕاستەوخۆ کانێکشن نەکردەوە.

نووسینی: سیستەمی ئەرکیتێکچەری کارگە
"""

import sqlite3
import logging
import os
from decimal import Decimal
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager
import sys
from typing import Optional

# ──────────────────────────────────────────────
# دۆزینەوەی پاتی هەمیشەیی بۆ ئەوەی داتا نەفەوتێت
# ──────────────────────────────────────────────
if getattr(sys, 'frozen', False):
    application_path = os.path.dirname(sys.executable)
else:
    application_path = os.path.dirname(os.path.abspath(__file__))

# ناونیشانی جێگیری داتابەیسەکە ڕێک لە تەنیشت فایلی exe
DATABASE_PATH = os.path.join(application_path, 'factory.db')

# ──────────────────────────────────────────────
# ڕێکخستنی لۆگ کردن
# ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(application_path, "factory_system.log"), encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("database")

# ژمارەی وەشانی شێمای داتابەیس
SCHEMA_VERSION = 1


# ──────────────────────────────────────────────
# بەڕێوەبردنی کانێکشن
# ──────────────────────────────────────────────

def get_connection() -> sqlite3.Connection:
    """
    کانێکشنێکی نوێی SQLite دەگەڕێنێتەوە بەهەموو ئامادەکاریەکانی پێویست.

    WAL mode: بە یەک کاتدا خوێندن و نووسین بە ئایمنی ئەنبام دەدات.
    Foreign keys: بەستنەوەی تەیبڵەکان بە زۆر بچەسپێنەرە.
    Row factory: ئەنجامەکان وەک dict دەگەڕێنێتەوە بۆ ئاسانی.
    """
    # لێرەدا پاتە نوێ و هەمیشەییەکەمان جێگیر کرد لە جیاتی پاتە کاتییەکە
    conn = sqlite3.connect(
        DATABASE_PATH,
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
        timeout=10,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA encoding='UTF-8';")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


@contextmanager
def db_transaction():
    """
    کۆنتێکست مەنەیجەری ئایمنی مامەڵەکان.

    نموونە:
        with db_transaction() as conn:
            conn.execute("INSERT INTO agents ...")
    
    ئەگەر هەڵەیەک هەبێت، هەموو گۆڕانکاری دەگەڕێنەوە (rollback).
    """
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error("مامەڵەکە شکست هێنا — گەڕانەوە: %s", exc, exc_info=True)
        raise
    finally:
        conn.close()


# ──────────────────────────────────────────────
# یارمەتیدەرەکانی Decimal
# ──────────────────────────────────────────────

def to_decimal(value) -> Decimal:
    """هەر بەهایەک بۆ Decimal دەگۆڕێت بە ئایمنی."""
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def format_iqd(amount) -> str:
    """ژمارەیەک وەک دینارە عێراقی فۆرمات دەکات."""
    d = to_decimal(amount)
    # جیاکردنەوەی هەزارەکان بە کۆما
    formatted = f"{d:,.0f}"
    return f"{formatted} د.ع"


# ──────────────────────────────────────────────
# دامەزراندنی شێما
# ──────────────────────────────────────────────

_AGENTS_SCHEMA = """
-- ═══════════════════════════════════════
-- مۆدیوڵی وەکیلەکان (Wholesalers/Agents)
-- ═══════════════════════════════════════

CREATE TABLE IF NOT EXISTS agents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL COLLATE NOCASE,
    phone           TEXT,
    address         TEXT,
    -- باڵانسی نەقد: + بە واتای قەرزداری کارگەیە، - بە واتای قەرزداری وەکیلە
    balance         REAL    NOT NULL DEFAULT 0.0,
    notes           TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1,  -- 1=چالاک، 0=ناچالاک
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
);

CREATE TABLE IF NOT EXISTS agent_ledger (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id        INTEGER NOT NULL REFERENCES agents(id) ON DELETE RESTRICT,
    -- جۆری مامەڵە: 'CREDIT'=پارەی هاتوو، 'DEBIT'=پارەی چووە، 'SALE'=فرۆشتن
    txn_type        TEXT    NOT NULL CHECK (txn_type IN ('CREDIT','DEBIT','SALE','ADJUSTMENT')),
    amount          REAL    NOT NULL CHECK (amount > 0),
    description     TEXT    NOT NULL,
    balance_after   REAL    NOT NULL,  -- باڵانسی وەکیل دوای ئەم مامەڵەیە
    txn_date        TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d','now','localtime')),
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')),
    recorded_by     TEXT    NOT NULL DEFAULT 'سیستەم'
);

CREATE INDEX IF NOT EXISTS idx_agent_ledger_agent_id ON agent_ledger(agent_id);
CREATE INDEX IF NOT EXISTS idx_agent_ledger_txn_date ON agent_ledger(txn_date);
"""

_EMPLOYEES_SCHEMA = """
-- ═══════════════════════════════════════
-- مۆدیوڵی کارمەندەکان (HR & Payroll)
-- ═══════════════════════════════════════

CREATE TABLE IF NOT EXISTS employees (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    role            TEXT    NOT NULL DEFAULT 'کارمەند',
    phone           TEXT,
    -- مووچەی بنەڕەتی مانگانە بە د.ع
    base_salary     REAL    NOT NULL DEFAULT 0.0 CHECK (base_salary >= 0),
    joined_date     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d','now','localtime')),
    is_active       INTEGER NOT NULL DEFAULT 1,
    notes           TEXT,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
);

CREATE TABLE IF NOT EXISTS payroll_cycles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ساڵ و مانگی خولەکە: نموونە '2025-06'
    cycle_month     TEXT    NOT NULL UNIQUE,
    total_salaries  REAL    NOT NULL DEFAULT 0.0,
    employee_count  INTEGER NOT NULL DEFAULT 0,
    status          TEXT    NOT NULL DEFAULT 'COMPLETED' CHECK (status IN ('COMPLETED','REVERSED')),
    notes           TEXT,
    executed_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
);

CREATE TABLE IF NOT EXISTS salary_payments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cycle_id        INTEGER NOT NULL REFERENCES payroll_cycles(id) ON DELETE RESTRICT,
    employee_id     INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    amount_paid     REAL    NOT NULL CHECK (amount_paid >= 0),
    payment_date    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d','now','localtime')),
    notes           TEXT,
    UNIQUE (cycle_id, employee_id)  -- هەر کارمەند تەنها یەک جار لە هەر خولێکدا
);

CREATE INDEX IF NOT EXISTS idx_salary_payments_cycle ON salary_payments(cycle_id);
CREATE INDEX IF NOT EXISTS idx_salary_payments_employee ON salary_payments(employee_id);
"""

_EXPENSES_SCHEMA = """
-- ═══════════════════════════════════════
-- مۆدیوڵی خەرجییەکان (Factory Expenses)
-- ═══════════════════════════════════════

CREATE TABLE IF NOT EXISTS expense_categories (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    description     TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS expenses (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id     INTEGER REFERENCES expense_categories(id) ON DELETE SET NULL,
    amount          REAL    NOT NULL CHECK (amount > 0),
    description     TEXT    NOT NULL,
    vendor          TEXT,   -- فرۆشیار یان سەرچاوەی خەرجی
    expense_date    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d','now','localtime')),
    receipt_ref     TEXT,   -- ژمارەی پسووڵە (ئارەزوومەند)
    notes           TEXT,
    recorded_by     TEXT    NOT NULL DEFAULT 'سیستەم',
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
);

CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(expense_date);
CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category_id);
"""

_META_SCHEMA = """
-- ═══════════════════════════════════════
-- تەیبڵی مێتادەیتای سیستەم
-- ═══════════════════════════════════════

CREATE TABLE IF NOT EXISTS system_meta (
    key             TEXT    PRIMARY KEY,
    value           TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
);
"""

# داتای پێشبینراو بۆ جۆرەکانی خەرجی
_DEFAULT_EXPENSE_CATEGORIES = [
    ("مادەی خام", "ئاو، بوتڵ، درپۆش، و هتد"),
    ("برووسکە", "کارمزدی کارەبا"),
    ("ئەندام و ئامێر", "چاکسازی و گۆڕینی ئامێرەکان"),
    ("گواستنەوە", "ئۆتۆمبێل و بنزین"),
    ("خەرجی گشتی", "خەرجییە ئاسایییەکان"),
    ("بازاڕکردن", "ڕیکلام و پەیوەندی کڕیار"),
    ("بەرپرسایەتی کۆمەڵایەتی", "خزمەتگوزاری کۆمەڵایەتی"),
]


def initialize_database() -> bool:
    """
    داتابەیسەکە دەسازێنێت: تەیبڵ، ئیندێکس، و داتای پێشبینراو دروست دەکات.
    
    Returns:
        True: ئەگەر سەرکەوتووانە بێت
        False: ئەگەر هەڵەیەک هەبێت
    """
    logger.info("دەستپێکردنی سازاندنی داتابەیس: %s", DATABASE_PATH)
    try:
        with db_transaction() as conn:
            # دروست کردنی هەموو تەیبڵەکان
            conn.executescript(_META_SCHEMA)
            conn.executescript(_AGENTS_SCHEMA)
            conn.executescript(_EMPLOYEES_SCHEMA)
            conn.executescript(_EXPENSES_SCHEMA)

            # ڕێکخستنی وەشانی شێما
            conn.execute(
                "INSERT OR REPLACE INTO system_meta (key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
            conn.execute(
                "INSERT OR REPLACE INTO system_meta (key, value) VALUES (?, ?)",
                ("initialized_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            conn.execute(
                "INSERT OR REPLACE INTO system_meta (key, value) VALUES (?, ?)",
                ("factory_name", "کارگەی ئاوی بوتڵکراو"),
            )

            # جۆرەکانی خەرجی بڕێژە — ئەگەر پێشتر نەبوونە
            conn.executemany(
                """
                INSERT OR IGNORE INTO expense_categories (name, description)
                VALUES (?, ?)
                """,
                _DEFAULT_EXPENSE_CATEGORIES,
            )

        logger.info("✓ داتابەیسەکە بە سەرکەوتووی سازرا (وەشان %s)", SCHEMA_VERSION)
        return True

    except Exception as exc:
        logger.critical("داتابەیسەکە سازران شکستی هێنا: %s", exc, exc_info=True)
        return False


# ──────────────────────────────────────────────
# یارمەتیدەرەکانی پرسیار
# ──────────────────────────────────────────────

def fetch_all(query: str, params: tuple = ()) -> list[dict]:
    """
    پرسیارێک ئەنجام دەدات و لیستێکی dict دەگەڕێنێتەوە.
    بۆ کارکردنی SELECT بەکاردێت.
    """
    conn = get_connection()
    try:
        cursor = conn.execute(query, params)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def fetch_one(query: str, params: tuple = ()) -> Optional[dict]:
    """
    پرسیارێک ئەنجام دەدات و تەنها یەک ئەنجام دەگەڕێنێتەوە.
    """
    conn = get_connection()
    try:
        cursor = conn.execute(query, params)
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def execute_write(query: str, params: tuple = ()) -> int:
    """
    پرسیارێکی نووسین (INSERT/UPDATE/DELETE) ئەنجام دەدات.
    
    Returns:
        lastrowid بۆ INSERT، یان rowcount بۆ UPDATE/DELETE
    """
    with db_transaction() as conn:
        cursor = conn.execute(query, params)
        return cursor.lastrowid


def get_system_meta(key: str) -> Optional[str]:
    """بەهایەکی مێتادەیتا دەگەڕێنێتەوە."""
    row = fetch_one("SELECT value FROM system_meta WHERE key = ?", (key,))
    return row["value"] if row else None


# ──────────────────────────────────────────────
# ئامادەکارییەکانی ڕاپۆرت (بۆ pdf_generator.py)
# ئەم فانکشنانە داتا لە مۆدیوڵە جیاوازەکان کۆ دەکەنەوە
# بە بێ مێژوگردنی تەیبڵی ناوخۆی هەر مۆدیوڵ
# ──────────────────────────────────────────────

def get_monthly_financial_summary(year: int, month: int) -> dict:
    """
    کۆیی داتای ئابووری مانگانە دەگەڕێنێتەوە بۆ مۆدیوڵی PDF.
    """
    month_str = f"{year:04d}-{month:02d}"

    # ── ئابووری وەکیلەکان: کۆی CREDIT مامەڵەکان ──
    agent_row = fetch_one(
        """
        SELECT COALESCE(SUM(amount), 0) AS total
        FROM agent_ledger
        WHERE txn_type = 'CREDIT'
          AND strftime('%Y-%m', txn_date) = ?
        """,
        (month_str,),
    )
    total_agent_income = to_decimal(agent_row["total"] if agent_row else 0)

    # ── مووچەی کارمەندەکان لە خولی ئەو مانگە ──
    salary_row = fetch_one(
        """
        SELECT COALESCE(total_salaries, 0) AS total,
               COALESCE(employee_count, 0) AS emp_count
        FROM payroll_cycles
        WHERE cycle_month = ?
          AND status = 'COMPLETED'
        """,
        (month_str,),
    )
    total_salaries = to_decimal(salary_row["total"] if salary_row else 0)
    employee_count = int(salary_row["emp_count"]) if salary_row else 0

    # ── خەرجییەکانی کارگە ──
    expense_row = fetch_one(
        """
        SELECT COALESCE(SUM(amount), 0) AS total,
               COUNT(*) AS exp_count
        FROM expenses
        WHERE strftime('%Y-%m', expense_date) = ?
        """,
        (month_str,),
    )
    total_expenses = to_decimal(expense_row["total"] if expense_row else 0)
    expense_count = int(expense_row["exp_count"]) if expense_row else 0

    # ── ژمارەی وەکیلەچالاکەکان ──
    agent_count_row = fetch_one(
        "SELECT COUNT(*) AS cnt FROM agents WHERE is_active = 1", ()
    )
    agent_count = int(agent_count_row["cnt"]) if agent_count_row else 0

    # ── قازانج خاڵص ──
    net_profit = total_agent_income - (total_salaries + total_expenses)

    return {
        "total_agent_income": total_agent_income,
        "total_salaries": total_salaries,
        "total_expenses": total_expenses,
        "net_profit": net_profit,
        "agent_count": agent_count,
        "employee_count": employee_count,
        "expense_count": expense_count,
        "month_label": f"{year}/{month:02d}",
    }


def get_agent_balances_summary() -> list[dict]:
    """
    لیستی هەموو وەکیلەکان لەگەڵ باڵانسی ئەمرۆیاندا دەگەڕێنێتەوە.
    """
    return fetch_all(
        """
        SELECT a.name,
               a.phone,
               a.balance,
               COUNT(al.id) AS txn_count,
               MAX(al.txn_date) AS last_txn_date
        FROM agents a
        LEFT JOIN agent_ledger al ON al.agent_id = a.id
        WHERE a.is_active = 1
        GROUP BY a.id
        ORDER BY a.balance DESC
        """
    )


def get_expense_breakdown(year: int, month: int) -> list[dict]:
    """
    شکستی خەرجی بەپێی جۆر بۆ ئەو مانگەی دیاریکراو دەگەڕێنێتەوە.
    """
    month_str = f"{year:04d}-{month:02d}"
    return fetch_all(
        """
        SELECT ec.name AS category,
               COALESCE(SUM(e.amount), 0) AS total,
               COUNT(e.id) AS item_count
        FROM expense_categories ec
        LEFT JOIN expenses e
               ON e.category_id = ec.id
              AND strftime('%Y-%m', e.expense_date) = ?
        GROUP BY ec.id
        ORDER BY total DESC
        """,
        (month_str,),
    )


# ──────────────────────────────────────────────
# تاقیکردنەوەی خودکار بە کاتی ئەنجامدانی فایل
# ──────────────────────────────────────────────
if __name__ == "__main__":
    print("═" * 55)
    print("  سازاندنی داتابەیسی سیستەمی کارگەی ئاو")
    print("═" * 55)
    
    ok = initialize_database()
    
    if ok:
        version = get_system_meta("schema_version")
        factory = get_system_meta("factory_name")
        init_time = get_system_meta("initialized_at")
        
        print(f"\n✓ داتابەیسەکە بە سەرکەوتووی دروست کرا")
        print(f"  📁 شوێن     : {DATABASE_PATH}")
        print(f"  🏭 کارگە  : {factory}")
        print(f"  🔢 وەشان    : {version}")
        print(f"  🕐 کات      : {init_time}")
        
        # پشتڕاستکردنەوەی جۆرەکانی خەرجی
        cats = fetch_all("SELECT name FROM expense_categories ORDER BY id")
        print(f"\n  📋 جۆرەکانی خەرجی ({len(cats)} جۆر):")
        for cat in cats:
            print(f"     • {cat['name']}")
        
        print("\n═" * 55)
        print("  سازاندن تەواو بوو. ئێستا دەتوانیت main.py بەکاربێنیت.")
        print("═" * 55)
    else:
        print("\n✗ هەڵە! داتابەیسەکە سازران شکستی هێنا.")
        print("  تکایە factory_system.log بپشکنە.")