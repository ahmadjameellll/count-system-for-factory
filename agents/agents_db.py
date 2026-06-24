"""
agents/agents_db.py — چینی لۆجیکی کارەکانی وەکیلەکان
=========================================================
سیستەمی ئەکاونتینگی کارگەی ئاوی بوتڵکراو

ئەم فایلە بەتەنها خاوەنی هەموو مامەڵەکانی وەکیلەکانە.
هیچ UI کۆد لێرەدا نییە. هیچ مامەڵەیەکی HR یان خەرجی لێرەدا نییە.

قانوونی باڵانس:
    باڵانس > 0  →  وەکیلەکە قەرزداری کارگەیە (پارەی دراو پێویستە)
    باڵانس < 0  →  کارگەکە قەرزداری وەکیلەکەیە (زیادەپردا)
    باڵانس = 0  →  سەرەتای ژماری

جۆرەکانی مامەڵە:
    SALE        →  کارگەکە مەواد فرۆشت، وەکیلەکە قەرزدار دەبێت   (+balance)
    CREDIT      →  وەکیلەکە پارەی دا، قەرزەکەی کەمتر دەبێت         (-balance)
    DEBIT       →  کارگەکە پارەی گەڕاندەوە / زیادەپرد              (+balance)
    ADJUSTMENT  →  چاکسازیی ئەکاونتێک (تەنها بۆ بەرپرسی)            (±balance)
"""

import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
from typing import Optional

# تەنها لە database.py هاوردە دەکرێت — هەرگیز ڕاستەوخۆ sqlite3 نییە
from database import (
    db_transaction,
    fetch_all,
    fetch_one,
    to_decimal,
)

logger = logging.getLogger("agents_db")

# ──────────────────────────────────────────────────────
# کلاسی هەڵەکانی تایبەت
# ──────────────────────────────────────────────────────

class AgentNotFoundError(Exception):
    """دەنرخێت کاتێک وەکیلێک بە ئای‌دی نەدۆزرایەوە."""
    pass

class DuplicateAgentError(Exception):
    """دەنرخێت کاتێک ناوێکی وەکیل پێشتر تۆمارکراوە."""
    pass

class InvalidAmountError(Exception):
    """دەنرخێت کاتێک مەبەڵەغ سفر یان نەرێنییە."""
    pass

class AgentInactiveError(Exception):
    """دەنرخێت کاتێک مامەڵە بۆ وەکیلێکی ناچالاک ئەنجام دەدرێت."""
    pass


# ──────────────────────────────────────────────────────
# کلاسی نموونەی وەکیل — ناو بۆ دوورخستنەوەی dict خام
# ──────────────────────────────────────────────────────

class Agent:
    """نموونەی وەکیلێک بەهەموو زانیارییەکانیەوە."""

    __slots__ = (
        "id", "name", "phone", "address",
        "balance", "notes", "is_active",
        "created_at", "updated_at",
    )

    def __init__(self, row: dict):
        self.id         = row["id"]
        self.name       = row["name"]
        self.phone      = row.get("phone") or ""
        self.address    = row.get("address") or ""
        self.balance    = to_decimal(row["balance"])
        self.notes      = row.get("notes") or ""
        self.is_active  = bool(row["is_active"])
        self.created_at = row.get("created_at", "")
        self.updated_at = row.get("updated_at", "")

    @property
    def balance_label(self) -> str:
        """وەسفی کوردیی باڵانسەکە دەگەڕێنێتەوە."""
        if self.balance > 0:
            return "قەرزدار"          # وەکیلەکە قەرزداری کارگەیە
        elif self.balance < 0:
            return "زیادەپرد"         # کارگەکە زیادەپردی دراوە
        return "سەرەتا"

    def __repr__(self):
        return f"<Agent id={self.id} name='{self.name}' balance={self.balance}>"


