"""
agents/agents_ui.py — ڕووکاری کوردیی مۆدیوڵی وەکیلەکان
==========================================================
سیستەمی ئەکاونتینگی کارگەی ئاوی بوتڵکراو

تایبەتمەندییەکان:
  • لیستی هەموو وەکیلەکان لەگەڵ باڵانس و رەنگبەندی حاڵەت
  • زیادکردن / دەستکاریکردن / ناچالاک‌کردن (ڕەشکردنەوەی نەرم)
  • تۆمارکردنی فرۆشتن و پارەدان
  • لێجەری تەواوی مامەڵەکان بۆ هەر وەکیل
  • گەڕان بە ناو و تەلەفۆن
  • UI-ی RTL بۆ کوردیی سۆرانی
"""

import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from decimal import Decimal
from datetime import datetime
from typing import Optional
import threading

# هاوردەکردن لە لایەی داتابەیس — هەرگیز ڕاستەوخۆ sqlite3 نییە
from agents.agents_db import (
    create_agent,
    get_all_agents,
    get_all_agents_summary,
    get_agent_by_id,
    update_agent,
    deactivate_agent,
    reactivate_agent,
    record_sale,
    record_payment,
    record_adjustment,
    get_ledger_for_agent,
    get_agent_statement,
    get_total_outstanding_balance,
    search_agents,
    delete_ledger_entry,
    Agent,
    AgentNotFoundError,
    DuplicateAgentError,
    InvalidAmountError,
    AgentInactiveError,
)
from database import format_iqd, to_decimal
from tkinter import filedialog

# ──────────────────────────────────────────────────────
# پاڵێوەری رەنگ و ستایل
# ──────────────────────────────────────────────────────

COLORS = {
    "bg_main":       "#1a1a2e",
    "bg_card":       "#16213e",
    "bg_sidebar":    "#0f3460",
    "accent_blue":   "#533483",
    "accent_teal":   "#0d7377",
    "positive":      "#2ecc71",   # قەرزدار (وەکیل دەیدات)
    "negative":      "#e74c3c",   # زیادەپرد (کارگە دەداتەوە)
    "neutral":       "#95a5a6",
    "text_primary":  "#ecf0f1",
    "text_secondary":"#bdc3c7",
    "text_muted":    "#7f8c8d",
    "border":        "#2c3e50",
    "row_odd":       "#1e2a3a",
    "row_even":      "#16213e",
    "row_selected":  "#533483",
    "sale_color":    "#e67e22",   # فرۆشتن — نارەنجی
    "credit_color":  "#27ae60",   # پارەی دراو — سەوز
    "debit_color":   "#e74c3c",   # گەڕانەوەی پارە — سووری
    "adj_color":     "#8e44ad",   # چاکسازی — مۆر
}

FONT_REGULAR = ("Segoe UI", 11)
FONT_BOLD    = ("Segoe UI", 11, "bold")
FONT_LARGE   = ("Segoe UI", 14, "bold")
FONT_TITLE   = ("Segoe UI", 18, "bold")
FONT_MONO    = ("Consolas", 11)

# بۆ پشتڕاستکردنەوەی کاری RTL
def rtl(text: str) -> str:
    """نیشانەی RLM بۆ دەستپێکی تێکستی کوردی زیاد دەکات."""
    return "\u200f" + text


def format_balance_colored(balance) -> tuple[str, str]:
    """
    (تێکستی فۆرماتکراو، رەنگ) دەگەڕێنێتەوە بەپێی باڵانس.
    """
    b = to_decimal(balance)
    if b > 0:
        return (f"{b:,.0f} د.ع", COLORS["positive"])
    elif b < 0:
        return (f"{abs(b):,.0f} د.ع ←", COLORS["negative"])
    return ("0 د.ع", COLORS["neutral"])


# ──────────────────────────────────────────────────────
# ویجەتی یارمەتیدەر — فیلدی داخڵکردنی کوردی
# ──────────────────────────────────────────────────────

