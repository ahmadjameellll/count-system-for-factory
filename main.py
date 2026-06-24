"""
main.py — سیستەمی کارگەی ئاوی بوتڵکراو  v2.0
"""
import sys, os, threading
from datetime import datetime
from decimal import Decimal
from typing import Optional
import tkinter as tk
from tkinter import messagebox, ttk, filedialog
import customtkinter as ctk

from database import (
    initialize_database, to_decimal, get_system_meta,
    db_transaction, fetch_all, fetch_one
)
from agents.agents_ui       import AgentsView
from excel_exporter import (
    export_agents, export_employees, export_expenses,
    export_annual, export_all_in_one,
)
from employees.employees_ui import EmployeesView
from expenses.expenses_ui   import ExpensesView

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

APP_TITLE   = "سیستەمی کارگەی ئاوی بوتڵکراو"
APP_VERSION = "v2.0"
WIN_SIZE    = "1350x820"
WIN_MIN     = (1150, 720)

C = {
    "bg_main":    "#1a1a2e", "bg_card":  "#16213e",
    "bg_sidebar": "#0f3460", "accent":   "#533483",
    "teal":       "#0d7377", "green":    "#2ecc71",
    "red":        "#e74c3c", "orange":   "#e67e22",
    "gold":       "#f39c12", "purple":   "#8e44ad",
    "text_pri":   "#ecf0f1", "text_sec": "#bdc3c7",
    "text_muted": "#7f8c8d", "border":   "#2c3e50",
    "tab_active": "#533483", "tab_idle": "#0f3460",
    "row_odd":    "#1e2a3a", "row_even": "#16213e",
    "row_sel":    "#533483",
}
FR = ("Segoe UI", 11)
FB = ("Segoe UI", 11, "bold")
FL = ("Segoe UI", 14, "bold")
FT = ("Segoe UI", 18, "bold")

MONTHS_KU = [
    "کانوونی دووەم","شوبات","ئازار","نیسان","ئایار","حوزەیران",
    "تەممووز","ئاب","ئەیلوول","تشرینی یەکەم","تشرینی دووەم","کانوونی یەکەم"
]

def R(t): return "\u200f" + str(t)

# ══════════════════════════════════════════════════════════
# فانکشنەکانی داتا — هەموو حیساباتەکان لێرەدان
# ══════════════════════════════════════════════════════════



# ══════════════════════════════════════════════════════════
# یارمەتیدەری ئەکسپۆرتی Excel
# ══════════════════════════════════════════════════════════

def _do_excel_export(parent, export_fn, default_name: str, success_msg: str):
    """فانکشنی گشتی بۆ ئەکسپۆرتی Excel — dialog + run + notify."""
    out = filedialog.asksaveasfilename(
        defaultextension=".xlsx",
        filetypes=[("Excel", "*.xlsx")],
        initialfile=default_name,
        title="شوێنی خەزنکردنی فایلی Excel",
        parent=parent,
    )
    if not out:
        return
    try:
        path = export_fn(output_path=out)
        messagebox.showinfo("سەرکەوتوو",
            R(f"✓  {success_msg}\n\n{path}"), parent=parent)
    except Exception as e:
        messagebox.showerror("هەڵە", R(f"ئەکسپۆرت شکستی هێنا:\n{e}"), parent=parent)