class LedgerEntry:
    """نموونەی تۆماری لێجەر."""

    __slots__ = (
        "id", "agent_id", "txn_type", "amount",
        "description", "balance_after", "txn_date",
        "created_at", "recorded_by",
    )

    # وەرگێڕانی جۆری مامەڵە بۆ کوردی
    TXN_TYPE_LABELS = {
        "SALE":       "فرۆشتن",
        "CREDIT":     "پارەی دراو",
        "DEBIT":      "گەڕانەوەی پارە",
        "ADJUSTMENT": "چاکسازی",
    }

    def __init__(self, row: dict):
        self.id           = row["id"]
        self.agent_id     = row["agent_id"]
        self.txn_type     = row["txn_type"]
        self.amount       = to_decimal(row["amount"])
        self.description  = row["description"]
        self.balance_after= to_decimal(row["balance_after"])
        self.txn_date     = row["txn_date"]
        self.created_at   = row.get("created_at", "")
        self.recorded_by  = row.get("recorded_by", "سیستەم")

    @property
    def txn_type_label(self) -> str:
        return self.TXN_TYPE_LABELS.get(self.txn_type, self.txn_type)


# ──────────────────────────────────────────────────────
# فانکشنەکانی CRUD — وەکیل
# ──────────────────────────────────────────────────────