class KurdishEntry(ctk.CTkEntry):
    """
    CTkEntry پەرەپێدراو بۆ تێکستی کوردی.
    justify=right و placeholder تایبەتی خۆی هەیە.
    """
    def __init__(self, master, placeholder="", width=220, **kw):
        super().__init__(
            master,
            placeholder_text=placeholder,
            width=width,
            justify="right",
            font=FONT_REGULAR,
            fg_color=COLORS["bg_main"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            placeholder_text_color=COLORS["text_muted"],
            **kw,
        )


class KurdishLabel(ctk.CTkLabel):
    """لەیبڵی ستاندارد بۆ UI-ی کوردی."""
    def __init__(self, master, text="", size=11, bold=False, color=None, **kw):
        font = ("Segoe UI", size, "bold") if bold else ("Segoe UI", size)
        super().__init__(
            master,
            text=rtl(text),
            font=font,
            text_color=color or COLORS["text_primary"],
            **kw,
        )


class SectionHeader(ctk.CTkFrame):
    """هێڵی سەرپەرشتی بخش — پاڵێوراو."""
    def __init__(self, master, title: str, **kw):
        super().__init__(
            master,
            fg_color=COLORS["bg_sidebar"],
            corner_radius=8,
            height=40,
            **kw,
        )
        self.pack_propagate(False)
        ctk.CTkLabel(
            self,
            text=rtl(title),
            font=FONT_LARGE,
            text_color=COLORS["text_primary"],
        ).pack(side="right", padx=16, pady=8)


# ──────────────────────────────────────────────────────
# دیالۆگی زیادکردن / دەستکاریکردنی وەکیل
# ──────────────────────────────────────────────────────

class AgentFormDialog(ctk.CTkToplevel):
    """
    فۆرمی زیادکردن یان دەستکاریکردنی وەکیل.
    ئەگەر agent_id دیاریکرابێت: حاڵەتی دەستکاریکردن.
    ئەگەر None بێت: حاڵەتی زیادکردنی نوێ.
    """

    def __init__(self, parent, on_success_callback, agent_id: Optional[int] = None):
        super().__init__(parent)
        self.parent           = parent
        self.on_success       = on_success_callback
        self.agent_id         = agent_id
        self.is_edit          = agent_id is not None

        title = "دەستکاریکردنی وەکیل" if self.is_edit else "زیادکردنی وەکیلی نوێ"
        self.title(rtl(title))
        self.geometry("480x480")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_card"])
        self.grab_set()  # modal
        self.focus()

        self._build_ui()

        if self.is_edit:
            self._load_agent_data()

    def _build_ui(self):
        # ─── سەرباری ──────────────────────────────────
        header = ctk.CTkFrame(self, fg_color=COLORS["bg_sidebar"], corner_radius=0, height=55)
        header.pack(fill="x")
        header.pack_propagate(False)
        title_text = "✏️  دەستکاریکردنی وەکیل" if self.is_edit else "➕  زیادکردنی وەکیلی نوێ"
        ctk.CTkLabel(
            header, text=rtl(title_text),
            font=FONT_LARGE, text_color=COLORS["text_primary"],
        ).pack(side="right", padx=20, pady=14)

        # ─── ناوەڕۆک ──────────────────────────────────
        body = ctk.CTkFrame(self, fg_color=COLORS["bg_card"])
        body.pack(fill="both", expand=True, padx=24, pady=16)

        def field_row(parent, label, placeholder, is_required=False):
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", pady=6)
            req = "  *" if is_required else ""
            ctk.CTkLabel(
                row, text=rtl(label + req),
                font=FONT_REGULAR,
                text_color=COLORS["text_secondary"],
                width=120, anchor="e",
            ).pack(side="right")
            entry = KurdishEntry(row, placeholder=placeholder, width=280)
            entry.pack(side="right", padx=(0, 10))
            return entry

        self.name_entry    = field_row(body, "ناوی وەکیل",    "ناوی تەواو",          is_required=True)
        self.phone_entry   = field_row(body, "ژمارەی تەلەفۆن", "07xx xxx xxxx")
        self.address_entry = field_row(body, "ناونیشان",        "شار — شوێن")
        self.notes_entry   = field_row(body, "تێبینی",          "هەر تێبینییەک...")

        # باڵانسی دەستپێک — تەنها لە حاڵەتی نوێ پیشاندەدرێت
        if not self.is_edit:
            self.balance_entry = field_row(body, "باڵانسی دەستپێک", "0  (بەتاڵ بهێڵە بۆ سفر)")
        else:
            self.balance_entry = None

        # ─── دوگمەکان ─────────────────────────────────
        btn_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_card"])
        btn_frame.pack(fill="x", padx=24, pady=(0, 20))

        ctk.CTkButton(
            btn_frame,
            text=rtl("پاشگەزبوونەوە"),
            width=120,
            fg_color=COLORS["border"],
            hover_color=COLORS["text_muted"],
            font=FONT_REGULAR,
            command=self.destroy,
        ).pack(side="left")

        save_text = "نوێکردنەوە ✓" if self.is_edit else "تۆمارکردن ✓"
        ctk.CTkButton(
            btn_frame,
            text=rtl(save_text),
            width=160,
            fg_color=COLORS["accent_teal"],
            hover_color="#0a5c60",
            font=FONT_BOLD,
            command=self._save,
        ).pack(side="right")

    def _load_agent_data(self):
        """داتای وەکیلی هەیە بار دەکات بۆ فیلدەکان."""
        try:
            agent = get_agent_by_id(self.agent_id)
            self.name_entry.delete(0, "end"); self.name_entry.insert(0, agent.name)
            self.phone_entry.delete(0, "end"); self.phone_entry.insert(0, agent.phone)
            self.address_entry.delete(0, "end"); self.address_entry.insert(0, agent.address)
            self.notes_entry.delete(0, "end"); self.notes_entry.insert(0, agent.notes)
        except AgentNotFoundError as e:
            messagebox.showerror("هەڵە", str(e), parent=self)
            self.destroy()

    def _save(self):
        name    = self.name_entry.get().strip()
        phone   = self.phone_entry.get().strip()
        address = self.address_entry.get().strip()
        notes   = self.notes_entry.get().strip()

        if not name:
            messagebox.showwarning("تێبینی", rtl("تکایە ناوی وەکیل بنووسە"), parent=self)
            self.name_entry.focus()
            return

        try:
            if self.is_edit:
                update_agent(self.agent_id, name=name, phone=phone, address=address, notes=notes)
                msg = f"زانیاری «{name}» نوێکرایەوە"
            else:
                balance_raw = self.balance_entry.get().strip() if self.balance_entry else "0"
                opening_bal = float(balance_raw.replace(",", "") or "0")
                create_agent(name, phone=phone, address=address, notes=notes, opening_balance=opening_bal)
                msg = f"وەکیلی «{name}» تۆمارکرا"

            self.destroy()
            self.on_success(msg)

        except DuplicateAgentError:
            messagebox.showerror("هەڵە", rtl(f"ناوی «{name}» پێشتر تۆمارکراوە"), parent=self)
        except ValueError:
            messagebox.showerror("هەڵە", rtl("باڵانسی دەستپێک دەبێت ژمارە بێت"), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵەی سیستەم", str(e), parent=self)


# ──────────────────────────────────────────────────────
# دیالۆگی تۆمارکردنی مامەڵە
# ──────────────────────────────────────────────────────

class TransactionDialog(ctk.CTkToplevel):
    """
    فۆرمی تۆمارکردنی مامەڵە بۆ وەکیلێکی دیاریکراو.
    txn_type: 'SALE' | 'CREDIT' | 'ADJUSTMENT'
    """

    TXN_TITLES = {
        "SALE":       ("🛒  تۆمارکردنی فرۆشتن",       COLORS["sale_color"]),
        "CREDIT":     ("💵  تۆمارکردنی پارەی دراو",    COLORS["credit_color"]),
        "ADJUSTMENT": ("⚖️  چاکسازیی ئەکاونت",         COLORS["adj_color"]),
    }

    def __init__(self, parent, agent: Agent, txn_type: str, on_success_callback):
        super().__init__(parent)
        self.agent       = agent
        self.txn_type    = txn_type
        self.on_success  = on_success_callback

        title_text, accent = self.TXN_TITLES.get(txn_type, ("مامەڵە", COLORS["accent_blue"]))
        self.accent = accent
        self.title(rtl(title_text))
        self.geometry("460x420")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_card"])
        self.grab_set()
        self.focus()

        self._build_ui(title_text, accent)

    def _build_ui(self, title_text, accent):
        # ─── سەرباری ──────────────────────────────────
        header = ctk.CTkFrame(self, fg_color=accent, corner_radius=0, height=55)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkLabel(
            header, text=rtl(title_text),
            font=FONT_LARGE, text_color="white",
        ).pack(side="right", padx=20)

        # ناوی وەکیل
        info = ctk.CTkFrame(self, fg_color=COLORS["bg_main"], corner_radius=0, height=40)
        info.pack(fill="x")
        info.pack_propagate(False)
        bal_text, bal_color = format_balance_colored(self.agent.balance)
        ctk.CTkLabel(
            info,
            text=rtl(f"باڵانسی ئێستا:  {bal_text}"),
            font=FONT_REGULAR,
            text_color=bal_color,
        ).pack(side="right", padx=20)
        ctk.CTkLabel(
            info,
            text=rtl(f"وەکیل:  {self.agent.name}"),
            font=FONT_BOLD,
            text_color=COLORS["text_primary"],
        ).pack(side="left", padx=20)

        body = ctk.CTkFrame(self, fg_color=COLORS["bg_card"])
        body.pack(fill="both", expand=True, padx=24, pady=16)

        # مەبەڵەغ
        ctk.CTkLabel(body, text=rtl("مەبەڵەغ (د.ع)  *"), font=FONT_REGULAR,
                     text_color=COLORS["text_secondary"], anchor="e").pack(anchor="e")
        self.amount_entry = KurdishEntry(body, placeholder="نموونە:  1,500,000", width=380)
        self.amount_entry.pack(anchor="e", pady=(2, 12))

        # وەسف
        ctk.CTkLabel(body, text=rtl("وەسف  *"), font=FONT_REGULAR,
                     text_color=COLORS["text_secondary"], anchor="e").pack(anchor="e")
        default_desc = {
            "SALE":       "فرۆشتنی ئاوی بوتڵکراو",
            "CREDIT":     "پارەی نقدی دراو",
            "ADJUSTMENT": "چاکسازیی ئەکاونت",
        }.get(self.txn_type, "")
        self.desc_entry = KurdishEntry(body, placeholder=default_desc, width=380)
        self.desc_entry.pack(anchor="e", pady=(2, 12))

        # بەروار
        ctk.CTkLabel(body, text=rtl("بەروار"), font=FONT_REGULAR,
                     text_color=COLORS["text_secondary"], anchor="e").pack(anchor="e")
        self.date_entry = KurdishEntry(body, placeholder=datetime.now().strftime("%Y-%m-%d"), width=380)
        self.date_entry.pack(anchor="e", pady=(2, 12))

        # چاکسازی: ئاراستەی باڵانس
        if self.txn_type == "ADJUSTMENT":
            self.adj_var = tk.BooleanVar(value=True)
            adj_frame = ctk.CTkFrame(body, fg_color="transparent")
            adj_frame.pack(anchor="e", pady=4)
            ctk.CTkLabel(adj_frame, text=rtl("باڵانس زیاد دەبێت؟"),
                         font=FONT_REGULAR, text_color=COLORS["text_secondary"]).pack(side="right", padx=8)
            ctk.CTkCheckBox(
                adj_frame, text="", variable=self.adj_var,
                fg_color=COLORS["accent_teal"], width=24,
            ).pack(side="right")

        # دوگمەکان
        btn_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_card"])
        btn_frame.pack(fill="x", padx=24, pady=(0, 20))
        ctk.CTkButton(btn_frame, text=rtl("پاشگەزبوونەوە"), width=120,
                      fg_color=COLORS["border"], hover_color=COLORS["text_muted"],
                      command=self.destroy).pack(side="left")
        ctk.CTkButton(btn_frame, text=rtl("تۆمارکردن ✓"), width=160,
                      fg_color=accent, hover_color=accent,
                      font=FONT_BOLD, command=self._save).pack(side="right")

    def _save(self):
        # پاڵپشتی داخڵکردن
        raw_amount = self.amount_entry.get().strip().replace(",", "")
        desc       = self.desc_entry.get().strip()
        date_raw   = self.date_entry.get().strip()

        if not raw_amount:
            messagebox.showwarning("تێبینی", rtl("تکایە مەبەڵەغ بنووسە"), parent=self)
            return
        if not desc:
            messagebox.showwarning("تێبینی", rtl("تکایە وەسفێک بنووسە"), parent=self)
            return

        try:
            amount = float(raw_amount)
        except ValueError:
            messagebox.showerror("هەڵە", rtl("مەبەڵەغ دەبێت ژمارە بێت"), parent=self)
            return

        txn_date = date_raw if date_raw else None

        try:
            if self.txn_type == "SALE":
                record_sale(self.agent.id, amount, desc, txn_date=txn_date)
            elif self.txn_type == "CREDIT":
                record_payment(self.agent.id, amount, desc, txn_date=txn_date)
            elif self.txn_type == "ADJUSTMENT":
                is_pos = self.adj_var.get()
                record_adjustment(self.agent.id, amount, desc, is_positive=is_pos)

            self.destroy()
            self.on_success(f"مامەڵەکە بە سەرکەوتووی تۆمارکرا")

        except (InvalidAmountError, AgentInactiveError) as e:
            messagebox.showerror("هەڵە", rtl(str(e)), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵەی سیستەم", str(e), parent=self)


# ──────────────────────────────────────────────────────
# پەنجەرەی لێجەری وەکیل
# ──────────────────────────────────────────────────────

class AgentLedgerWindow(ctk.CTkToplevel):
    """
    پەنجەرەی تەواوی مێژووی مامەڵەکانی وەکیلێک.
    """

    def __init__(self, parent, agent: Agent):
        super().__init__(parent)
        self.agent = agent
        self.title(rtl(f"لێجەری  {agent.name}"))
        self.geometry("900x580")
        self.configure(fg_color=COLORS["bg_main"])
        self.focus()

        self._build_ui()
        self._load_data()

    def _build_ui(self):
        # ─── سەرباری ──────────────────────────────────
        header = ctk.CTkFrame(self, fg_color=COLORS["bg_sidebar"], height=55, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        bal_text, bal_color = format_balance_colored(self.agent.balance)
        ctk.CTkLabel(
            header,
            text=rtl(f"باڵانسی ئێستا:  {bal_text}"),
            font=FONT_BOLD, text_color=bal_color,
        ).pack(side="left", padx=24)
        ctk.CTkLabel(
            header,
            text=rtl(f"📒  لێجەری:  {self.agent.name}"),
            font=FONT_LARGE, text_color=COLORS["text_primary"],
        ).pack(side="right", padx=24)

        # ─── تریبڵ ───────────────────────────────────
        table_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=0)
        table_frame.pack(fill="both", expand=True, padx=0, pady=0)

        cols = ("id", "بەروار", "جۆر", "مەبەڵەغ", "باڵانس دوا", "وەسف", "تۆمارکەر")
        self.tree = ttk.Treeview(
            table_frame,
            columns=cols,
            show="headings",
            selectmode="browse",
            style="Kurdish.Treeview",
        )

        col_widths = {
            "id":         50,
            "بەروار":    100,
            "جۆر":        90,
            "مەبەڵەغ":   130,
            "باڵانس دوا":130,
            "وەسف":      280,
            "تۆمارکەر":  100,
        }
        for col in cols:
            self.tree.heading(col, text=rtl(col) if col != "id" else "#",
                              anchor="e" if col != "id" else "center")
            self.tree.column(col, width=col_widths.get(col, 100), anchor="e")

        # سکرۆڵبار
        vsb = ttk.Scrollbar(table_frame, orient="vertical",   command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        hsb.pack(side="bottom", fill="x")
        vsb.pack(side="right",  fill="y")
        self.tree.pack(fill="both", expand=True)

        # ─── بارەی ئەنجامدان ──────────────────────────
        action_bar = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], height=50)
        action_bar.pack(fill="x", padx=16, pady=8)
        action_bar.pack_propagate(False)

        ctk.CTkButton(
            action_bar,
            text=rtl("🗑  سڕینەوەی تۆمار"),
            width=160,
            fg_color=COLORS["negative"],
            hover_color="#c0392b",
            font=FONT_REGULAR,
            command=self._delete_selected,
        ).pack(side="left", padx=8)

        ctk.CTkButton(
            action_bar,
            text=rtl("↻  نوێکردنەوە"),
            width=130,
            fg_color=COLORS["accent_blue"],
            font=FONT_REGULAR,
            command=self._load_data,
        ).pack(side="right", padx=8)

    def _load_data(self):
        """داتاکان لە داتابەیس بار دەکات و تریبڵ نوێ دەکاتەوە."""
        for row in self.tree.get_children():
            self.tree.delete(row)

        entries = get_ledger_for_agent(self.agent.id, limit=500)

        type_colors = {
            "SALE":       COLORS["sale_color"],
            "CREDIT":     COLORS["credit_color"],
            "DEBIT":      COLORS["debit_color"],
            "ADJUSTMENT": COLORS["adj_color"],
        }

        for i, entry in enumerate(entries):
            tag = "odd" if i % 2 == 0 else "even"
            type_tag = entry.txn_type.lower()
            self.tree.insert(
                "",
                "end",
                iid=str(entry.id),
                values=(
                    entry.id,
                    entry.txn_date,
                    rtl(entry.txn_type_label),
                    f"{entry.amount:,.0f}",
                    f"{entry.balance_after:,.0f}",
                    rtl(entry.description),
                    rtl(entry.recorded_by),
                ),
                tags=(tag, type_tag),
            )

        # رەنگبەندی
        self.tree.tag_configure("odd",        background=COLORS["row_odd"])
        self.tree.tag_configure("even",       background=COLORS["row_even"])
        self.tree.tag_configure("sale",       foreground=COLORS["sale_color"])
        self.tree.tag_configure("credit",     foreground=COLORS["credit_color"])
        self.tree.tag_configure("debit",      foreground=COLORS["debit_color"])
        self.tree.tag_configure("adjustment", foreground=COLORS["adj_color"])

    def _delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تێبینی", rtl("تکایە تۆمارێک هەڵبژێرە"), parent=self)
            return

        entry_id = int(sel[0])
        confirm = messagebox.askyesno(
            "پشتڕاستکردنەوە",
            rtl("ئایا دڵنیایت لە سڕینەوەی ئەم تۆمارە؟\nئەم کارە گەڕانەوەی نییە."),
            parent=self,
        )
        if not confirm:
            return

        try:
            delete_ledger_entry(entry_id, self.agent.id)
            self._load_data()
            messagebox.showinfo("سەرکەوتوو", rtl("تۆمارەکە سڕایەوە"), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)


# ──────────────────────────────────────────────────────
# پەنجەرەی سەرەکیی مۆدیوڵی وەکیلەکان
# ──────────────────────────────────────────────────────

class AgentsView(ctk.CTkFrame):
    """
    فریمی سەرەکیی مۆدیوڵی وەکیلەکان.
    لە main.py بار دەکرێت بە .pack() یان .grid().
    """

    def __init__(self, master, **kw):
        super().__init__(master, fg_color=COLORS["bg_main"], **kw)
        self._selected_agent_id: Optional[int] = None
        self._setup_treeview_style()
        self._build_layout()
        self.after(100, self.refresh_list)   # بارکردنی سست

    # ──────────────────────────────────────────────
    # دروستکردنی ستایل ttk
    # ──────────────────────────────────────────────

    def _setup_treeview_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Kurdish.Treeview",
            background=COLORS["bg_card"],
            foreground=COLORS["text_primary"],
            rowheight=32,
            fieldbackground=COLORS["bg_card"],
            bordercolor=COLORS["border"],
            borderwidth=0,
            font=FONT_REGULAR,
        )
        style.configure(
            "Kurdish.Treeview.Heading",
            background=COLORS["bg_sidebar"],
            foreground=COLORS["text_primary"],
            relief="flat",
            font=FONT_BOLD,
        )
        style.map(
            "Kurdish.Treeview",
            background=[("selected", COLORS["row_selected"])],
            foreground=[("selected", "white")],
        )

    # ──────────────────────────────────────────────
    # دروستکردنی بڕگەی ناو
    # ──────────────────────────────────────────────

    def _build_layout(self):
        # ═══ باری سەرەوە (KPIکان) ═══
        self._build_kpi_bar()
        # ═══ باری گەڕان و کنترۆل ═══
        self._build_control_bar()
        # ═══ تریبڵی وەکیلەکان ═══
        self._build_main_table()
        # ═══ باری ئەنجامدان (دوگمەکان) ═══
        self._build_action_bar()
        # ═══ باری دیکەی نووسین ═══
        self._build_status_bar()

    def _build_kpi_bar(self):
        kpi_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_sidebar"], height=75, corner_radius=0)
        kpi_frame.pack(fill="x")
        kpi_frame.pack_propagate(False)

        ctk.CTkLabel(
            kpi_frame,
            text=rtl("📊  وەکیلەکان و باڵانسەکانیان"),
            font=FONT_TITLE,
            text_color=COLORS["text_primary"],
        ).pack(side="right", padx=24, pady=14)

        # KPI: کۆی باڵانس
        self.kpi_balance_label = ctk.CTkLabel(
            kpi_frame, text="...", font=FONT_BOLD,
            text_color=COLORS["positive"],
        )
        self.kpi_balance_label.pack(side="left", padx=32)

        self.kpi_agents_label = ctk.CTkLabel(
            kpi_frame, text="...", font=FONT_REGULAR,
            text_color=COLORS["text_secondary"],
        )
        self.kpi_agents_label.pack(side="left", padx=16)

    def _build_control_bar(self):
        ctrl = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], height=54, corner_radius=0)
        ctrl.pack(fill="x")
        ctrl.pack_propagate(False)

        # دوگمەی زیادکردن
        ctk.CTkButton(
            ctrl,
            text=rtl("➕  زیادکردن"),
            width=130,
            fg_color=COLORS["accent_teal"],
            hover_color="#0a5c60",
            font=FONT_BOLD,
            command=self._open_add_dialog,
        ).pack(side="right", padx=12, pady=10)

        # گەڕان
        ctk.CTkLabel(ctrl, text=rtl("گەڕان:"), font=FONT_REGULAR,
                     text_color=COLORS["text_secondary"]).pack(side="right", padx=(12, 4))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_search)
        search_entry = ctk.CTkEntry(
            ctrl,
            textvariable=self.search_var,
            placeholder_text=rtl("ناو یان تەلەفۆن..."),
            width=220,
            justify="right",
            font=FONT_REGULAR,
            fg_color=COLORS["bg_main"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
        )
        search_entry.pack(side="right", padx=4, pady=10)

    def _build_main_table(self):
        table_container = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=0)
        table_container.pack(fill="both", expand=True)

        cols = ("#", "ناو", "تەلەفۆن", "کۆی فرۆشتن", "کۆی پارەدان", "باڵانس", "حاڵەت", "کۆتا مامەڵە")
        self.tree = ttk.Treeview(
            table_container,
            columns=cols,
            show="headings",
            selectmode="browse",
            style="Kurdish.Treeview",
        )

        widths = {
            "#":             45,
            "ناو":          170,
            "تەلەفۆن":      120,
            "کۆی فرۆشتن":  140,
            "کۆی پارەدان":  140,
            "باڵانس":       140,
            "حاڵەت":         90,
            "کۆتا مامەڵە":  110,
        }
        for col in cols:
            self.tree.heading(col, text=rtl(col) if col != "#" else "#", anchor="e")
            self.tree.column(col, width=widths.get(col, 110), anchor="e", minwidth=60)

        vsb = ttk.Scrollbar(table_container, orient="vertical",   command=self.tree.yview)
        hsb = ttk.Scrollbar(table_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        hsb.pack(side="bottom", fill="x")
        vsb.pack(side="right",  fill="y")
        self.tree.pack(fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._open_ledger)

        # رەنگبەندی ڕیزەکان
        self.tree.tag_configure("odd",      background=COLORS["row_odd"])
        self.tree.tag_configure("even",     background=COLORS["row_even"])
        self.tree.tag_configure("positive", foreground=COLORS["positive"])
        self.tree.tag_configure("negative", foreground=COLORS["negative"])
        self.tree.tag_configure("zero",     foreground=COLORS["neutral"])

    def _build_action_bar(self):
        action = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], height=54, corner_radius=0)
        action.pack(fill="x")
        action.pack_propagate(False)

        btn_cfg = dict(width=130, font=FONT_REGULAR, height=34)

        # دوگمەی فرۆشتن
        ctk.CTkButton(
            action, text=rtl("🛒  فرۆشتن"),
            fg_color=COLORS["sale_color"], hover_color="#c0622a",
            command=lambda: self._open_txn("SALE"), **btn_cfg,
        ).pack(side="right", padx=8, pady=10)

        # دوگمەی پارەدان
        ctk.CTkButton(
            action, text=rtl("💵  پارەدان"),
            fg_color=COLORS["credit_color"], hover_color="#1e8449",
            command=lambda: self._open_txn("CREDIT"), **btn_cfg,
        ).pack(side="right", padx=4, pady=10)

        # دوگمەی لێجەر
        ctk.CTkButton(
            action, text=rtl("📒  لێجەر"),
            fg_color=COLORS["accent_blue"], hover_color="#3d2a6b",
            command=self._open_ledger, **btn_cfg,
        ).pack(side="right", padx=4, pady=10)

        # دوگمەی دەستکاریکردن
        ctk.CTkButton(
            action, text=rtl("✏️  دەستکاری"),
            fg_color=COLORS["accent_teal"], hover_color="#0a5c60",
            command=self._open_edit_dialog, **btn_cfg,
        ).pack(side="left", padx=8, pady=10)

        # دوگمەی ڕەشکردنەوە
        ctk.CTkButton(
            action, text=rtl("🗑  ڕەشکردنەوە"),
            fg_color=COLORS["negative"], hover_color="#c0392b",
            command=self._deactivate_agent, **btn_cfg,
        ).pack(side="left", padx=4, pady=10)

        # دوگمەی Excel
        ctk.CTkButton(
            action, text=rtl("📊  Excel"),
            fg_color="#1E8449", hover_color="#196F3D",
            font=FONT_REGULAR, height=34, width=110,
            command=self._export_excel,
        ).pack(side="left", padx=8, pady=10)

    def _build_status_bar(self):
        self.status_bar = ctk.CTkFrame(self, fg_color=COLORS["bg_main"], height=28, corner_radius=0)
        self.status_bar.pack(fill="x", side="bottom")
        self.status_bar.pack_propagate(False)

        self.status_label = ctk.CTkLabel(
            self.status_bar,
            text=rtl("ئامادەیە"),
            font=("Segoe UI", 10),
            text_color=COLORS["text_muted"],
        )
        self.status_label.pack(side="right", padx=12)

    # ──────────────────────────────────────────────
    # هەڵوێستکردن و نوێکردنەوە
    # ──────────────────────────────────────────────

    def refresh_list(self, search_kw: str = ""):
        """لیستی وەکیلەکان لە داتابەیس نوێ دەکاتەوە."""
        for row in self.tree.get_children():
            self.tree.delete(row)

        if search_kw:
            agents = search_agents(search_kw)
            # خولاسە دروست بکە
            summaries = {a.id: {"total_sales": Decimal("0"), "total_paid": Decimal("0"),
                                 "txn_count": 0, "last_txn_date": "—"} for a in agents}
            for row_data in get_all_agents_summary():
                if row_data["id"] in summaries:
                    summaries[row_data["id"]] = row_data
        else:
            rows = get_all_agents_summary()
            summaries = {r["id"]: r for r in rows}
            agents = get_all_agents()

        for i, agent in enumerate(agents):
            s = summaries.get(agent.id, {})
            balance = agent.balance
            bal_str = f"{balance:,.0f} د.ع"

            if balance > 0:
                bal_tag = "positive"
                status_text = "قەرزدار"
            elif balance < 0:
                bal_tag = "negative"
                bal_str = f"({abs(balance):,.0f}) د.ع"
                status_text = "زیادەپرد"
            else:
                bal_tag = "zero"
                status_text = "سەرەتا"

            row_tag = "odd" if i % 2 == 0 else "even"
            self.tree.insert(
                "", "end",
                iid=str(agent.id),
                values=(
                    i + 1,
                    rtl(agent.name),
                    agent.phone or "—",
                    f"{to_decimal(s.get('total_sales', 0)):,.0f} د.ع",
                    f"{to_decimal(s.get('total_paid', 0)):,.0f} د.ع",
                    bal_str,
                    rtl(status_text),
                    s.get("last_txn_date") or "—",
                ),
                tags=(row_tag, bal_tag),
            )

        # نوێکردنەوەی KPI
        total_bal = get_total_outstanding_balance()
        self.kpi_balance_label.configure(
            text=rtl(f"کۆی باڵانس:  {total_bal:,.0f} د.ع"),
            text_color=COLORS["positive"] if total_bal >= 0 else COLORS["negative"],
        )
        self.kpi_agents_label.configure(
            text=rtl(f"ژمارەی وەکیل:  {len(agents)}"),
        )
        self._set_status(f"{len(agents)} وەکیل بارکرا")

    def _set_status(self, msg: str):
        self.status_label.configure(text=rtl(msg))

    def _get_selected_agent(self) -> Optional[Agent]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تێبینی", rtl("تکایە وەکیلێک هەڵبژێرە"), parent=self)
            return None
        try:
            return get_agent_by_id(int(sel[0]))
        except AgentNotFoundError as e:
            messagebox.showerror("هەڵە", str(e), parent=self)
            return None

    # ──────────────────────────────────────────────
    # هەندلەرەکانی چالاکی
    # ──────────────────────────────────────────────

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if sel:
            self._selected_agent_id = int(sel[0])

    def _on_search(self, *_):
        kw = self.search_var.get().strip()
        self.refresh_list(search_kw=kw)

    def _open_add_dialog(self):
        def on_done(msg):
            self.refresh_list()
            self._set_status(msg)
        AgentFormDialog(self, on_success_callback=on_done)

    def _open_edit_dialog(self, _event=None):
        agent = self._get_selected_agent()
        if not agent:
            return
        def on_done(msg):
            self.refresh_list()
            self._set_status(msg)
        AgentFormDialog(self, on_success_callback=on_done, agent_id=agent.id)

    def _open_txn(self, txn_type: str):
        agent = self._get_selected_agent()
        if not agent:
            return
        def on_done(msg):
            self.refresh_list()
            self._set_status(msg)
        TransactionDialog(self, agent, txn_type, on_success_callback=on_done)

    def _open_ledger(self, _event=None):
        agent = self._get_selected_agent()
        if not agent:
            return
        AgentLedgerWindow(self, agent)

    def _export_excel(self):
        try:
            from excel_exporter import export_agents
            import sys, os
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
            out = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[("Excel", "*.xlsx")],
                initialfile="وەکیلەکان.xlsx",
                title="شوێنی خەزنکردنی فایلی Excel",
                parent=self,
            )
            if not out: return
            path = export_agents(output_path=out)
            from tkinter import messagebox
            messagebox.showinfo("سەرکەوتوو",
                rtl(f"✓  فایلی Excel-ی وەکیلەکان ئەکسپۆرتکرا\n{path}"), parent=self)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("هەڵە", str(e), parent=self)

    def _deactivate_agent(self):
        agent = self._get_selected_agent()
        if not agent:
            return

        confirm = messagebox.askyesno(
            "پشتڕاستکردنەوە",
            rtl(
                f"ئایا دڵنیایت لە ڕەشکردنەوەی  «{agent.name}»؟\n\n"
                "تۆمارەکانی تر ناسڕێنەوە.\n"
                "دەتوانیت دووبارە چالاکیبکەیتەوە."
            ),
            parent=self,
        )
        if not confirm:
            return

        try:
            deactivate_agent(agent.id)
            self.refresh_list()
            self._set_status(f"«{agent.name}» ڕەشکرایەوە")
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)


# ──────────────────────────────────────────────────────
# تاقیکردنەوەی سەربەخۆ
# ──────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys, os
    # مۆدیوڵی پارێنتی زیاد بکە بۆ هاوردەکردن
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from database import initialize_database
    initialize_database()

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")

    root = ctk.CTk()
    root.title(rtl("سیستەمی کارگەی ئاو — تاقیکردنەوەی وەکیلەکان"))
    root.geometry("1200x700")
    root.configure(fg_color=COLORS["bg_main"])

    view = AgentsView(root)
    view.pack(fill="both", expand=True)

    root.mainloop()
