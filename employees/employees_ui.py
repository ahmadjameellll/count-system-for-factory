"""
employees/employees_ui.py — ڕووکاری کوردیی مۆدیوڵی کارمەندەکان
================================================================
تایبەتمەندییەکان:
  • لیستی کارمەندە چالاکەکان لەگەڵ مووچەکانیان
  • زیادکردن / دەستکاریکردن / ڕەشکردنەوە (نەرم)
  • دوگمەی دەستپێکردنی خولی نوێی مانگانە (Payroll Trigger)
  • نمایشدانی مێژووی خولەکانی مووچەدان
  • RTL UI بۆ کوردیی سۆرانی
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import datetime
from typing import Optional

from employees.employees_db import (
    create_employee, get_all_employees, get_employee_by_id,
    update_employee, deactivate_employee, search_employees,
    run_payroll_cycle, get_payroll_history, get_payroll_cycle_detail,
    get_current_payroll_preview,
    Employee, PayrollCycle,
    EmployeeNotFoundError, DuplicateEmployeeError,
    PayrollAlreadyRunError, NoActiveEmployeesError,
)
from database import to_decimal, format_iqd

# ── رەنگ و فۆنت ─────────────────────────────────────────────
C = {
    "bg_main":      "#1a1a2e",
    "bg_card":      "#16213e",
    "bg_sidebar":   "#0f3460",
    "accent":       "#533483",
    "teal":         "#0d7377",
    "green":        "#2ecc71",
    "red":          "#e74c3c",
    "orange":       "#e67e22",
    "gold":         "#f39c12",
    "text_pri":     "#ecf0f1",
    "text_sec":     "#bdc3c7",
    "text_muted":   "#7f8c8d",
    "border":       "#2c3e50",
    "row_odd":      "#1e2a3a",
    "row_even":     "#16213e",
    "row_sel":      "#533483",
    "payroll_btn":  "#c0392b",
    "payroll_done": "#27ae60",
}
FR = ("Segoe UI", 11)
FB = ("Segoe UI", 11, "bold")
FL = ("Segoe UI", 14, "bold")
FT = ("Segoe UI", 18, "bold")

def R(t): return "\u200f" + str(t)   # RTL marker


# ── یارمەتیدەرەکانی ویجەت ──────────────────────────────────

class KEntry(ctk.CTkEntry):
    def __init__(self, m, ph="", w=240, **k):
        super().__init__(m, placeholder_text=ph, width=w, justify="right",
                         font=FR, fg_color=C["bg_main"], border_color=C["border"],
                         text_color=C["text_pri"], placeholder_text_color=C["text_muted"], **k)

class KLabel(ctk.CTkLabel):
    def __init__(self, m, text="", bold=False, color=None, size=11, **k):
        super().__init__(m, text=R(text), font=("Segoe UI", size, "bold") if bold else ("Segoe UI", size),
                         text_color=color or C["text_pri"], **k)


# ── دیالۆگی فۆرمی کارمەند ─────────────────────────────────

class EmployeeFormDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_success, emp_id: Optional[int] = None):
        super().__init__(parent)
        self.on_success = on_success
        self.emp_id     = emp_id
        self.is_edit    = emp_id is not None
        self.title(R("دەستکاریکردنی کارمەند" if self.is_edit else "زیادکردنی کارمەندی نوێ"))
        self.geometry("500x500")
        self.resizable(False, False)
        self.configure(fg_color=C["bg_card"])
        self.grab_set(); self.focus()
        self._build()
        if self.is_edit: self._load()

    def _build(self):
        # سەرباری
        hdr = ctk.CTkFrame(self, fg_color=C["bg_sidebar"], height=52, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        t = "✏️  دەستکاریکردنی کارمەند" if self.is_edit else "➕  کارمەندی نوێ"
        ctk.CTkLabel(hdr, text=R(t), font=FL, text_color=C["text_pri"]).pack(side="right", padx=18, pady=12)

        body = ctk.CTkFrame(self, fg_color=C["bg_card"])
        body.pack(fill="both", expand=True, padx=26, pady=14)

        def row(lbl, ph, req=False):
            f = ctk.CTkFrame(body, fg_color="transparent"); f.pack(fill="x", pady=5)
            ctk.CTkLabel(f, text=R(lbl + ("  *" if req else "")), font=FR,
                         text_color=C["text_sec"], width=115, anchor="e").pack(side="right")
            e = KEntry(f, ph=ph, w=300); e.pack(side="right", padx=(0, 8))
            return e

        self.e_name   = row("ناوی کارمەند",   "ناوی تەواو",          req=True)
        self.e_role   = row("پۆست / ئەرک",    "نموونە: شۆفێر، کارگەر")
        self.e_phone  = row("ژمارەی تەلەفۆن", "07xx xxx xxxx")
        self.e_salary = row("مووچەی مانگانە",  "بە د.ع  — نموونە: 500000", req=True)
        self.e_date   = row("بەرواری کارەکەی", datetime.now().strftime("%Y-%m-%d"))
        self.e_notes  = row("تێبینی",          "هەر تێبینییەک...")

        # دوگمەکان
        bf = ctk.CTkFrame(self, fg_color=C["bg_card"])
        bf.pack(fill="x", padx=26, pady=(0, 18))
        ctk.CTkButton(bf, text=R("پاشگەزبوونەوە"), width=120, fg_color=C["border"],
                      hover_color=C["text_muted"], command=self.destroy).pack(side="left")
        ctk.CTkButton(bf, text=R("تۆمارکردن ✓"), width=160, fg_color=C["teal"],
                      hover_color="#0a5c60", font=FB, command=self._save).pack(side="right")

    def _load(self):
        try:
            emp = get_employee_by_id(self.emp_id)
            for entry, val in [(self.e_name, emp.name), (self.e_role, emp.role),
                               (self.e_phone, emp.phone), (self.e_salary, str(emp.base_salary)),
                               (self.e_date, emp.joined_date), (self.e_notes, emp.notes)]:
                entry.delete(0, "end"); entry.insert(0, val)
        except EmployeeNotFoundError as e:
            messagebox.showerror("هەڵە", str(e), parent=self); self.destroy()

    def _save(self):
        name   = self.e_name.get().strip()
        role   = self.e_role.get().strip() or "کارمەند"
        phone  = self.e_phone.get().strip()
        salary_raw = self.e_salary.get().strip().replace(",", "")
        jdate  = self.e_date.get().strip()
        notes  = self.e_notes.get().strip()

        if not name:
            messagebox.showwarning("تێبینی", R("تکایە ناوی کارمەند بنووسە"), parent=self)
            return
        try:
            salary = float(salary_raw or "0")
        except ValueError:
            messagebox.showerror("هەڵە", R("مووچە دەبێت ژمارە بێت"), parent=self); return

        try:
            if self.is_edit:
                update_employee(self.emp_id, name=name, role=role, phone=phone,
                                base_salary=salary, notes=notes)
                msg = f"زانیاری «{name}» نوێکرایەوە"
            else:
                create_employee(name, role=role, phone=phone, base_salary=salary,
                                joined_date=jdate if jdate else None, notes=notes)
                msg = f"کارمەندی «{name}» تۆمارکرا"
            self.destroy(); self.on_success(msg)
        except DuplicateEmployeeError:
            messagebox.showerror("هەڵە", R(f"ناوی «{name}» پێشتر تۆمارکراوە"), parent=self)
        except ValueError as e:
            messagebox.showerror("هەڵە", R(str(e)), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵەی سیستەم", str(e), parent=self)


# ── دیالۆگی پشتڕاستکردنەوەی خولی مانگانە ──────────────────

class PayrollConfirmDialog(ctk.CTkToplevel):
    """
    دیالۆگی تایبەت بۆ پشتڕاستکردنەوەی دەستپێکردنی خولی مانگانە.
    زانیاری پێشبینراو نیشان دەدات پێش ئەنجامدان.
    """
    def __init__(self, parent, on_confirm):
        super().__init__(parent)
        self.on_confirm = on_confirm
        self.title(R("دەستپێکردنی خولی نوێی مانگانە"))
        self.geometry("520x460")
        self.resizable(False, False)
        self.configure(fg_color=C["bg_card"])
        self.grab_set(); self.focus()
        self._build()

    def _build(self):
        # سەرباری ئاگادارکردنەوە
        hdr = ctk.CTkFrame(self, fg_color=C["payroll_btn"], height=56, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=R("⚡  دەستپێکردنی خولی مووچەدانی مانگانە"),
                     font=FL, text_color="white").pack(side="right", padx=18, pady=14)

        # بارکردنی پێشبینی
        preview = get_current_payroll_preview()
        already = preview["already_run"]

        body = ctk.CTkFrame(self, fg_color=C["bg_card"])
        body.pack(fill="both", expand=True, padx=24, pady=16)

        now = datetime.now()
        months_ku = {1:"کانوونی دووەم",2:"شوبات",3:"ئازار",4:"نیسان",
                     5:"ئایار",6:"حوزەیران",7:"تەممووز",8:"ئاب",
                     9:"ئەیلوول",10:"تشرینی یەکەم",11:"تشرینی دووەم",12:"کانوونی یەکەم"}
        month_name = months_ku.get(now.month, str(now.month))

        def info_row(lbl, val, val_color=None):
            f = ctk.CTkFrame(body, fg_color=C["bg_main"], corner_radius=6)
            f.pack(fill="x", pady=3)
            ctk.CTkLabel(f, text=R(val), font=FB,
                         text_color=val_color or C["text_pri"]).pack(side="left", padx=14, pady=8)
            ctk.CTkLabel(f, text=R(lbl), font=FR,
                         text_color=C["text_sec"]).pack(side="right", padx=14, pady=8)

        info_row("مانگ", f"{month_name}  {now.year}")
        info_row("ژمارەی کارمەندە چالاکەکان", str(preview["employee_count"]), C["gold"])
        info_row("کۆی مووچەی کەمدەکرێت",
                 f"{preview['total_salaries']:,.0f}  د.ع",
                 C["red"] if not already else C["text_muted"])

        if already:
            ctk.CTkLabel(body,
                         text=R("⚠️  ئەم مانگە پێشتر کرابووە — ناتوانرێت دووبارە بکرێت"),
                         font=FB, text_color=C["orange"],
                         wraplength=440).pack(pady=12)
        else:
            ctk.CTkLabel(body,
                         text=R("ئەم کارە گەڕانەوەی نییە.\nپشتڕاست بکەرەوە کە هەموو مووچەکان دروستن."),
                         font=FR, text_color=C["text_sec"],
                         wraplength=440, justify="right").pack(pady=8)

            # فیلدی تێبینی
            ctk.CTkLabel(body, text=R("تێبینی (ئارەزوومەند):"), font=FR,
                         text_color=C["text_sec"], anchor="e").pack(anchor="e", pady=(6, 2))
            self.notes_entry = KEntry(body, ph="نموونە: مووچەی حوزەیران ٢٠٢٥", w=440)
            self.notes_entry.pack(anchor="e")

        # دوگمەکان
        bf = ctk.CTkFrame(self, fg_color=C["bg_card"])
        bf.pack(fill="x", padx=24, pady=(0, 18))
        ctk.CTkButton(bf, text=R("پاشگەزبوونەوە"), width=130, fg_color=C["border"],
                      hover_color=C["text_muted"], command=self.destroy).pack(side="left")
        if not already:
            ctk.CTkButton(bf, text=R("✓  بەڵێ، دەستپێبکە"), width=180,
                          fg_color=C["payroll_btn"], hover_color="#a93226",
                          font=FB, command=self._confirm).pack(side="right")

        self.already = already

    def _confirm(self):
        notes = self.notes_entry.get().strip() if hasattr(self, "notes_entry") else ""
        self.destroy()
        self.on_confirm(notes)


# ── دیالۆگی تەفسیری خولێک ─────────────────────────────────

class CycleDetailDialog(ctk.CTkToplevel):
    def __init__(self, parent, cycle: PayrollCycle):
        super().__init__(parent)
        self.cycle = cycle
        self.title(R(f"وردەکاری خولی  {cycle.month_label}"))
        self.geometry("560x420")
        self.configure(fg_color=C["bg_card"])
        self.focus()
        self._build()

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=C["bg_sidebar"], height=52, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=R(f"📋  خولی  {self.cycle.month_label}"),
                     font=FL, text_color=C["text_pri"]).pack(side="right", padx=18)
        ctk.CTkLabel(hdr, text=R(f"کۆی مووچە:  {self.cycle.total_salaries:,.0f} د.ع"),
                     font=FB, text_color=C["gold"]).pack(side="left", padx=18)

        # تریبڵ
        cols = ("ناو", "پۆست", "مووچەی دراو", "بەروار")
        frame = ctk.CTkFrame(self, fg_color=C["bg_card"]); frame.pack(fill="both", expand=True, padx=12, pady=10)
        style = ttk.Style(); style.theme_use("clam")
        style.configure("D.Treeview", background=C["bg_card"], foreground=C["text_pri"],
                         rowheight=30, fieldbackground=C["bg_card"], font=FR)
        style.configure("D.Treeview.Heading", background=C["bg_sidebar"],
                         foreground=C["text_pri"], relief="flat", font=FB)
        tree = ttk.Treeview(frame, columns=cols, show="headings", style="D.Treeview")
        for col, w in zip(cols, [180, 120, 140, 100]):
            tree.heading(col, text=R(col), anchor="e")
            tree.column(col, width=w, anchor="e")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y"); tree.pack(fill="both", expand=True)

        rows = get_payroll_cycle_detail(self.cycle.id)
        for i, r in enumerate(rows):
            tree.insert("", "end", values=(
                R(r["employee_name"]), R(r["employee_role"]),
                f"{to_decimal(r['amount_paid']):,.0f} د.ع",
                r["payment_date"],
            ), tags=("odd" if i % 2 == 0 else "even",))
        tree.tag_configure("odd", background=C["row_odd"])
        tree.tag_configure("even", background=C["row_even"])


# ── پەنجەرەی سەرەکیی مۆدیوڵی کارمەندەکان ─────────────────

class EmployeesView(ctk.CTkFrame):
    def __init__(self, master, **kw):
        super().__init__(master, fg_color=C["bg_main"], **kw)
        self._setup_style()
        self._build()
        self.after(120, self.refresh)

    def _setup_style(self):
        s = ttk.Style(); s.theme_use("clam")
        s.configure("E.Treeview", background=C["bg_card"], foreground=C["text_pri"],
                     rowheight=32, fieldbackground=C["bg_card"], font=FR)
        s.configure("E.Treeview.Heading", background=C["bg_sidebar"],
                     foreground=C["text_pri"], relief="flat", font=FB)
        s.map("E.Treeview", background=[("selected", C["row_sel"])],
               foreground=[("selected", "white")])

    def _build(self):
        self._build_header()
        self._build_payroll_banner()
        self._build_controls()
        self._build_table()
        self._build_actions()
        self._build_history_panel()
        self._build_statusbar()

    # ── سەرباری سەرەوە ────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color=C["bg_sidebar"], height=68, corner_radius=0)
        hdr.pack(fill="x"); hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=R("👥  کارمەندان و مووچەدان"),
                     font=FT, text_color=C["text_pri"]).pack(side="right", padx=22, pady=16)
        self.kpi_total = ctk.CTkLabel(hdr, text="...", font=FB, text_color=C["gold"])
        self.kpi_total.pack(side="left", padx=28)
        self.kpi_count = ctk.CTkLabel(hdr, text="...", font=FR, text_color=C["text_sec"])
        self.kpi_count.pack(side="left", padx=14)

    # ── بانەری دوگمەی خولی مانگانە ───────────────────────
    def _build_payroll_banner(self):
        banner = ctk.CTkFrame(self, fg_color="#2d1b1b", height=64, corner_radius=0)
        banner.pack(fill="x"); banner.pack_propagate(False)

        # دوگمەی گەورە و پاڵپشتی چاوی
        self.payroll_btn = ctk.CTkButton(
            banner,
            text=R("⚡  دەستپێکردنی خولی نوێی مانگانە"),
            width=320, height=44,
            font=("Segoe UI", 13, "bold"),
            fg_color=C["payroll_btn"],
            hover_color="#a93226",
            corner_radius=8,
            command=self._open_payroll_dialog,
        )
        self.payroll_btn.pack(side="right", padx=22, pady=10)

        self.payroll_status_lbl = ctk.CTkLabel(
            banner, text=R("بنووسە دوگمەکە بۆ دەستپێکردنی مووچەدانی ئەم مانگە"),
            font=FR, text_color=C["text_muted"],
        )
        self.payroll_status_lbl.pack(side="left", padx=22)

    # ── باری کنترۆل و گەڕان ──────────────────────────────
    def _build_controls(self):
        ctrl = ctk.CTkFrame(self, fg_color=C["bg_card"], height=52, corner_radius=0)
        ctrl.pack(fill="x"); ctrl.pack_propagate(False)

        ctk.CTkButton(ctrl, text=R("➕  زیادکردن"), width=130, fg_color=C["teal"],
                      hover_color="#0a5c60", font=FB,
                      command=self._open_add).pack(side="right", padx=12, pady=9)
        ctk.CTkLabel(ctrl, text=R("گەڕان:"), font=FR, text_color=C["text_sec"]).pack(side="right", padx=(12, 4))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh(self.search_var.get()))
        ctk.CTkEntry(ctrl, textvariable=self.search_var, placeholder_text=R("ناو، پۆست، تەلەفۆن..."),
                     width=220, justify="right", font=FR,
                     fg_color=C["bg_main"], border_color=C["border"],
                     text_color=C["text_pri"]).pack(side="right", padx=4, pady=9)

    # ── تریبڵی سەرەکی ────────────────────────────────────
    def _build_table(self):
        tf = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        tf.pack(fill="both", expand=True)

        cols = ("#", "ناو", "پۆست", "تەلەفۆن", "مووچەی مانگانە", "بەرواری کارەکەی", "حاڵەت")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings",
                                  selectmode="browse", style="E.Treeview")
        widths = {"#": 40, "ناو": 170, "پۆست": 130, "تەلەفۆن": 120,
                  "مووچەی مانگانە": 150, "بەرواری کارەکەی": 120, "حاڵەت": 80}
        for col in cols:
            self.tree.heading(col, text=R(col) if col != "#" else "#", anchor="e")
            self.tree.column(col, width=widths.get(col, 100), anchor="e")

        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y"); self.tree.pack(fill="both", expand=True)

        self.tree.tag_configure("odd",  background=C["row_odd"])
        self.tree.tag_configure("even", background=C["row_even"])
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

    # ── باری ئەنجامدان ────────────────────────────────────
    def _build_actions(self):
        af = ctk.CTkFrame(self, fg_color=C["bg_card"], height=52, corner_radius=0)
        af.pack(fill="x"); af.pack_propagate(False)
        bk = dict(width=130, font=FR, height=34)
        ctk.CTkButton(af, text=R("✏️  دەستکاری"), fg_color=C["teal"],
                      command=self._open_edit, **bk).pack(side="right", padx=8, pady=9)
        ctk.CTkButton(af, text=R("🗑  ڕەشکردنەوە"), fg_color=C["red"],
                      hover_color="#c0392b", command=self._deactivate, **bk).pack(side="right", padx=4, pady=9)
        ctk.CTkButton(af, text=R("📊  Excel"), fg_color="#1E8449",
                      hover_color="#196F3D", width=110, font=FR, height=34,
                      command=self._export_excel).pack(side="left", padx=8, pady=9)

    # ── پانێلی مێژووی خولەکان ────────────────────────────
    def _build_history_panel(self):
        hp = ctk.CTkFrame(self, fg_color=C["bg_card"], corner_radius=0)
        hp.pack(fill="x")
        ctk.CTkLabel(hp, text=R("📜  مێژووی خولەکانی مووچەدان"),
                     font=FL, text_color=C["text_sec"]).pack(side="right", padx=18, pady=6)

        hf = ctk.CTkFrame(hp, fg_color=C["bg_card"])
        hf.pack(fill="x", padx=12, pady=(0, 8))

        cols = ("مانگ", "کارمەند", "کۆی مووچە", "کات", "")
        self.hist_tree = ttk.Treeview(hf, columns=cols, show="headings",
                                       height=4, style="E.Treeview")
        widths2 = {"مانگ": 160, "کارمەند": 90, "کۆی مووچە": 170, "کات": 160, "": 80}
        for col in cols:
            self.hist_tree.heading(col, text=R(col), anchor="e")
            self.hist_tree.column(col, width=widths2.get(col, 100), anchor="e")
        self.hist_tree.tag_configure("odd",  background=C["row_odd"])
        self.hist_tree.tag_configure("even", background=C["row_even"])
        self.hist_tree.bind("<Double-1>", self._open_cycle_detail)
        self.hist_tree.pack(fill="x")

    # ── باری دیکەی نووسین ─────────────────────────────────
    def _build_statusbar(self):
        sb = ctk.CTkFrame(self, fg_color=C["bg_main"], height=26, corner_radius=0)
        sb.pack(fill="x", side="bottom"); sb.pack_propagate(False)
        self.status_lbl = ctk.CTkLabel(sb, text=R("ئامادەیە"), font=("Segoe UI", 10),
                                        text_color=C["text_muted"])
        self.status_lbl.pack(side="right", padx=12)

    # ── نوێکردنەوەی داتا ──────────────────────────────────
    def refresh(self, keyword: str = ""):
        # تریبڵی سەرەکی
        for r in self.tree.get_children(): self.tree.delete(r)
        emps = search_employees(keyword) if keyword else get_all_employees()
        total_sal = sum(e.base_salary for e in emps)

        for i, emp in enumerate(emps):
            tag = "odd" if i % 2 == 0 else "even"
            self.tree.insert("", "end", iid=str(emp.id),
                values=(i+1, R(emp.name), R(emp.role), emp.phone or "—",
                        f"{emp.base_salary:,.0f}  د.ع",
                        emp.joined_date, R("چالاک")),
                tags=(tag,))

        self.kpi_total.configure(text=R(f"کۆی مووچەکان:  {total_sal:,.0f}  د.ع"))
        self.kpi_count.configure(text=R(f"ژمارەی کارمەند:  {len(emps)}"))

        # پێشبینی خولی مانگانە
        try:
            preview = get_current_payroll_preview()
            now = datetime.now()
            months_ku = {1:"کانوونی دووەم",2:"شوبات",3:"ئازار",4:"نیسان",
                         5:"ئایار",6:"حوزەیران",7:"تەممووز",8:"ئاب",
                         9:"ئەیلوول",10:"تشرینی یەکەم",11:"تشرینی دووەم",12:"کانوونی یەکەم"}
            mn = months_ku.get(now.month, "")
            if preview["already_run"]:
                self.payroll_status_lbl.configure(
                    text=R(f"✓  خولی {mn} {now.year} پێشتر کرابووە"),
                    text_color=C["payroll_done"])
                self.payroll_btn.configure(state="disabled", fg_color=C["text_muted"])
            else:
                self.payroll_status_lbl.configure(
                    text=R(f"خولی {mn} {now.year}:  {preview['employee_count']} کارمەند  |  {preview['total_salaries']:,.0f} د.ع"),
                    text_color=C["text_sec"])
                self.payroll_btn.configure(state="normal", fg_color=C["payroll_btn"])
        except Exception:
            pass

        # مێژووی خولەکان
        for r in self.hist_tree.get_children(): self.hist_tree.delete(r)
        for i, cyc in enumerate(get_payroll_history(limit=6)):
            tag = "odd" if i % 2 == 0 else "even"
            self.hist_tree.insert("", "end", iid=str(cyc.id),
                values=(R(cyc.month_label), str(cyc.employee_count),
                        f"{cyc.total_salaries:,.0f}  د.ع",
                        cyc.executed_at[:16], R("کلیک بکە")),
                tags=(tag,))

        self._set_status(f"{len(emps)} کارمەند بارکرا")

    def _set_status(self, msg): self.status_lbl.configure(text=R(msg))

    def _get_selected(self) -> Optional[Employee]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تێبینی", R("تکایە کارمەندێک هەڵبژێرە"), parent=self)
            return None
        try: return get_employee_by_id(int(sel[0]))
        except EmployeeNotFoundError as e:
            messagebox.showerror("هەڵە", str(e), parent=self); return None

    def _on_select(self, _=None): pass

    def _export_excel(self):
        try:
            import sys, os
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
            from excel_exporter import export_employees
            out = filedialog.asksaveasfilename(
                defaultextension=".xlsx", filetypes=[("Excel","*.xlsx")],
                initialfile="کارمەندەکان.xlsx",
                title="شوێنی خەزنکردنی Excel", parent=self)
            if not out: return
            path = export_employees(output_path=out)
            messagebox.showinfo("سەرکەوتوو",
                R(f"✓  فایلی Excel-ی کارمەندەکان ئەکسپۆرتکرا\n{path}"), parent=self)
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)

    def _open_add(self):
        def done(msg): self.refresh(); self._set_status(msg)
        EmployeeFormDialog(self, on_success=done)

    def _open_edit(self):
        emp = self._get_selected()
        if not emp: return
        def done(msg): self.refresh(); self._set_status(msg)
        EmployeeFormDialog(self, on_success=done, emp_id=emp.id)

    def _deactivate(self):
        emp = self._get_selected()
        if not emp: return
        if not messagebox.askyesno("پشتڕاستکردنەوە",
            R(f"ئایا دڵنیایت لە ڕەشکردنەوەی  «{emp.name}»؟\nتۆمارەکانی تر ناسڕێنەوە."),
            parent=self): return
        try:
            deactivate_employee(emp.id); self.refresh()
            self._set_status(f"«{emp.name}» ڕەشکرایەوە")
        except Exception as e:
            messagebox.showerror("هەڵە", str(e), parent=self)

    def _open_payroll_dialog(self):
        def do_payroll(notes):
            now = datetime.now()
            try:
                cycle = run_payroll_cycle(now.year, now.month, notes=notes)
                self.refresh()
                messagebox.showinfo("سەرکەوتوو",
                    R(f"✓  خولی مووچەدان بەسەرکەوتووی کرا\n\n"
                      f"مانگ:  {cycle.month_label}\n"
                      f"ژمارەی کارمەند:  {cycle.employee_count}\n"
                      f"کۆی مووچە:  {cycle.total_salaries:,.0f}  د.ع"),
                    parent=self)
            except PayrollAlreadyRunError as e:
                messagebox.showerror("هەڵە", R(str(e)), parent=self)
            except NoActiveEmployeesError:
                messagebox.showerror("هەڵە", R("هیچ کارمەندێکی چالاک نەدۆزرایەوە"), parent=self)
            except Exception as e:
                messagebox.showerror("هەڵەی سیستەم", str(e), parent=self)
        PayrollConfirmDialog(self, on_confirm=do_payroll)

    def _open_cycle_detail(self, _=None):
        sel = self.hist_tree.selection()
        if not sel: return
        history = get_payroll_history(limit=24)
        cycle_id = int(sel[0])
        for cyc in history:
            if cyc.id == cycle_id:
                CycleDetailDialog(self, cyc); return