def create_agent(
    name: str,
    phone: str = "",
    address: str = "",
    notes: str = "",
    opening_balance: float = 0.0,
) -> Agent:
    """
    وەکیلێکی نوێ تۆمار دەکات.

    ئەگەر opening_balance != 0، تۆماری لێجەر بۆ "باڵانسی دەستپێک" دروست دەکات.

    Raises:
        DuplicateAgentError: ئەگەر ناوەکە پێشتر تۆمارکراوە
        ValueError: ئەگەر ناوەکە بەتاڵ بێت
    """
    name = name.strip()
    if not name:
        raise ValueError("ناوی وەکیل نابێت بەتاڵ بێت")

    # پشتڕاستکردنەوەی نەبوونی ناوی دووبارە
    existing = fetch_one(
        "SELECT id FROM agents WHERE name = ? COLLATE NOCASE", (name,)
    )
    if existing:
        raise DuplicateAgentError(f"ناوی «{name}» پێشتر تۆمارکراوە")

    ob = to_decimal(opening_balance)

    with db_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO agents (name, phone, address, notes, balance)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, phone.strip(), address.strip(), notes.strip(), float(ob)),
        )
        new_id = cursor.lastrowid

        # ئەگەر باڵانسی دەستپێک هەبوو، تۆماری لێجەر دروست بکە
        if ob != Decimal("0"):
            txn_type = "DEBIT" if ob > 0 else "CREDIT"
            conn.execute(
                """
                INSERT INTO agent_ledger
                    (agent_id, txn_type, amount, description, balance_after, recorded_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id,
                    txn_type,
                    float(abs(ob)),
                    "باڵانسی دەستپێک",
                    float(ob),
                    "سیستەم",
                ),
            )

    logger.info("وەکیلی نوێ تۆمارکرا: id=%s name='%s'", new_id, name)
    return get_agent_by_id(new_id)


def get_agent_by_id(agent_id: int) -> Agent:
    """
    وەکیلێک بە ئای‌دی دەگەڕێنێتەوە.

    Raises:
        AgentNotFoundError: ئەگەر نەدۆزرایەوە
    """
    row = fetch_one("SELECT * FROM agents WHERE id = ?", (agent_id,))
    if not row:
        raise AgentNotFoundError(f"وەکیلی ژمارە {agent_id} نەدۆزرایەوە")
    return Agent(row)


def get_all_agents(include_inactive: bool = False) -> list[Agent]:
    """
    لیستی هەموو وەکیلەکان دەگەڕێنێتەوە.

    Args:
        include_inactive: ئەگەر True بێت، وەکیلە ناچالاکەکانیش دەهێنێت
    """
    if include_inactive:
        rows = fetch_all("SELECT * FROM agents ORDER BY name COLLATE NOCASE")
    else:
        rows = fetch_all(
            "SELECT * FROM agents WHERE is_active = 1 ORDER BY name COLLATE NOCASE"
        )
    return [Agent(r) for r in rows]


def update_agent(
    agent_id: int,
    name: Optional[str] = None,
    phone: Optional[str] = None,
    address: Optional[str] = None,
    notes: Optional[str] = None,
) -> Agent:
    """
    زانیاری بنەڕەتیی وەکیلێک دەگۆڕێت (باڵانس لێرەدا ناگۆڕێت).

    Raises:
        AgentNotFoundError: ئەگەر نەدۆزرایەوە
        DuplicateAgentError: ئەگەر ناوی نوێ پێشتر تۆمارکراوە
    """
    agent = get_agent_by_id(agent_id)  # پشتڕاستکردنەوەی بوون

    new_name = name.strip() if name else agent.name
    if new_name != agent.name:
        existing = fetch_one(
            "SELECT id FROM agents WHERE name = ? COLLATE NOCASE AND id != ?",
            (new_name, agent_id),
        )
        if existing:
            raise DuplicateAgentError(f"ناوی «{new_name}» پێشتر تۆمارکراوە")

    with db_transaction() as conn:
        conn.execute(
            """
            UPDATE agents
            SET name       = ?,
                phone      = ?,
                address    = ?,
                notes      = ?,
                updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime')
            WHERE id = ?
            """,
            (
                new_name,
                (phone or agent.phone).strip(),
                (address or agent.address).strip(),
                (notes or agent.notes).strip(),
                agent_id,
            ),
        )

    logger.info("زانیاری وەکیل نوێکرایەوە: id=%s", agent_id)
    return get_agent_by_id(agent_id)


def deactivate_agent(agent_id: int) -> bool:
    """
    وەکیلێک ناچالاک دەکات (ڕەشکردنەوەی نەرم).
    تۆمارەکان ناگوازرێنەوە — تەنها is_active = 0 دەبێت.

    Raises:
        AgentNotFoundError: ئەگەر نەدۆزرایەوە
    """
    agent = get_agent_by_id(agent_id)

    with db_transaction() as conn:
        conn.execute(
            """
            UPDATE agents
            SET is_active  = 0,
                updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime')
            WHERE id = ?
            """,
            (agent_id,),
        )

    logger.warning("وەکیل ناچالاک کرا: id=%s name='%s'", agent_id, agent.name)
    return True


def reactivate_agent(agent_id: int) -> bool:
    """وەکیلێکی ناچالاک دووبارە چالاک دەکاتەوە."""
    with db_transaction() as conn:
        conn.execute(
            """
            UPDATE agents SET is_active = 1,
                updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime')
            WHERE id = ?
            """,
            (agent_id,),
        )
    logger.info("وەکیل دووبارە چالاک کرایەوە: id=%s", agent_id)
    return True


# ──────────────────────────────────────────────────────
# فانکشنەکانی لێجەر — دڵی سیستەم
# ──────────────────────────────────────────────────────

def _post_ledger_entry(
    conn,
    agent_id: int,
    txn_type: str,
    amount: Decimal,
    description: str,
    new_balance: Decimal,
    recorded_by: str = "سیستەم",
) -> int:
    """
    تۆماری لێجەر لە ناوخۆی مامەڵەیەکدا دەنووسێت.
    تەنها لەناوی ئەم مۆدیوڵەدا بەکاردێت (private).
    """
    cursor = conn.execute(
        """
        INSERT INTO agent_ledger
            (agent_id, txn_type, amount, description, balance_after, recorded_by)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            agent_id,
            txn_type,
            float(amount),
            description,
            float(new_balance),
            recorded_by,
        ),
    )
    return cursor.lastrowid