def init_company_table():
    """تەیبڵی خەرجی کومپانیا دروست دەکات ئەگەر نەبوو."""
    with db_transaction() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS company_expenses (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                amount       REAL    NOT NULL CHECK(amount > 0),
                reason       TEXT    NOT NULL,
                recipient    TEXT    NOT NULL DEFAULT 'نەزانراو',
                expense_date TEXT    NOT NULL,
                notes        TEXT,
                created_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
            )
        """)


def get_month_data(year: int, month: int) -> dict:
    """
    داتای دارایی مانگانە دەگەڕێنێتەوە.
    مووچە لە payroll_cycles دەخوێنێت — نەک agent_ledger.
    """
    ms = f"{year:04d}-{month:02d}"

    # ١. داهاتی وەکیلەکان — کۆی CREDIT لە agent_ledger
    r1 = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM agent_ledger WHERE txn_type='CREDIT' AND strftime('%Y-%m',txn_date)=?",
        (ms,)
    )
    income = to_decimal(r1["t"] if r1 else 0)

    # ٢. مووچەکان — لە payroll_cycles (دوای کلیک دوگمەی مانگانە)
    r2 = fetch_one(
        "SELECT COALESCE(total_salaries,0) AS t FROM payroll_cycles WHERE cycle_month=? AND status='COMPLETED'",
        (ms,)
    )
    salary = to_decimal(r2["t"] if r2 else 0)

    # ٣. خەرجییەکانی کارگە
    r3 = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM expenses WHERE strftime('%Y-%m',expense_date)=?",
        (ms,)
    )
    expenses = to_decimal(r3["t"] if r3 else 0)

    # ٤. خەرجی کومپانیا
    r4 = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM company_expenses WHERE strftime('%Y-%m',expense_date)=?",
        (ms,)
    )
    comp = to_decimal(r4["t"] if r4 else 0)

    net = income - salary - expenses - comp
    return {
        "income": income, "salary": salary,
        "expenses": expenses, "comp": comp,
        "net": net, "month": month, "year": year,
    }


def get_year_data(year: int) -> dict:
    """کۆی داتای ساڵانە."""
    yr = str(year)

    r1 = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM agent_ledger WHERE txn_type='CREDIT' AND strftime('%Y',txn_date)=?",
        (yr,)
    )
    r2 = fetch_one(
        "SELECT COALESCE(SUM(total_salaries),0) AS t FROM payroll_cycles WHERE substr(cycle_month,1,4)=? AND status='COMPLETED'",
        (yr,)
    )
    r3 = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM expenses WHERE strftime('%Y',expense_date)=?",
        (yr,)
    )
    r4 = fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM company_expenses WHERE strftime('%Y',expense_date)=?",
        (yr,)
    )
    income   = to_decimal(r1["t"] if r1 else 0)
    salary   = to_decimal(r2["t"] if r2 else 0)
    expenses = to_decimal(r3["t"] if r3 else 0)
    comp     = to_decimal(r4["t"] if r4 else 0)
    return {
        "income": income, "salary": salary,
        "expenses": expenses, "comp": comp,
        "net": income - salary - expenses - comp,
        "year": year,
    }


def get_all_years_data() -> list:
    rows = fetch_all("""
        SELECT DISTINCT strftime('%Y',txn_date) AS yr FROM agent_ledger WHERE txn_date IS NOT NULL
        UNION SELECT DISTINCT substr(cycle_month,1,4) FROM payroll_cycles
        UNION SELECT DISTINCT strftime('%Y',expense_date) FROM expenses WHERE expense_date IS NOT NULL
        UNION SELECT DISTINCT strftime('%Y',expense_date) FROM company_expenses WHERE expense_date IS NOT NULL
        ORDER BY yr DESC
    """)
    years = [r["yr"] for r in rows if r["yr"]]
    if not years:
        years = [str(datetime.now().year)]
    return [get_year_data(int(y)) for y in years]


def get_company_expenses(year=None, month=None):
    if year and month:
        return fetch_all(
            "SELECT * FROM company_expenses WHERE strftime('%Y-%m',expense_date)=? ORDER BY expense_date DESC",
            (f"{year:04d}-{month:02d}",)
        )
    elif year:
        return fetch_all(
            "SELECT * FROM company_expenses WHERE strftime('%Y',expense_date)=? ORDER BY expense_date DESC",
            (str(year),)
        )
    return fetch_all("SELECT * FROM company_expenses ORDER BY expense_date DESC")


def add_company_expense(amount, reason, recipient, expense_date, notes=""):
    with db_transaction() as conn:
        cur = conn.execute(
            "INSERT INTO company_expenses (amount,reason,recipient,expense_date,notes) VALUES (?,?,?,?,?)",
            (float(amount), reason, recipient, expense_date, notes)
        )
        return cur.lastrowid


def delete_company_expense(eid):
    with db_transaction() as conn:
        conn.execute("DELETE FROM company_expenses WHERE id=?", (eid,))


# ══════════════════════════════════════════════════════════
# ویجەتی KPI کارت
# ══════════════════════════════════════════════════════════

class KPICard(ctk.CTkFrame):
    def __init__(self, master, icon, label, value="...", color="#533483", **kw):
        super().__init__(master, fg_color=C["bg_card"], corner_radius=12,
                         border_width=1, border_color=C["border"], **kw)
        ctk.CTkFrame(self, fg_color=color, height=5, corner_radius=0).pack(fill="x")
        ctk.CTkLabel(self, text=icon, font=("Segoe UI", 22)).pack(pady=(8, 0))
        self.val = ctk.CTkLabel(self, text=R(value),
                                 font=("Segoe UI", 14, "bold"), text_color=color)
        self.val.pack(pady=(2, 0))
        ctk.CTkLabel(self, text=R(label), font=("Segoe UI", 9),
                     text_color=C["text_sec"]).pack(pady=(2, 8))

    def set(self, value, color=None):
        self.val.configure(text=R(value))
        if color:
            self.val.configure(text_color=color)


# ══════════════════════════════════════════════════════════
# دیالۆگی خەرجی کومپانیا
# ══════════════════════════════════════════════════════════

class CompanyExpDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_ok):
        super().__init__(parent)
        self.on_ok = on_ok
        self.title(R("زیادکردنی خەرجی کومپانیا"))
        self.geometry("500x450")
        self.resizable(False, False)
        self.configure(fg_color=C["bg_card"])
        self.grab_set()
        self.focus()
        self._ui()

    def _ui(self):
        hdr = ctk.CTkFrame(self, fg_color=C["purple"], height=52, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=R("💰  خەرجی کومپانیا"),
                     font=FL, text_color="white").pack(side="right", padx=18, pady=12)

        body = ctk.CTkFrame(self, fg_color=C["bg_card"])
        body.pack(fill="both", expand=True, padx=22, pady=12)

        def row(lbl, ph, req=False, default=""):
            f = ctk.CTkFrame(body, fg_color="transparent"); f.pack(fill="x", pady=5)
            ctk.CTkLabel(f, text=R(lbl + ("  *" if req else "")), font=FR,
                         text_color=C["text_sec"], width=140, anchor="e").pack(side="right")
            e = ctk.CTkEntry(f, placeholder_text=ph, width=290, justify="right",
                             font=FR, fg_color=C["bg_main"], border_color=C["border"],
                             text_color=C["text_pri"])
            e.pack(side="right", padx=(0, 8))
            if default:
                e.insert(0, default)
            return e

        self.e_amount    = row("بڕی پارە (د.ع)",  "نموونە: 500,000",        req=True)
        self.e_reason    = row("هۆکاری دەرچوون",  "باج، بڕسە، خەرجی...",   req=True)
        self.e_recipient = row("بۆ کێ دراوە",      "حکومەت، خاوەن کومپانیا...")
        self.e_date      = row("بەروار",            "YYYY-MM-DD",              req=True,
                               default=datetime.now().strftime("%Y-%m-%d"))
        self.e_notes     = row("تێبینی",            "هەر تێبینییەک...")

        # جۆر
        jf = ctk.CTkFrame(body, fg_color="transparent"); jf.pack(fill="x", pady=5)
        ctk.CTkLabel(jf, text=R("جۆر:"), font=FR, text_color=C["text_sec"],
                     width=140, anchor="e").pack(side="right")
        self.type_var = tk.StringVar(value="باج / حکومەت")
        ctk.CTkOptionMenu(jf, variable=self.type_var,
                          values=["باج / حکومەت", "بڕسەی خاوەن کومپانیا", "خەرجی دیکە"],
                          width=290, font=FR, fg_color=C["bg_main"],
                          button_color=C["purple"], dropdown_fg_color=C["bg_card"],
                          text_color=C["text_pri"]).pack(side="right", padx=(0, 8))

        bf = ctk.CTkFrame(self, fg_color=C["bg_card"])
        bf.pack(fill="x", padx=22, pady=(0, 16))
        ctk.CTkButton(bf, text=R("پاشگەزبوونەوە"), width=120,
                      fg_color=C["border"], command=self.destroy).pack(side="left")
        ctk.CTkButton(bf, text=R("تۆمارکردن ✓"), width=160,
                      fg_color=C["purple"], hover_color="#6c3483",
                      font=FB, command=self._save).pack(side="right")

    def _save(self):
        raw  = self.e_amount.get().strip().replace(",", "")
        rsn  = self.e_reason.get().strip()
        recp = self.e_recipient.get().strip() or self.type_var.get()
        dt   = self.e_date.get().strip()
        nt   = self.e_notes.get().strip()

        if not raw or not rsn or not dt:
            messagebox.showwarning("تێبینی", R("فیلدە پێویستییەکان پڕبکەرەوە"), parent=self)
            return
        try:
            amt = float(raw)
        except ValueError:
            messagebox.showerror("هەڵە", R("بڕی پارە دەبێت ژمارە بێت"), parent=self)
            return
        try:
            add_company_expense(amt, rsn, recp, dt, nt)
            self.destroy()
            self.on_ok(f"خەرجی  {amt:,.0f}  د.ع  تۆمارکرا")
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)


# ══════════════════════════════════════════════════════════
# داشبۆردی ساڵانە
# ══════════════════════════════════════════════════════════

class AnnualView(ctk.CTkFrame):
    def __init__(self, master, **kw):
        super().__init__(master, fg_color=C["bg_main"], **kw)
        self._setup_style()
        self._ui()
        self.after(200, self.refresh)

    def _setup_style(self):
        s = ttk.Style(); s.theme_use("clam")
        s.configure("A.Treeview", background=C["bg_card"], foreground=C["text_pri"],
                    rowheight=30, fieldbackground=C["bg_card"], font=FR)
        s.configure("A.Treeview.Heading", background=C["bg_sidebar"],
                    foreground=C["text_pri"], relief="flat", font=FB)
        s.map("A.Treeview", background=[("selected", C["row_sel"])],
              foreground=[("selected", "white")])

    def _ui(self):
        # سەرباری
        hdr = ctk.CTkFrame(self, fg_color=C["bg_sidebar"], height=68, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        self.time_lbl = ctk.CTkLabel(hdr, text="", font=("Segoe UI", 10),
                                      text_color=C["text_muted"])
        self.time_lbl.pack(side="left", padx=20)
        self._tick()
        ctk.CTkLabel(hdr, text=R("📅  داشبۆردی ساڵانە"),
                     font=FT, text_color=C["text_pri"]).pack(side="right", padx=22, pady=18)

        # کنترۆل بار
        ctrl = ctk.CTkFrame(self, fg_color=C["bg_card"], height=52, corner_radius=0)
        ctrl.pack(fill="x"); ctrl.pack_propagate(False)
        now = datetime.now()
        yr_opts = [str(y) for y in range(2020, now.year + 4)]
        self.yr_var = tk.StringVar(value=str(now.year))
        ctk.CTkLabel(ctrl, text=R("ساڵ:"), font=FR,
                     text_color=C["text_sec"]).pack(side="right", padx=(16, 4), pady=14)
        ctk.CTkOptionMenu(ctrl, variable=self.yr_var, values=yr_opts, width=100,
                          font=FR, fg_color=C["bg_main"], button_color=C["accent"],
                          dropdown_fg_color=C["bg_card"], text_color=C["text_pri"],
                          command=lambda _: self.refresh()).pack(side="right", padx=4, pady=10)
        ctk.CTkButton(ctrl, text=R("↻  نوێکردنەوە"), width=120, font=FR,
                      fg_color=C["teal"], hover_color="#0a5c60",
                      command=self.refresh).pack(side="left", padx=12, pady=10)
        ctk.CTkButton(ctrl, text=R("💰  زیادکردنی خەرجی کومپانیا"), width=230,
                      font=FB, fg_color=C["purple"], hover_color="#6c3483",
                      command=self._open_comp).pack(side="left", padx=8, pady=10)

        # دوگمەی Excel
        ctk.CTkButton(ctrl, text=R("📊  Excel تاکەکانە"), width=150, font=FR,
                      fg_color="#1E8449", hover_color="#196F3D",
                      command=self._export_excel_single).pack(side="left", padx=4, pady=10)
        ctk.CTkButton(ctrl, text=R("📊  Excel تەواو"), width=130, font=FR,
                      fg_color="#117A65", hover_color="#0E6655",
                      command=self._export_excel_all).pack(side="left", padx=4, pady=10)

        # KPI کارتەکان
        kf = ctk.CTkFrame(self, fg_color=C["bg_main"])
        kf.pack(fill="x", padx=16, pady=12)
        self.k_income  = KPICard(kf, "💵", "داهاتی وەکیلەکان",  color=C["teal"])
        self.k_salary  = KPICard(kf, "💼", "کۆی مووچەکان",      color=C["accent"])
        self.k_expense = KPICard(kf, "🏭", "خەرجییەکانی کارگە", color=C["orange"])
        self.k_comp    = KPICard(kf, "💰", "خەرجی کومپانیا",    color=C["purple"])
        self.k_net     = KPICard(kf, "📈", "قازانجی خاڵص",      color=C["green"])
        for k in (self.k_income, self.k_salary, self.k_expense, self.k_comp, self.k_net):
            k.pack(side="left", fill="both", expand=True, padx=4, ipady=2)

        # فۆرموڵا
        fp = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=10,
                          border_width=1, border_color=C["border"])
        fp.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(fp, text=R("فۆرموڵای قازانجی خاڵص — ساڵانە"), font=FB,
                     text_color=C["text_sec"]).pack(anchor="e", padx=14, pady=(6, 2))
        self.formula_lbl = ctk.CTkLabel(fp, text="...", font=FR,
                                         text_color=C["text_pri"],
                                         wraplength=980, justify="right")
        self.formula_lbl.pack(anchor="e", padx=14, pady=(0, 6))

        # تریبڵی ١٢ مانگ
        ctk.CTkLabel(self, text=R("📊  وردەکاری مانگانەی ئەم ساڵە"),
                     font=FL, text_color=C["text_sec"]).pack(anchor="e", padx=16, pady=(2, 2))
        tf = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        tf.pack(fill="both", expand=True)
        cols = ("مانگ", "داهات", "مووچە", "خەرجی کارگە", "خەرجی کومپانیا", "قازانجی خاڵص")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings",
                                  height=8, style="A.Treeview")
        ws = {"مانگ": 148, "داهات": 158, "مووچە": 145, "خەرجی کارگە": 145,
              "خەرجی کومپانیا": 155, "قازانجی خاڵص": 158}
        for c in cols:
            self.tree.heading(c, text=R(c), anchor="e")
            self.tree.column(c, width=ws[c], anchor="e")
        self.tree.tag_configure("odd",    background=C["row_odd"])
        self.tree.tag_configure("even",   background=C["row_even"])
        self.tree.tag_configure("profit", foreground=C["green"])
        self.tree.tag_configure("loss",   foreground=C["red"])
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        # ستەیتەس
        sb = ctk.CTkFrame(self, fg_color=C["bg_main"], height=24, corner_radius=0)
        sb.pack(fill="x", side="bottom"); sb.pack_propagate(False)
        self.st = ctk.CTkLabel(sb, text=R("ئامادەیە"), font=("Segoe UI", 9),
                                text_color=C["text_muted"])
        self.st.pack(side="right", padx=10)

    def _tick(self):
        self.time_lbl.configure(text=datetime.now().strftime("%Y-%m-%d  |  %H:%M:%S"))
        self.after(1000, self._tick)

    def refresh(self):
        try:
            yr = int(self.yr_var.get())
        except Exception:
            yr = datetime.now().year

        s = get_year_data(yr)
        net = s["net"]
        nc  = C["green"] if net >= 0 else C["red"]

        self.k_income.set(f"{s['income']:,.0f}  د.ع")
        self.k_salary.set(f"{s['salary']:,.0f}  د.ع")
        self.k_expense.set(f"{s['expenses']:,.0f}  د.ع")
        self.k_comp.set(f"{s['comp']:,.0f}  د.ع")
        self.k_net.set(f"{abs(net):,.0f}  د.ع", color=nc)
        self.formula_lbl.configure(
            text=R(
                f"داهات ({s['income']:,.0f})  —  "
                f"مووچە ({s['salary']:,.0f})  —  "
                f"خەرجی ({s['expenses']:,.0f})  —  "
                f"خەرجی کومپانیا ({s['comp']:,.0f})  "
                f"=  {net:,.0f}  د.ع"
            ),
            text_color=nc,
        )

        # تریبڵی ١٢ مانگ
        for r in self.tree.get_children():
            self.tree.delete(r)
        for m in range(1, 13):
            md = get_month_data(yr, m)
            tag  = "odd" if m % 2 == 1 else "even"
            ctag = "profit" if md["net"] >= 0 else "loss"
            self.tree.insert("", "end", tags=(tag, ctag), values=(
                R(MONTHS_KU[m - 1]),
                f"{md['income']:,.0f}",
                f"{md['salary']:,.0f}",
                f"{md['expenses']:,.0f}",
                f"{md['comp']:,.0f}",
                f"{md['net']:,.0f}",
            ))
        self.st.configure(text=R(f"ساڵی {yr} نوێکرایەوە"))

    def _open_comp(self):
        def done(msg):
            self.refresh()
            self.st.configure(text=R(msg))
        CompanyExpDialog(self, on_ok=done)

    def _export_excel_single(self):
        yr = self.yr_var.get()
        _do_excel_export(self,
            lambda output_path: export_annual(int(yr), output_path=output_path),
            f"داشبۆردی_ساڵانە_{yr}.xlsx",
            f"داشبۆردی ساڵانەی {yr} ئەکسپۆرتکرا")

    def _export_excel_all(self):
        yr = self.yr_var.get()
        _do_excel_export(self,
            lambda output_path: export_all_in_one(int(yr), output_path=output_path),
            f"ڕاپۆرتی_تەواو_{yr}.xlsx",
            f"ڕاپۆرتی تەواوی {yr} ئەکسپۆرتکرا")


# ══════════════════════════════════════════════════════════
# داشبۆردی هەمیشەیی
# ══════════════════════════════════════════════════════════

class PermanentView(ctk.CTkFrame):
    def __init__(self, master, **kw):
        super().__init__(master, fg_color=C["bg_main"], **kw)
        self._setup_style()
        self._ui()
        self.after(300, self.refresh)

    def _setup_style(self):
        s = ttk.Style(); s.theme_use("clam")
        s.configure("P.Treeview", background=C["bg_card"], foreground=C["text_pri"],
                    rowheight=32, fieldbackground=C["bg_card"], font=FR)
        s.configure("P.Treeview.Heading", background="#1a1040",
                    foreground=C["text_pri"], relief="flat", font=FB)
        s.map("P.Treeview", background=[("selected", C["purple"])],
              foreground=[("selected", "white")])

    def _ui(self):
        # سەرباری
        hdr = ctk.CTkFrame(self, fg_color="#1a1040", height=66, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=R("🗂️  داشبۆردی هەمیشەیی — مێژووی هەموو ساڵانە"),
                     font=FT, text_color=C["text_pri"]).pack(side="right", padx=22, pady=16)
        ctk.CTkButton(hdr, text=R("↻  نوێکردنەوە"), width=120, font=FR,
                      fg_color=C["teal"], hover_color="#0a5c60",
                      command=self.refresh).pack(side="left", padx=18, pady=18)

        # KPI کۆی گشتی
        kf = ctk.CTkFrame(self, fg_color=C["bg_main"])
        kf.pack(fill="x", padx=16, pady=12)
        self.k_income  = KPICard(kf, "💵", "کۆی داهاتی هەموو ساڵانە", color=C["teal"])
        self.k_expense = KPICard(kf, "📤", "کۆی خەرجی هەموو ساڵانە",  color=C["orange"])
        self.k_comp    = KPICard(kf, "💰", "کۆی خەرجی کومپانیا",       color=C["purple"])
        self.k_net     = KPICard(kf, "🏆", "کۆی قازانجی خاڵص",         color=C["green"])
        for k in (self.k_income, self.k_expense, self.k_comp, self.k_net):
            k.pack(side="left", fill="both", expand=True, padx=6, ipady=4)

        # تریبڵی ساڵانە
        ctk.CTkLabel(self, text=R("📋  خولاسەی هەر ساڵ"),
                     font=FL, text_color=C["text_sec"]).pack(anchor="e", padx=16, pady=(4, 2))
        tf = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        tf.pack(fill="both", expand=True)
        cols = ("ساڵ", "داهاتی وەکیلەکان", "کۆی مووچە",
                "خەرجی کارگە", "خەرجی کومپانیا", "قازانجی خاڵص", "باری ئابووری")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", style="P.Treeview")
        ws = {"ساڵ": 65, "داهاتی وەکیلەکان": 155, "کۆی مووچە": 135,
              "خەرجی کارگە": 135, "خەرجی کومپانیا": 145,
              "قازانجی خاڵص": 145, "باری ئابووری": 115}
        for c in cols:
            self.tree.heading(c, text=R(c), anchor="e")
            self.tree.column(c, width=ws[c], anchor="e")
        self.tree.tag_configure("profit", foreground=C["green"])
        self.tree.tag_configure("loss",   foreground=C["red"])
        self.tree.tag_configure("odd",    background=C["row_odd"])
        self.tree.tag_configure("even",   background=C["row_even"])
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        # تریبڵی خەرجی کومپانیا
        ctk.CTkLabel(self, text=R("💰  تۆمارەکانی خەرجی کومپانیا"),
                     font=FL, text_color=C["purple"]).pack(anchor="e", padx=16, pady=(8, 2))
        cf = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        cf.pack(fill="x")
        cols2 = ("بەروار", "بڕی پارە", "هۆکار", "بۆ کێ", "تێبینی")
        self.ctree = ttk.Treeview(cf, columns=cols2, show="headings",
                                   height=4, style="P.Treeview")
        ws2 = {"بەروار": 105, "بڕی پارە": 140, "هۆکار": 195, "بۆ کێ": 155, "تێبینی": 170}
        for c in cols2:
            self.ctree.heading(c, text=R(c), anchor="e")
            self.ctree.column(c, width=ws2[c], anchor="e")
        self.ctree.tag_configure("odd",  background=C["row_odd"])
        self.ctree.tag_configure("even", background=C["row_even"])
        vsb2 = ttk.Scrollbar(cf, orient="vertical", command=self.ctree.yview)
        self.ctree.configure(yscrollcommand=vsb2.set)
        vsb2.pack(side="right", fill="y")
        self.ctree.pack(fill="x")

        # دوگمەی سڕینەوە
        af = ctk.CTkFrame(self, fg_color=C["bg_card"], height=46, corner_radius=0)
        af.pack(fill="x"); af.pack_propagate(False)
        ctk.CTkButton(af, text=R("🗑  سڕینەوەی تۆمارەکە"), width=180, font=FR,
                      fg_color=C["red"], hover_color="#c0392b",
                      command=self._del_comp).pack(side="left", padx=14, pady=7)
        ctk.CTkButton(af, text=R("📊  Excel هەمیشەیی"), width=170, font=FR,
                      fg_color="#1E8449", hover_color="#196F3D",
                      command=self._export_excel).pack(side="left", padx=8, pady=7)

        sb = ctk.CTkFrame(self, fg_color=C["bg_main"], height=24, corner_radius=0)
        sb.pack(fill="x", side="bottom"); sb.pack_propagate(False)
        self.st = ctk.CTkLabel(sb, text=R("ئامادەیە"), font=("Segoe UI", 9),
                                text_color=C["text_muted"])
        self.st.pack(side="right", padx=10)

    def refresh(self):
        for r in self.tree.get_children(): self.tree.delete(r)
        all_yrs = get_all_years_data()
        ti = Decimal("0"); te = Decimal("0")
        tc = Decimal("0"); tn = Decimal("0")

        for i, s in enumerate(all_yrs):
            net  = s["net"]
            tag  = "odd" if i % 2 == 0 else "even"
            ntag = "profit" if net >= 0 else "loss"
            self.tree.insert("", "end", tags=(tag, ntag), values=(
                s["year"],
                f"{s['income']:,.0f}",
                f"{s['salary']:,.0f}",
                f"{s['expenses']:,.0f}",
                f"{s['comp']:,.0f}",
                f"{abs(net):,.0f}",
                R("✅ قازانج" if net >= 0 else "❌ زەرەر"),
            ))
            ti += s["income"]; te += s["expenses"]
            tc += s["comp"];   tn += net

        nc = C["green"] if tn >= 0 else C["red"]
        self.k_income.set(f"{ti:,.0f}  د.ع")
        self.k_expense.set(f"{te:,.0f}  د.ع")
        self.k_comp.set(f"{tc:,.0f}  د.ع")
        self.k_net.set(f"{abs(tn):,.0f}  د.ع", color=nc)

        for r in self.ctree.get_children(): self.ctree.delete(r)
        for i, r in enumerate(get_company_expenses()):
            tag = "odd" if i % 2 == 0 else "even"
            self.ctree.insert("", "end", iid=str(r["id"]), tags=(tag,), values=(
                r["expense_date"],
                f"{to_decimal(r['amount']):,.0f}  د.ع",
                R(str(r["reason"])[:28]),
                R(str(r["recipient"])[:20]),
                R(str(r.get("notes", "") or "—")[:25]),
            ))
        self.st.configure(text=R(f"{len(all_yrs)} ساڵ بارکرا"))

    def _del_comp(self):
        sel = self.ctree.selection()
        if not sel:
            messagebox.showwarning("تێبینی", R("تکایە تۆمارێک هەڵبژێرە"), parent=self)
            return
        if not messagebox.askyesno("پشتڕاستکردنەوە",
                                    R("دڵنیایت لە سڕینەوە؟"), parent=self):
            return
        try:
            delete_company_expense(int(sel[0]))
            self.refresh()
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)

    def _export_excel(self):
        yr = datetime.now().year
        _do_excel_export(self,
            lambda output_path: export_all_in_one(yr, output_path=output_path),
            f"ڕاپۆرتی_تەواو_{yr}.xlsx",
            "فایلی Excel-ی تەواو ئەکسپۆرتکرا")


# ══════════════════════════════════════════════════════════
# پەنجەرەی سەرەکیی
# ══════════════════════════════════════════════════════════

class MainApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(R(f"{APP_TITLE}  |  {APP_VERSION}"))
        self.geometry(WIN_SIZE)
        self.minsize(*WIN_MIN)
        self.configure(fg_color=C["bg_main"])
        self._active = ""
        self._views  = {}
        self._btns   = {}
        self._sidebar()
        self._content()
        self._go("annual")
        self.after(30_000, self._auto)

    def _sidebar(self):
        sb = ctk.CTkFrame(self, fg_color=C["bg_sidebar"], width=210, corner_radius=0)
        sb.pack(side="left", fill="y"); sb.pack_propagate(False)

        logo = ctk.CTkFrame(sb, fg_color=C["accent"], height=70, corner_radius=0)
        logo.pack(fill="x"); logo.pack_propagate(False)
        ctk.CTkLabel(logo, text="🏭", font=("Segoe UI", 28)).pack(pady=(8, 0))
        ctk.CTkLabel(logo, text=R("سیستەمی کارگە"), font=("Segoe UI", 9),
                     text_color=C["text_sec"]).pack(pady=(0, 8))

        for tid, icon, lbl in [
            ("annual",    "📅", "داشبۆردی ساڵانە"),
            ("permanent", "🗂️", "داشبۆردی هەمیشەیی"),
            ("agents",    "🤝", "وەکیلەکان"),
            ("employees", "👥", "کارمەندەکان"),
            ("expenses",  "💸", "خەرجییەکان"),
        ]:
            b = ctk.CTkButton(
                sb, text=f"{icon}  {R(lbl)}", width=200, height=46,
                anchor="e", font=("Segoe UI", 12),
                fg_color=C["tab_idle"], hover_color=C["accent"],
                corner_radius=0, border_spacing=12,
                command=lambda t=tid: self._go(t),
            )
            b.pack(fill="x", pady=1)
            self._btns[tid] = b

        ctk.CTkFrame(sb, fg_color="transparent").pack(fill="both", expand=True)
        inf = ctk.CTkFrame(sb, fg_color=C["bg_main"], corner_radius=0)
        inf.pack(fill="x", side="bottom")
        ctk.CTkLabel(inf, text=R(get_system_meta("factory_name") or "کارگەی ئاو"),
                     font=("Segoe UI", 9, "bold"), text_color=C["text_muted"],
                     wraplength=180).pack(padx=10, pady=4)
        ctk.CTkLabel(inf, text=APP_VERSION, font=("Segoe UI", 8),
                     text_color=C["border"]).pack(padx=10, pady=(0, 8))

    def _content(self):
        self.content = ctk.CTkFrame(self, fg_color=C["bg_main"], corner_radius=0)
        self.content.pack(side="right", fill="both", expand=True)

    def _go(self, tid):
        if tid == self._active and tid in self._views:
            return
        for v in self._views.values():
            v.pack_forget()
        for t, b in self._btns.items():
            b.configure(fg_color=C["tab_active"] if t == tid else C["tab_idle"])
        if tid not in self._views:
            makers = {
                "annual":    lambda: AnnualView(self.content),
                "permanent": lambda: PermanentView(self.content),
                "agents":    lambda: AgentsView(self.content),
                "employees": lambda: EmployeesView(self.content),
                "expenses":  lambda: ExpensesView(self.content),
            }
            self._views[tid] = makers[tid]()
        self._views[tid].pack(fill="both", expand=True)
        self._active = tid
        if tid in ("annual", "permanent"):
            try:
                self._views[tid].refresh()
            except Exception:
                pass

    def _auto(self):
        if self._active in ("annual", "permanent") and self._active in self._views:
            try:
                self._views[self._active].refresh()
            except Exception:
                pass
        self.after(30_000, self._auto)


# ══════════════════════════════════════════════════════════
def main():
    print("═" * 55)
    print(R("  سیستەمی کارگەی ئاوی بوتڵکراو  v2.0"))
    print("═" * 55)
    if not initialize_database():
        print("✗ داتابەیس سازران شکستی هێنا!")
        sys.exit(1)
    init_company_table()
    print("✓ ئامادەیە")
    MainApp().mainloop()


if __name__ == "__main__":
    main()
