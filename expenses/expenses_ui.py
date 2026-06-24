"""
expenses/expenses_ui.py — ڕووکاری کوردیی مۆدیوڵی خەرجییەکان
=============================================================
تایبەتمەندییەکان:
  • تۆمارکردن / دەستکاریکردن / سڕینەوەی خەرجی
  • فلتەر بەپێی جۆر، بەروار، کێوەرد
  • ئامارەکانی مانگانە لەسەر داشبۆرد
  • RTL UI بۆ کوردیی سۆرانی
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import datetime
from typing import Optional

from expenses.expenses_db import (
    get_all_categories, create_category,
    create_expense, get_expense_by_id, update_expense, delete_expense,
    get_expenses, get_category_totals, get_expenses_summary_for_dashboard,
    Expense, ExpenseCategory,
    InvalidExpenseError, ExpenseNotFoundError,
)
from database import to_decimal

# ── رەنگ و فۆنت ─────────────────────────────────────────

C = {
    "bg_main":    "#1a1a2e", "bg_card":  "#16213e",
    "bg_sidebar": "#0f3460", "accent":   "#533483",
    "teal":       "#0d7377", "green":    "#2ecc71",
    "red":        "#e74c3c", "orange":   "#e67e22",
    "gold":       "#f39c12", "purple":   "#8e44ad",
    "text_pri":   "#ecf0f1", "text_sec": "#bdc3c7",
    "text_muted": "#7f8c8d", "border":   "#2c3e50",
    "row_odd":    "#1e2a3a", "row_even": "#16213e",
    "row_sel":    "#533483",
}
FR = ("Segoe UI", 11)
FB = ("Segoe UI", 11, "bold")
FL = ("Segoe UI", 14, "bold")
FT = ("Segoe UI", 18, "bold")

def R(t): return "\u200f" + str(t)

# رەنگی جۆری خەرجی
CAT_COLORS = [
    "#e74c3c","#e67e22","#f1c40f","#2ecc71",
    "#1abc9c","#3498db","#9b59b6","#e91e63",
]


# ── یارمەتیدەرەکانی ویجەت ──────────────────────────────

class KEntry(ctk.CTkEntry):
    def __init__(self, m, ph="", w=240, **k):
        super().__init__(m, placeholder_text=ph, width=w, justify="right", font=FR,
                         fg_color=C["bg_main"], border_color=C["border"],
                         text_color=C["text_pri"], placeholder_text_color=C["text_muted"], **k)


# ── دیالۆگی زیادکردن / دەستکاریکردنی خەرجی ─────────────

class ExpenseFormDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_success, expense_id: Optional[int] = None):
        super().__init__(parent)
        self.on_success  = on_success
        self.expense_id  = expense_id
        self.is_edit     = expense_id is not None
        self.categories  = get_all_categories()

        self.title(R("دەستکاریکردنی خەرجی" if self.is_edit else "تۆمارکردنی خەرجیی نوێ"))
        self.geometry("520x540")
        self.resizable(False, False)
        self.configure(fg_color=C["bg_card"])
        self.grab_set(); self.focus()
        self._build()
        if self.is_edit: self._load()

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=C["orange"], height=52, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        t = "✏️  دەستکاریکردنی خەرجی" if self.is_edit else "💸  تۆمارکردنی خەرجیی نوێ"
        ctk.CTkLabel(hdr, text=R(t), font=FL, text_color="white").pack(side="right", padx=18, pady=12)

        body = ctk.CTkFrame(self, fg_color=C["bg_card"])
        body.pack(fill="both", expand=True, padx=24, pady=14)

        def row(lbl, widget_factory, req=False):
            f = ctk.CTkFrame(body, fg_color="transparent"); f.pack(fill="x", pady=5)
            ctk.CTkLabel(f, text=R(lbl + ("  *" if req else "")), font=FR,
                         text_color=C["text_sec"], width=115, anchor="e").pack(side="right")
            w = widget_factory(f); w.pack(side="right", padx=(0, 8), fill="x", expand=True)
            return w

        # مەبەڵەغ
        self.e_amount = row("مەبەڵەغ (د.ع)",
            lambda f: KEntry(f, ph="نموونە: 250,000", w=320), req=True)

        # وەسف
        self.e_desc = row("وەسف",
            lambda f: KEntry(f, ph="نموونە: کڕینی بوتڵ", w=320), req=True)

        # جۆری خەرجی
        cat_names = [c.name for c in self.categories]
        self.cat_var = tk.StringVar(value=cat_names[0] if cat_names else "")
        self.e_cat = row("جۆری خەرجی",
            lambda f: ctk.CTkOptionMenu(f, variable=self.cat_var, values=cat_names,
                                         width=320, font=FR,
                                         fg_color=C["bg_main"], button_color=C["accent"],
                                         dropdown_fg_color=C["bg_card"],
                                         text_color=C["text_pri"]))

        # فرۆشیار
        self.e_vendor = row("فرۆشیار",
            lambda f: KEntry(f, ph="ناوی فرۆشیار یان سەرچاوە", w=320))

        # بەروار
        self.e_date = row("بەروار",
            lambda f: KEntry(f, ph=datetime.now().strftime("%Y-%m-%d"), w=320))

        # ژمارەی پسووڵە
        self.e_receipt = row("ژمارەی پسووڵە",
            lambda f: KEntry(f, ph="ئارەزوومەند", w=320))

        # تێبینی
        self.e_notes = row("تێبینی",
            lambda f: KEntry(f, ph="...", w=320))

        # دوگمەکان
        bf = ctk.CTkFrame(self, fg_color=C["bg_card"])
        bf.pack(fill="x", padx=24, pady=(0, 18))
        ctk.CTkButton(bf, text=R("پاشگەزبوونەوە"), width=120, fg_color=C["border"],
                      hover_color=C["text_muted"], command=self.destroy).pack(side="left")
        ctk.CTkButton(bf, text=R("تۆمارکردن ✓"), width=160, fg_color=C["orange"],
                      hover_color="#c0622a", font=FB, command=self._save).pack(side="right")

    def _load(self):
        try:
            exp = get_expense_by_id(self.expense_id)
            self.e_amount.delete(0, "end"); self.e_amount.insert(0, str(exp.amount))
            self.e_desc.delete(0, "end");   self.e_desc.insert(0, exp.description)
            self.e_vendor.delete(0, "end"); self.e_vendor.insert(0, exp.vendor)
            self.e_date.delete(0, "end");   self.e_date.insert(0, exp.expense_date)
            self.e_receipt.delete(0, "end");self.e_receipt.insert(0, exp.receipt_ref)
            self.e_notes.delete(0, "end");  self.e_notes.insert(0, exp.notes)
            if exp.category_name:
                self.cat_var.set(exp.category_name)
        except ExpenseNotFoundError as e:
            messagebox.showerror("هەڵە", str(e), parent=self); self.destroy()

    def _save(self):
        raw_amt  = self.e_amount.get().strip().replace(",", "")
        desc     = self.e_desc.get().strip()
        cat_name = self.cat_var.get()
        vendor   = self.e_vendor.get().strip()
        edate    = self.e_date.get().strip()
        receipt  = self.e_receipt.get().strip()
        notes    = self.e_notes.get().strip()

        if not raw_amt:
            messagebox.showwarning("تێبینی", R("تکایە مەبەڵەغ بنووسە"), parent=self); return
        if not desc:
            messagebox.showwarning("تێبینی", R("تکایە وەسف بنووسە"), parent=self); return
        try:
            amount = float(raw_amt)
        except ValueError:
            messagebox.showerror("هەڵە", R("مەبەڵەغ دەبێت ژمارە بێت"), parent=self); return

        # بیستنی ئای‌دیی جۆر
        cat_id = None
        for c in self.categories:
            if c.name == cat_name:
                cat_id = c.id; break

        try:
            if self.is_edit:
                update_expense(self.expense_id, amount=amount, description=desc,
                               category_id=cat_id, vendor=vendor,
                               expense_date=edate if edate else None, notes=notes)
                msg = f"خەرجیەکە نوێکرایەوە"
            else:
                create_expense(amount, desc, category_id=cat_id, vendor=vendor,
                               expense_date=edate if edate else None,
                               receipt_ref=receipt, notes=notes)
                msg = f"خەرجیەکە تۆمارکرا ({amount:,.0f} د.ع)"
            self.destroy(); self.on_success(msg)
        except InvalidExpenseError as e:
            messagebox.showerror("هەڵە", R(str(e)), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵەی سیستەم", str(e), parent=self)


# ── پەنجەرەی سەرەکیی مۆدیوڵی خەرجییەکان ───────────────

class ExpensesView(ctk.CTkFrame):
    def __init__(self, master, **kw):
        super().__init__(master, fg_color=C["bg_main"], **kw)
        self._setup_style()
        self._build()
        self.after(150, self.refresh)

    def _setup_style(self):
        s = ttk.Style(); s.theme_use("clam")
        s.configure("X.Treeview", background=C["bg_card"], foreground=C["text_pri"],
                     rowheight=30, fieldbackground=C["bg_card"], font=FR)
        s.configure("X.Treeview.Heading", background=C["bg_sidebar"],
                     foreground=C["text_pri"], relief="flat", font=FB)
        s.map("X.Treeview", background=[("selected", C["row_sel"])],
               foreground=[("selected", "white")])

    def _build(self):
        self._build_header()
        self._build_kpi_bar()
        self._build_filter_bar()
        self._build_main_table()
        self._build_actions()
        self._build_cat_summary()
        self._build_statusbar()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color=C["bg_sidebar"], height=68, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=R("💸  خەرجییەکانی کارگە"),
                     font=FT, text_color=C["text_pri"]).pack(side="right", padx=22, pady=16)
        self.kpi_month = ctk.CTkLabel(hdr, text="...", font=FB, text_color=C["orange"])
        self.kpi_month.pack(side="left", padx=28)
        self.kpi_year  = ctk.CTkLabel(hdr, text="...", font=FR, text_color=C["text_sec"])
        self.kpi_year.pack(side="left", padx=14)

    def _build_kpi_bar(self):
        kb = ctk.CTkFrame(self, fg_color=C["bg_card"], height=44, corner_radius=0)
        kb.pack(fill="x"); kb.pack_propagate(False)
        self.kpi_count_lbl = ctk.CTkLabel(kb, text="", font=FR, text_color=C["text_sec"])
        self.kpi_count_lbl.pack(side="left", padx=22, pady=10)

    def _build_filter_bar(self):
        fb = ctk.CTkFrame(self, fg_color=C["bg_card"], height=54, corner_radius=0)
        fb.pack(fill="x"); fb.pack_propagate(False)

        ctk.CTkButton(fb, text=R("➕  خەرجیی نوێ"), width=140, fg_color=C["orange"],
                      hover_color="#c0622a", font=FB,
                      command=self._open_add).pack(side="right", padx=12, pady=9)

        # فلتەری جۆر
        cats = ["هەموو"] + [c.name for c in get_all_categories()]
        self.cat_filter_var = tk.StringVar(value="هەموو")
        ctk.CTkOptionMenu(fb, variable=self.cat_filter_var, values=cats,
                          width=170, font=FR, fg_color=C["bg_main"],
                          button_color=C["accent"], dropdown_fg_color=C["bg_card"],
                          text_color=C["text_pri"],
                          command=lambda _: self.refresh()).pack(side="right", padx=6, pady=9)
        ctk.CTkLabel(fb, text=R("جۆر:"), font=FR,
                     text_color=C["text_sec"]).pack(side="right", padx=(14, 2))

        # گەڕان
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh())
        ctk.CTkEntry(fb, textvariable=self.search_var, placeholder_text=R("گەڕان..."),
                     width=190, justify="right", font=FR,
                     fg_color=C["bg_main"], border_color=C["border"],
                     text_color=C["text_pri"]).pack(side="right", padx=6, pady=9)

    def _build_main_table(self):
        tf = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        tf.pack(fill="both", expand=True)
        cols = ("#", "بەروار", "جۆر", "وەسف", "فرۆشیار", "مەبەڵەغ", "پسووڵە")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings",
                                  selectmode="browse", style="X.Treeview")
        widths = {"#":40,"بەروار":100,"جۆر":130,"وەسف":240,
                  "فرۆشیار":130,"مەبەڵەغ":130,"پسووڵە":90}
        for col in cols:
            self.tree.heading(col, text=R(col) if col!="#" else "#", anchor="e")
            self.tree.column(col, width=widths.get(col,100), anchor="e")
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        hsb.pack(side="bottom", fill="x")
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("odd",  background=C["row_odd"])
        self.tree.tag_configure("even", background=C["row_even"])

    def _build_actions(self):
        af = ctk.CTkFrame(self, fg_color=C["bg_card"], height=52, corner_radius=0)
        af.pack(fill="x"); af.pack_propagate(False)
        bk = dict(width=130, font=FR, height=34)
        ctk.CTkButton(af, text=R("✏️  دەستکاری"), fg_color=C["teal"],
                      command=self._open_edit, **bk).pack(side="right", padx=8, pady=9)
        ctk.CTkButton(af, text=R("🗑  سڕینەوە"), fg_color=C["red"],
                      hover_color="#c0392b", command=self._delete, **bk).pack(side="right", padx=4, pady=9)
        ctk.CTkButton(af, text=R("📊  Excel"), fg_color="#1E8449",
                      hover_color="#196F3D", width=110, font=FR, height=34,
                      command=self._export_excel).pack(side="left", padx=8, pady=9)

    def _build_cat_summary(self):
        """پانێلی کۆی خەرجی بەپێی جۆر (مانگی ئێستا)."""
        sp = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        sp.pack(fill="x")
        ctk.CTkLabel(sp, text=R("📊  کۆی خەرجی بەپێی جۆر — مانگی ئێستا"),
                     font=FL, text_color=C["text_sec"]).pack(side="right", padx=18, pady=6)

        sf = ctk.CTkFrame(sp, fg_color=C["bg_card"])
        sf.pack(fill="x", padx=12, pady=(0, 8))

        cols2 = ("جۆر", "ژمارەی تۆمار", "کۆی مەبەڵەغ")
        self.cat_tree = ttk.Treeview(sf, columns=cols2, show="headings",
                                      height=5, style="X.Treeview")
        for col, w in zip(cols2, [200, 110, 180]):
            self.cat_tree.heading(col, text=R(col), anchor="e")
            self.cat_tree.column(col, width=w, anchor="e")
        self.cat_tree.tag_configure("odd",  background=C["row_odd"])
        self.cat_tree.tag_configure("even", background=C["row_even"])
        self.cat_tree.pack(fill="x")

    def _build_statusbar(self):
        sb = ctk.CTkFrame(self, fg_color=C["bg_main"], height=26, corner_radius=0)
        sb.pack(fill="x", side="bottom"); sb.pack_propagate(False)
        self.status_lbl = ctk.CTkLabel(sb, text=R("ئامادەیە"), font=("Segoe UI",10),
                                        text_color=C["text_muted"])
        self.status_lbl.pack(side="right", padx=12)

    # ── نوێکردنەوە ────────────────────────────────────────
    def refresh(self):
        keyword  = self.search_var.get().strip() if hasattr(self, "search_var") else ""
        cat_name = self.cat_filter_var.get() if hasattr(self, "cat_filter_var") else "هەموو"

        # بیستنی ئای‌دیی جۆر
        cat_id = None
        if cat_name != "هەموو":
            for c in get_all_categories():
                if c.name == cat_name:
                    cat_id = c.id; break

        expenses = get_expenses(category_id=cat_id, keyword=keyword or None, limit=300)

        for r in self.tree.get_children(): self.tree.delete(r)
        total_shown = sum(e.amount for e in expenses)

        for i, exp in enumerate(expenses):
            tag = "odd" if i % 2 == 0 else "even"
            self.tree.insert("", "end", iid=str(exp.id),
                values=(i+1, exp.expense_date,
                        R(exp.category_name),
                        R(exp.description[:35]),
                        R(exp.vendor) if exp.vendor else "—",
                        f"{exp.amount:,.0f}  د.ع",
                        exp.receipt_ref or "—"),
                tags=(tag,))

        # KPIکان
        summary = get_expenses_summary_for_dashboard()
        self.kpi_month.configure(
            text=R(f"خەرجیی ئەم مانگە:  {summary['month_total']:,.0f}  د.ع"))
        self.kpi_year.configure(
            text=R(f"خەرجیی ئەم ساڵە:  {summary['year_total']:,.0f}  د.ع"))
        self.kpi_count_lbl.configure(
            text=R(f"نیشاندراو: {len(expenses)} تۆمار  |  کۆ: {total_shown:,.0f} د.ع"))

        # جۆربەندی مانگی ئێستا
        for r in self.cat_tree.get_children(): self.cat_tree.delete(r)
        now = datetime.now()
        for i, row in enumerate(get_category_totals(now.year, now.month)):
            if to_decimal(row["total"]) > 0:
                tag = "odd" if i % 2 == 0 else "even"
                self.cat_tree.insert("", "end",
                    values=(R(row["category"]), str(row["item_count"]),
                            f"{to_decimal(row['total']):,.0f}  د.ع"),
                    tags=(tag,))

        self._set_status(f"{len(expenses)} خەرجی بارکرا")

    def _set_status(self, msg): self.status_lbl.configure(text=R(msg))

    def _get_selected(self) -> Optional[Expense]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تێبینی", R("تکایە خەرجییەک هەڵبژێرە"), parent=self)
            return None
        try: return get_expense_by_id(int(sel[0]))
        except ExpenseNotFoundError as e:
            messagebox.showerror("هەڵە", str(e), parent=self); return None

    def _export_excel(self):
        try:
            import sys, os
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
            from excel_exporter import export_expenses
            out = filedialog.asksaveasfilename(
                defaultextension=".xlsx", filetypes=[("Excel","*.xlsx")],
                initialfile="خەرجییەکان.xlsx",
                title="شوێنی خەزنکردنی Excel", parent=self)
            if not out: return
            path = export_expenses(output_path=out)
            messagebox.showinfo("سەرکەوتوو",
                R(f"✓  فایلی Excel-ی خەرجییەکان ئەکسپۆرتکرا\n{path}"), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)

    def _open_add(self):
        def done(msg): self.refresh(); self._set_status(msg)
        ExpenseFormDialog(self, on_success=done)

    def _open_edit(self):
        exp = self._get_selected()
        if not exp: return
        def done(msg): self.refresh(); self._set_status(msg)
        ExpenseFormDialog(self, on_success=done, expense_id=exp.id)

    def _delete(self):
        exp = self._get_selected()
        if not exp: return
        if not messagebox.askyesno("پشتڕاستکردنەوە",
            R(f"ئایا دڵنیایت لە سڕینەوەی ئەم خەرجیە؟\n{exp.description}\n{exp.amount:,.0f} د.ع"),
            parent=self): return
        try:
            delete_expense(exp.id); self.refresh()
            self._set_status("خەرجیەکە سڕایەوە")
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)