def record_sale(
    agent_id: int,
    amount: float,
    description: str,
    txn_date: Optional[str] = None,
    recorded_by: str = "سیستەم",
) -> LedgerEntry:
    """
    فرۆشتنێک تۆمار دەکات: وەکیلەکە مادەی وەرگرت، قەرزەکەی زیادتر دەبێت.
    باڵانس زیاد دەبێت (+).

    Args:
        agent_id:    ئای‌دیی وەکیل
        amount:      بەهای فرۆشتن بە د.ع
        description: وەسفی فرۆشتن
        txn_date:    بەرواری مامەڵە (YYYY-MM-DD) — بەتاڵ بێت ئەمرۆ دەبێت
        recorded_by: ناوی تۆمارکەر

    Raises:
        AgentNotFoundError, AgentInactiveError, InvalidAmountError
    """
    amt = to_decimal(amount)
    if amt <= 0:
        raise InvalidAmountError("بەهای فرۆشتن دەبێت لە سفر زیاتر بێت")

    agent = get_agent_by_id(agent_id)
    if not agent.is_active:
        raise AgentInactiveError(f"وەکیلی «{agent.name}» ناچالاکە")

    new_balance = agent.balance + amt
    date_val = txn_date or datetime.now().strftime("%Y-%m-%d")

    with db_transaction() as conn:
        # نوێکردنەوەی باڵانسی وەکیل
        conn.execute(
            "UPDATE agents SET balance = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime') WHERE id = ?",
            (float(new_balance), agent_id),
        )
        # نووسینی تۆماری لێجەر
        entry_id = _post_ledger_entry(
            conn, agent_id, "SALE", amt, description, new_balance, recorded_by
        )
        # گۆڕینی بەروار ئەگەر دیاریکرابوو
        if txn_date:
            conn.execute(
                "UPDATE agent_ledger SET txn_date = ? WHERE id = ?",
                (txn_date, entry_id),
            )

    logger.info(
        "فرۆشتن تۆمارکرا: agent_id=%s amount=%s new_balance=%s",
        agent_id, amt, new_balance,
    )
    row = fetch_one("SELECT * FROM agent_ledger WHERE id = ?", (entry_id,))
    return LedgerEntry(row)


def record_payment(
    agent_id: int,
    amount: float,
    description: str = "پارەی دراو",
    txn_date: Optional[str] = None,
    recorded_by: str = "سیستەم",
) -> LedgerEntry:
    """
    پارەدانێک تۆمار دەکات: وەکیلەکە پارەی دا، قەرزەکەی کەمتر دەبێت.
    باڵانس کەم دەبێت (-).

    Raises:
        AgentNotFoundError, AgentInactiveError, InvalidAmountError
    """
    amt = to_decimal(amount)
    if amt <= 0:
        raise InvalidAmountError("بەهای پارەدان دەبێت لە سفر زیاتر بێت")

    agent = get_agent_by_id(agent_id)
    if not agent.is_active:
        raise AgentInactiveError(f"وەکیلی «{agent.name}» ناچالاکە")

    new_balance = agent.balance - amt
    date_val = txn_date or datetime.now().strftime("%Y-%m-%d")

    with db_transaction() as conn:
        conn.execute(
            "UPDATE agents SET balance = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime') WHERE id = ?",
            (float(new_balance), agent_id),
        )
        entry_id = _post_ledger_entry(
            conn, agent_id, "CREDIT", amt, description, new_balance, recorded_by
        )
        if txn_date:
            conn.execute(
                "UPDATE agent_ledger SET txn_date = ? WHERE id = ?",
                (txn_date, entry_id),
            )

    logger.info(
        "پارەدان تۆمارکرا: agent_id=%s amount=%s new_balance=%s",
        agent_id, amt, new_balance,
    )
    row = fetch_one("SELECT * FROM agent_ledger WHERE id = ?", (entry_id,))
    return LedgerEntry(row)


def record_adjustment(
    agent_id: int,
    amount: float,
    description: str,
    is_positive: bool = True,
    recorded_by: str = "بەرپرسی ئەکاونت",
) -> LedgerEntry:
    """
    چاکسازیی ئەکاونت تۆمار دەکات (تەنها بۆ بەرپرسان).

    Args:
        is_positive: True=باڵانس زیاد دەبێت، False=باڵانس کەم دەبێت
    """
    amt = to_decimal(abs(amount))
    if amt <= 0:
        raise InvalidAmountError("بەهای چاکسازی دەبێت لە سفر زیاتر بێت")

    agent = get_agent_by_id(agent_id)
    new_balance = agent.balance + amt if is_positive else agent.balance - amt

    with db_transaction() as conn:
        conn.execute(
            "UPDATE agents SET balance = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime') WHERE id = ?",
            (float(new_balance), agent_id),
        )
        entry_id = _post_ledger_entry(
            conn, agent_id, "ADJUSTMENT", amt, description, new_balance, recorded_by
        )

    logger.warning(
        "چاکسازی ئەکاونت: agent_id=%s amount=%s is_positive=%s",
        agent_id, amt, is_positive,
    )
    row = fetch_one("SELECT * FROM agent_ledger WHERE id = ?", (entry_id,))
    return LedgerEntry(row)


# ──────────────────────────────────────────────────────
# فانکشنەکانی خوێندنەوەی لێجەر
# ──────────────────────────────────────────────────────

def get_ledger_for_agent(
    agent_id: int,
    limit: int = 100,
    txn_type_filter: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> list[LedgerEntry]:
    """
    مێژووی لێجەری وەکیلێک دەگەڕێنێتەوە.

    Args:
        agent_id:         ئای‌دیی وەکیل
        limit:            زۆرترین ژمارەی ئەنجام
        txn_type_filter:  فلتەر بەپێی جۆر (SALE/CREDIT/DEBIT/ADJUSTMENT)
        date_from:        لە بەروار (YYYY-MM-DD)
        date_to:          بۆ بەروار (YYYY-MM-DD)
    """
    query = "SELECT * FROM agent_ledger WHERE agent_id = ?"
    params: list = [agent_id]

    if txn_type_filter:
        query += " AND txn_type = ?"
        params.append(txn_type_filter)
    if date_from:
        query += " AND txn_date >= ?"
        params.append(date_from)
    if date_to:
        query += " AND txn_date <= ?"
        params.append(date_to)

    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)

    rows = fetch_all(query, tuple(params))
    return [LedgerEntry(r) for r in rows]


def get_agent_statement(agent_id: int) -> dict:
    """
    کارتی وەکیلێک بەهەموو ئامارەکانیدا دەگەڕێنێتەوە.
    بۆ نمایشدانی لەسەر UI و PDF بەکاردێت.
    """
    agent = get_agent_by_id(agent_id)

    stats = fetch_one(
        """
        SELECT
            COALESCE(SUM(CASE WHEN txn_type = 'SALE'   THEN amount ELSE 0 END), 0) AS total_sales,
            COALESCE(SUM(CASE WHEN txn_type = 'CREDIT' THEN amount ELSE 0 END), 0) AS total_payments,
            COALESCE(SUM(CASE WHEN txn_type = 'DEBIT'  THEN amount ELSE 0 END), 0) AS total_debits,
            COUNT(*) AS total_transactions,
            MIN(txn_date) AS first_txn_date,
            MAX(txn_date) AS last_txn_date
        FROM agent_ledger
        WHERE agent_id = ?
        """,
        (agent_id,),
    )

    return {
        "agent":             agent,
        "total_sales":       to_decimal(stats["total_sales"]),
        "total_payments":    to_decimal(stats["total_payments"]),
        "total_debits":      to_decimal(stats["total_debits"]),
        "total_transactions":stats["total_transactions"],
        "first_txn_date":    stats["first_txn_date"] or "—",
        "last_txn_date":     stats["last_txn_date"] or "—",
        "current_balance":   agent.balance,
    }


def get_all_agents_summary() -> list[dict]:
    """
    خولاسەی هەموو وەکیلەکان بۆ نمایشدانی لیستی گشتی.
    """
    return fetch_all(
        """
        SELECT
            a.id,
            a.name,
            a.phone,
            a.balance,
            a.is_active,
            COUNT(al.id)        AS txn_count,
            MAX(al.txn_date)    AS last_txn_date,
            COALESCE(SUM(CASE WHEN al.txn_type = 'SALE'   THEN al.amount ELSE 0 END), 0) AS total_sales,
            COALESCE(SUM(CASE WHEN al.txn_type = 'CREDIT' THEN al.amount ELSE 0 END), 0) AS total_paid
        FROM agents a
        LEFT JOIN agent_ledger al ON al.agent_id = a.id
        WHERE a.is_active = 1
        GROUP BY a.id
        ORDER BY ABS(a.balance) DESC, a.name COLLATE NOCASE
        """
    )


def get_total_outstanding_balance() -> Decimal:
    """
    کۆی باڵانسی هەموو وەکیلە چالاکەکان دەگەڕێنێتەوە.
    ئەگەر نەرێنی بوو: کارگەکە کۆی پارەی قەرزدارە.
    ئەگەر ئەرێنی بوو: وەکیلەکان کۆی قەرزدارن.
    """
    row = fetch_one(
        "SELECT COALESCE(SUM(balance), 0) AS total FROM agents WHERE is_active = 1"
    )
    return to_decimal(row["total"] if row else 0)


def search_agents(keyword: str) -> list[Agent]:
    """
    وەکیل بەپێی ناو یان ژمارەی تەلەفۆن دەگەڕێنێتەوە.
    """
    kw = f"%{keyword.strip()}%"
    rows = fetch_all(
        """
        SELECT * FROM agents
        WHERE is_active = 1
          AND (name LIKE ? COLLATE NOCASE OR phone LIKE ?)
        ORDER BY name COLLATE NOCASE
        """,
        (kw, kw),
    )
    return [Agent(r) for r in rows]


def delete_ledger_entry(entry_id: int, agent_id: int) -> bool:
    """
    تۆماری لێجەرێک دەسڕێتەوە و باڵانسی وەکیلەکەش گۆڕانکاری دەکات.

    ئەم ئەنجامدانە خەتەرناکە — تەنها بۆ تاسەی داخڵکردنی هەڵە بەکاردێت.
    مامەڵەی ئاتۆمیک: یان هەردووکیان دەگۆڕێت یان هیچیان.
    """
    # بیستنی تۆمارەکە
    entry_row = fetch_one(
        "SELECT * FROM agent_ledger WHERE id = ? AND agent_id = ?",
        (entry_id, agent_id),
    )
    if not entry_row:
        raise AgentNotFoundError(f"تۆماری لێجەری ژمارە {entry_id} نەدۆزرایەوە")

    entry   = LedgerEntry(entry_row)
    agent   = get_agent_by_id(agent_id)

    # پێچەوانەکردنەوەی کاریگەری باڵانس
    if entry.txn_type in ("SALE", "DEBIT"):
        # باڵانس کەم دەبێت (پێچەوانەی زیادکردن)
        reversed_balance = agent.balance - entry.amount
    else:
        # CREDIT / ADJUSTMENT — باڵانس زیاد دەبێت
        reversed_balance = agent.balance + entry.amount

    with db_transaction() as conn:
        conn.execute("DELETE FROM agent_ledger WHERE id = ?", (entry_id,))
        conn.execute(
            "UPDATE agents SET balance = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S','now','localtime') WHERE id = ?",
            (float(reversed_balance), agent_id),
        )

    logger.warning(
        "تۆماری لێجەر سڕایەوە: entry_id=%s agent_id=%s amount=%s",
        entry_id, agent_id, entry.amount,
    )
    return True
