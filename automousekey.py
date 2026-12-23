# -*- coding: utf-8 -*-
"""
Automousekey - บันทึกเมาส์/คีย์บอร์ด เล่นซ้ำแบบวนลูป แก้ไขรายการได้ ซ่อนที่ไอคอนมุมขวาล่างได้
ต้องติดตั้ง: pip install -r requirements.txt

  F9  = เริ่ม / หยุด บันทึก
  F10 = เริ่ม / หยุด เล่นซ้ำ (หยุดแล้วหน้าต่างโปรแกรมกลับมา)
  หยุดฉุกเฉิน: ลากเมาส์ไปมุมซ้ายบนสุดของจอหลัก
"""
import copy
import gc
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

import updater
from version import VERSION

IS_WIN = sys.platform == "win32"
if IS_WIN:  # ให้พิกัดเมาส์ตรงกับจอจริงเมื่อ Windows ตั้งค่าขยายจอ
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    from pynput import keyboard, mouse
except ImportError:
    tk.Tk().withdraw()
    messagebox.showerror("ไม่พบ pynput", "กรุณาติดตั้งก่อนด้วยคำสั่ง:\n\npip install -r requirements.txt")
    sys.exit(1)

from steps import (ACTS, KEY_ACTS, KEY_CHOICES, MOUSE_ACTS, analyze, body, combo_text, describe, dict_to_key,
                   group_events, key_id, key_to_dict, lead, make_events, move_events, parse_keys, retime,
                   set_lead, start_times)

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:
    pystray = None

HOTKEY_RECORD = keyboard.Key.f9
HOTKEY_PLAY = keyboard.Key.f10
MOVE_INTERVAL = 0.015
APP = "Automousekey"
FONT, BOLD, SMALL = ("Tahoma", 10), ("Tahoma", 10, "bold"), ("Tahoma", 9)
BG, INK, MUTED, LINE, FIELD, ACC = "#f6f8fa", "#17202a", "#5a6673", "#cfd6dd", "#ffffff", "#1769c2"
RED, GREEN, GREY = "#c42b2b", "#1b7a3d", "#4b5663"


def resource(name):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), name)


def make_button(parent, text, cmd, color=None, **kw):
    b = tk.Button(parent, text=text, command=cmd, font=BOLD if color else FONT, relief="flat", bd=0, padx=10, pady=5,
                  bg=color or FIELD, fg="white" if color else INK, activebackground=color or "#e3ecf6",
                  activeforeground="white" if color else INK, disabledforeground="#e6e9ec" if color else "#a3acb5",
                  highlightthickness=1, highlightbackground=color or LINE, highlightcolor=ACC, cursor="hand2", **kw)
    return b


def make_entry(parent, var, width=10):
    return tk.Entry(parent, textvariable=var, width=width, font=FONT, relief="flat", bg=FIELD, fg=INK,
                    disabledbackground="#e9edf1", highlightthickness=1, highlightbackground=LINE, highlightcolor=ACC)

# ==================== ฟอร์มแก้ไข / แทรกรายการ ====================
class StepForm(tk.Frame):
    def __init__(self, editor, mode, index, act=None):
        super().__init__(editor, bg=BG, highlightthickness=2, highlightbackground=ACC, padx=12, pady=8)
        self.ed, self.app, self.mode, self.index = editor, editor.app, mode, index
        self.captured = None
        self.old = analyze(self.app.steps[index]) if mode == "edit" else None
        s = dict(self.old or {})
        x, y = self.app.mouse_ctl.position if mode == "insert" else (640, 360)
        base = {"x": int(x), "y": int(y), "x2": int(x) + 120, "y2": int(y), "dy": -3, "keys": "", "sec": 1.0, "n": 1}
        self.v = {k: tk.StringVar(value=str(s.get(k, d))) for k, d in base.items()}
        self.text0 = s.get("text", "")
        self.act = tk.StringVar(value=act or s.get("act") or s.get("label"))
        if mode == "edit":
            self.start = start_times(self.app.steps)[index]
            self.time = tk.StringVar(value=f"{self.start:.2f}")
            self.shift = tk.BooleanVar(value=False)
        else:
            self.delay = tk.StringVar(value="0.5")
            self.pos = tk.StringVar(value=str(index + 1))
        self.build()

    def build(self):
        self.cells = 0
        for w in self.winfo_children():
            w.destroy()
        act = self.act.get()
        title = f"แก้ไขรายการที่ {self.index + 1}" if self.mode == "edit" else "แทรกรายการ"
        tk.Label(self, text=title, font=BOLD, bg=BG, fg=INK).grid(row=0, column=0, columnspan=4, sticky="w")
        acts = ACTS
        if self.mode == "insert":
            bar = tk.Frame(self, bg=BG)
            bar.grid(row=0, column=1, columnspan=3, sticky="e")
            for name, group in (("เมาส์", MOUSE_ACTS), ("คีย์บอร์ด", KEY_ACTS), ("รอเวลา", ["รอ"])):
                on = act in group
                acts = group if on else acts
                make_button(bar, name, lambda g=group: self.set_act(g[0]), ACC if on else None).pack(side="left", padx=2)
        else:
            self.entry("วินาทีที่", self.time)
        if act in ACTS:
            box = self.cell("การกระทำ", ttk.Combobox(self, textvariable=self.act, values=acts, state="readonly",
                                                    font=FONT, width=17))
            box.bind("<<ComboboxSelected>>", lambda e: self.build())
        else:
            self.cell("การกระทำ", tk.Label(self, text=act + "  (แก้ได้เฉพาะเวลา)", font=FONT, bg=BG, fg=MUTED))
        if act in MOUSE_ACTS:
            first = "จุดเริ่ม (x, y)" if act == "ลากเมาส์" else "ตำแหน่ง (x, y)"
            self.point(first, "x", "y")
            if act == "ลากเมาส์":
                self.point("จุดปล่อย (x, y)", "x2", "y2")
            if act == "หมุนลูกกลิ้ง":
                self.entry("จำนวน (+ขึ้น / -ลง)", self.v["dy"])
        elif act == "กดปุ่ม":
            f = tk.Frame(self, bg=BG)
            ttk.Combobox(f, textvariable=self.v["keys"], values=KEY_CHOICES, font=FONT, width=13).pack(side="left")
            self.cap_btn = make_button(f, "จับปุ่ม", self.capture, takefocus=0)
            self.cap_btn.pack(side="left", padx=4)
            self.cell("กดปุ่มอะไร", f)
        elif act == "พิมพ์ข้อความ":
            self.text = tk.Text(self, width=30, height=3, font=FONT, relief="flat", bg=FIELD, fg=INK,
                                highlightthickness=1, highlightbackground=LINE, highlightcolor=ACC)
            self.text.insert("1.0", self.text0)
            self.cell("ข้อความอะไร", self.text)
        elif act == "รอ":
            self.entry("รอกี่วินาที", self.v["sec"])
        if act in ACTS and act not in ("รอ", "เลื่อนเมาส์"):
            self.entry("จำนวนครั้ง", self.v["n"])
        if self.mode == "insert":
            if act != "รอ":
                self.entry("ดีเลย์ก่อนรายการต่อไป (วินาที)", self.delay)
            self.entry("แทรกเป็นลำดับที่", self.pos)
        else:
            tk.Checkbutton(self, text="เลื่อนเวลารายการถัดไปทั้งหมดตามไปด้วย", variable=self.shift, font=FONT, bg=BG,
                           fg=INK, activebackground=BG, selectcolor=FIELD, highlightthickness=0).grid(row=20, column=0, columnspan=4, sticky="w")
        f = tk.Frame(self, bg=BG)
        f.grid(row=21, column=0, columnspan=4, sticky="e", pady=(6, 0))
        make_button(f, "บันทึก" if self.mode == "edit" else "แทรก", self.ok, ACC).pack(side="left", padx=4)
        make_button(f, "ยกเลิก" if self.mode == "edit" else "ปิดกล่อง", self.ed.close_form).pack(side="left")
        self.bind_all("<Escape>", lambda e: self.app.capture_cb or self.ed.close_form())

    def cell(self, label, widget):
        r, c = divmod(self.cells, 2)
        self.cells += 1
        tk.Label(self, text=label, font=FONT, bg=BG, fg=INK).grid(row=r + 1, column=c * 2, sticky="e", padx=(8, 4), pady=3)
        widget.grid(row=r + 1, column=c * 2 + 1, sticky="w", pady=3)
        widget.lift()
        return widget

    def entry(self, label, var):
        e = self.cell(label, make_entry(self, var, 10))
        e.bind("<Return>", lambda ev: self.ok())

    def point(self, label, kx, ky):
        f = tk.Frame(self, bg=BG)
        for k in (kx, ky):
            e = make_entry(f, self.v[k], 5)
            e.pack(side="left", padx=(0, 3), ipady=3)
            e.bind("<Return>", lambda ev: self.ok())
        b = make_button(f, "ชี้บนจอ", lambda: self.pick(kx, ky, b))
        b.pack(side="left")
        self.cell(label, f)

    def set_act(self, act):
        self.act.set(act)
        self.build()

    def capture(self):
        self.focus_set()
        self.cap_btn.config(text="กดปุ่มได้เลย", state="disabled")
        self.app.start_capture(self.captured_keys)

    def captured_keys(self, keys):
        if self.winfo_exists() and self.cap_btn.winfo_exists():
            self.v["keys"].set(combo_text(keys))
            self.captured = (self.v["keys"].get(), [keys])
            self.cap_btn.config(text="จับปุ่ม", state="normal")

    def pick(self, kx, ky, btn, left=3):
        if not btn.winfo_exists():
            return
        if left:
            btn.config(text=f"ชี้ค้างไว้ {left}", state="disabled")
            self.after(1000, lambda: self.pick(kx, ky, btn, left - 1))
            return
        x, y = self.app.mouse_ctl.position
        self.v[kx].set(str(int(x)))
        self.v[ky].set(str(int(y)))
        btn.config(text="ชี้บนจอ", state="normal")

    def number(self, var, name, kind=float, low=0.0, high=1e6):
        try:
            v = kind(var.get().strip())
        except ValueError:
            raise ValueError(f"{name} ต้องเป็นตัวเลข" + ("จำนวนเต็ม" if kind is int else ""))
        if not low <= v <= high:
            raise ValueError(f"{name} ต้องอยู่ระหว่าง {low:g} ถึง {high:g}")
        return v

    def read(self):
        """อ่านค่าจากฟอร์ม"""
        act, s = self.act.get(), {}
        s["act"] = act
        if act in MOUSE_ACTS:
            for k in ("x", "y") + (("x2", "y2") if act == "ลากเมาส์" else ()):
                s[k] = self.number(self.v[k], "ตำแหน่ง", int, -100000, 100000)
            if act == "ลากเมาส์" and abs(s["x"] - s["x2"]) + abs(s["y"] - s["y2"]) <= 8:
                raise ValueError("จุดเริ่มกับจุดปล่อยใกล้กันเกินไป")
            if act == "หมุนลูกกลิ้ง":
                s["dy"] = self.number(self.v["dy"], "จำนวนที่หมุน", int, -500, 500)
                if not s["dy"]:
                    raise ValueError("จำนวนที่หมุนต้องไม่เป็น 0")
        elif act == "กดปุ่ม":
            s["keys"] = self.v["keys"].get().strip()
        elif act == "พิมพ์ข้อความ":
            s["text"] = self.text.get("1.0", "end-1c")
            if not s["text"]:
                raise ValueError("กรุณาใส่ข้อความที่ต้องการพิมพ์")
        elif act == "รอ":
            s["sec"] = self.number(self.v["sec"], "เวลารอ")
        s["n"] = 1 if act in ("รอ", "เลื่อนเมาส์") else self.number(self.v["n"], "จำนวนครั้ง", int, 1, 1000)
        return s

    def combos(self, s):
        if s["act"] != "กดปุ่ม":
            return None
        if self.captured and self.captured[0] == s["keys"]:
            return self.captured[1]
        return parse_keys(s["keys"])

    def ok(self):
        try:
            self.save_edit() if self.mode == "edit" else self.save_insert()
        except ValueError as e:
            messagebox.showerror("ข้อมูลไม่ถูกต้อง", str(e), parent=self.ed)

    def save_edit(self):
        app, i = self.app, self.index
        t, step = self.number(self.time, "วินาทีที่"), copy.deepcopy(app.steps[i])
        if self.old["act"]:
            s = self.read()
            changed = {k for k in s if s[k] != self.old.get(k)}
            if self.captured and self.captured[0] == s.get("keys"):
                changed.add("keys")
            if changed and changed <= {"x", "y", "x2", "y2"} and s["act"] == self.old["act"] and s["n"] == 1:
                move_events(step["events"], self.old, s)
            elif changed:
                first = step["events"][0]["delay"]
                step["events"] = make_events(s, self.combos(s))
                step["events"][0]["delay"] = first
                step["n"] = s["n"]
            if changed & {"x", "y"} and step["pre"]:
                step["pre"][-1].update(x=s["x"], y=s["y"])
        app.push_undo()
        starts = start_times(app.steps)
        app.steps[i] = step
        if self.time.get().strip() != f"{self.start:.2f}":
            if self.shift.get():
                starts = [x + t - self.start if k > i else x for k, x in enumerate(starts)]
            starts[i] = t
        order = sorted(range(len(starts)), key=lambda k: starts[k])  # เวลาใหม่อาจทำให้ลำดับเปลี่ยน
        app.steps = [app.steps[k] for k in order]
        retime(app.steps, [starts[k] for k in order])
        self.ed.close_form()
        app.steps_changed([order.index(i)])

    def save_insert(self):
        app, s = self.app, self.read()
        gap = 0.0 if s["act"] == "รอ" else self.number(self.delay, "ดีเลย์")
        at = self.number(self.pos, "ลำดับที่", int, 1) - 1
        at = min(at, len(app.steps))
        step = {"pre": [], "events": make_events(s, self.combos(s)), "n": s["n"], "after": gap}
        app.push_undo()
        if at < len(app.steps):  # เริ่มแทนเวลาของรายการเดิม แล้วรายการเดิมตามหลัง
            step["events"][0]["delay"] = lead(app.steps[at])
            set_lead(app.steps[at], gap)
        else:
            step["events"][0]["delay"] = app.steps[-1].get("after", 0.5) if app.steps else 0.0
        app.steps.insert(at, step)
        app.steps_changed([at])
        self.pos.set(str(at + 2))


# ==================== หน้าต่างรายการที่จดจำ ====================
class Editor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root, bg=BG)
        self.app, self.form = app, None
        self.title("รายการที่จดจำ")
        app.set_icon(self)
        self.geometry(f"{int(760 * app.k)}x{int(600 * app.k)}")
        self.minsize(int(700 * app.k), int(420 * app.k))
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.buttons = []
        bar = tk.Frame(self, bg=BG, padx=10)
        bar.pack(fill="x", pady=(10, 4))
        for text, cmd in (("แก้ไข", self.edit), ("ลบ", self.delete), ("ทำสำเนา", self.duplicate),
                          ("▲ ขึ้น", lambda: self.move(-1)), ("▼ ลง", lambda: self.move(1)), ("ย้อนกลับ", app.undo)):
            self.add_btn(bar, text, cmd)
        bar = tk.Frame(self, bg=BG, padx=10)
        bar.pack(fill="x", pady=(0, 6))
        for text, act in (("+ ปุ่มกด", "กดปุ่ม"), ("+ ข้อความ", "พิมพ์ข้อความ"), ("+ คลิก", "คลิกซ้าย"),
                          ("+ รอเวลา", "รอ"), ("+ แทรกตามลำดับ", "คลิกซ้าย")):
            self.add_btn(bar, text, lambda a=act: self.insert(a))
        self.box = box = tk.Frame(self, bg=BG, padx=10)
        box.pack(fill="both", expand=True, pady=(0, 10))
        st = ttk.Style(self)
        st.configure("M.Treeview", font=FONT, rowheight=int(30 * app.k), background=FIELD, fieldbackground=FIELD,
                     foreground=INK, bordercolor=LINE, borderwidth=1)
        st.configure("M.Treeview.Heading", font=BOLD, background="#e9eef3", foreground=INK, relief="flat", padding=5)
        st.map("M.Treeview", background=[("selected", ACC)], foreground=[("selected", "white")])
        self.tree = ttk.Treeview(box, columns=("n", "t", "a", "d", "e"), show="headings", style="M.Treeview")
        for c, text, w, anchor in (("n", "ที่", 45, "center"), ("t", "วินาที", 75, "e"), ("a", "การกระทำ", 220, "w"),
                                   ("d", "รายละเอียด", 280, "w"), ("e", "", 70, "center")):
            self.tree.heading(c, text=text, anchor=anchor)
            self.tree.column(c, width=int(w * app.k), anchor=anchor, stretch=c in "ad")
        sb = ttk.Scrollbar(box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<ButtonRelease-1>", self.on_click)
        self.tree.bind("<Double-1>", lambda e: self.tree.identify_row(e.y) and self.edit())
        self.tree.bind("<Return>", lambda e: self.edit())
        self.tree.bind("<Delete>", lambda e: self.delete())
        self.refresh()

    def add_btn(self, parent, text, cmd):
        b = make_button(parent, text, lambda: None if self.locked() else cmd())
        b.pack(side="left", padx=(0, 6))
        self.buttons.append(b)

    def on_click(self, e):
        if self.tree.identify_column(e.x) == "#5" and self.tree.identify_row(e.y):
            self.tree.selection_set(self.tree.identify_row(e.y))
            self.edit()

    def set_enabled(self, on):
        for b in self.buttons:
            b.config(state="normal" if on else "disabled")
        if not on:
            self.close_form()

    def open_form(self, form):
        self.close_form()
        self.form = form
        form.pack(fill="x", padx=10, pady=(0, 8), before=self.box)
        self.update_idletasks()
        if self.selected():
            self.tree.see(str(self.selected()[0]))

    def close_form(self):
        if self.form:
            self.app.capture_cb = None
            self.unbind_all("<Escape>")
            self.form.destroy()
            self.form = None
            self.app.root.after(100, gc.collect)  # เก็บกวาดตัวแปรหน้าจอในเธรดหลัก

    def refresh(self, select=None):
        self.tree.delete(*self.tree.get_children())
        steps = self.app.steps
        for i, (s, t) in enumerate(zip(steps, start_times(steps))):
            self.tree.insert("", "end", iid=str(i), values=(i + 1, f"{t:.2f}", *describe(s), "แก้ไข"))
        if select:
            self.select(select)

    def select(self, rows):
        rows = [str(r) for r in rows if 0 <= r < len(self.app.steps)]
        self.tree.selection_set(rows)
        if rows:
            self.tree.focus(rows[0])
            self.tree.see(rows[-1])

    def selected(self):
        return sorted(int(i) for i in self.tree.selection())

    def locked(self):
        return self.app.recording or self.app.playing

    def edit(self):
        rows = self.selected()
        if rows and not self.locked():
            self.open_form(StepForm(self, "edit", rows[0]))

    def insert(self, act):
        rows = self.selected()
        self.open_form(StepForm(self, "insert", rows[-1] + 1 if rows else len(self.app.steps), act))

    def delete(self):
        rows = self.selected()
        if not rows or self.locked():
            return
        self.close_form()
        self.app.push_undo()
        for i in reversed(rows):
            del self.app.steps[i]
        self.app.steps_changed([min(rows[0], len(self.app.steps) - 1)])

    def duplicate(self):
        rows = self.selected()
        if not rows:
            return
        self.close_form()
        self.app.push_undo()
        pos = rows[-1] + 1
        self.app.steps[pos:pos] = [copy.deepcopy(self.app.steps[i]) for i in rows]
        self.app.steps_changed(range(pos, pos + len(rows)))

    def move(self, d):
        rows, steps = self.selected(), self.app.steps
        if not rows or rows[0] + d < 0 or rows[-1] + d >= len(steps):
            return
        self.close_form()
        self.app.push_undo()
        for i in (rows if d < 0 else reversed(rows)):
            steps[i], steps[i + d] = steps[i + d], steps[i]
        self.app.steps_changed([i + d for i in rows])


# ==================== โปรแกรมหลัก ====================
class MacroApp:
    def __init__(self, root):
        self.root = root
        self.k = root.winfo_fpixels("1i") / 96  # จอขยาย 125%, 150% ...
        self.steps, self.raw, self.undo_stack = [], [], []
        self.recording = self.playing = self.dirty = False
        self.hidden = False
        self.stop_play = threading.Event()
        self.play_thread = None
        self.last_time = self.last_move = 0.0
        self.record_moves = True
        self.ui_queue = queue.Queue()
        self.mouse_ctl, self.kb_ctl = mouse.Controller(), keyboard.Controller()
        self.rec_listeners = []
        self.editor = None
        self.editor_was_open = False
        self.hot_down = set()
        self.capture_cb = None
        self.cap_keys, self.cap_down = [], set()
        self.tray = None
        self.pending = None  # (รุ่น, ไฟล์ติดตั้ง) ที่ดาวน์โหลดแล้ว
        self.checking = False

        self.build_ui()
        self.hotkey_listener = keyboard.Listener(on_press=self.on_hotkey, on_release=self.on_hotkey_up)
        self.hotkey_listener.daemon = True
        self.hotkey_listener.start()
        self.start_tray()
        root.after(50, self.process_ui_queue)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Unmap>", self.on_minimize)
        if "--updated" in sys.argv:
            self.set_status(f"อัปเดตเป็นรุ่น {VERSION} แล้ว", GREEN)
        if updater.enabled():
            root.after(500, self.check_update)

    def set_icon(self, win):
        if IS_WIN:
            try:
                win.iconbitmap(resource("assets/icon.ico"))
            except tk.TclError:
                pass

    # ---------------- หน้าจอ ----------------
    def build_ui(self):
        global FONT, BOLD, SMALL
        r = self.root
        family = next((f for f in ("Leelawadee UI", "Tahoma", "Loma") if f in tkfont.families()), "TkDefaultFont")
        FONT, BOLD, SMALL = (family, 10), (family, 10, "bold"), (family, 9)
        st = ttk.Style(r)
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=FIELD, background=FIELD, bordercolor=LINE, arrowcolor=INK, padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", INK)],
               selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", INK)])
        r.option_add("*TCombobox*Listbox.font", FONT)
        r.title(APP)
        self.set_icon(r)
        r.configure(bg=BG)
        r.resizable(False, False)
        r.attributes("-topmost", True)
        top = tk.Frame(r, bg=BG, padx=14, pady=12)
        top.pack()
        top.columnconfigure((0, 1), weight=1, uniform="b")

        def pair(row, a, b, pady=4):
            a.grid(row=row, column=0, sticky="ew", padx=(0, 4), pady=pady)
            b.grid(row=row, column=1, sticky="ew", padx=(4, 0), pady=pady)
        self.status_lbl = tk.Label(top, text="พร้อมใช้งาน", font=(family, 13, "bold"), fg="white", bg=GREY,
                                   width=36, pady=8)
        self.status_lbl.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        self.btn_rec = make_button(top, "", self.toggle_record, RED)
        self.btn_play = make_button(top, "", self.toggle_play, GREEN)
        pair(1, self.btn_rec, self.btn_play)
        pair(2, make_button(top, "รายการที่จดจำ", self.open_editor), make_button(top, "ซ่อนมุมขวาล่าง", self.hide))
        self.count_lbl = tk.Label(top, font=SMALL, bg=BG, fg=MUTED)
        self.count_lbl.grid(row=3, column=0, columnspan=2, sticky="w")
        tk.Frame(top, bg=LINE, height=1).grid(row=4, column=0, columnspan=2, sticky="ew", pady=6)

        opt = tk.Frame(top, bg=BG)
        opt.grid(row=5, column=0, columnspan=2, sticky="ew")
        opt.columnconfigure(0, weight=1)
        self.loops_var, self.gap_var = tk.StringVar(value="1"), tk.StringVar(value="1")
        self.speed_var, self.countdown_var = tk.StringVar(value="1"), tk.StringVar(value="3")
        self.inf_var, self.rec_move_var = tk.BooleanVar(value=False), tk.BooleanVar(value=True)

        def check(row, text, var, cmd=None):
            tk.Checkbutton(opt, text=text, variable=var, command=cmd, font=FONT, bg=BG, fg=INK, activebackground=BG,
                           selectcolor=FIELD, highlightthickness=0).grid(row=row, column=0, columnspan=2, sticky="w")

        def field(row, text, var, lo, hi, inc):
            tk.Label(opt, text=text, font=FONT, bg=BG, fg=INK).grid(row=row, column=0, sticky="w", pady=3)
            sp = tk.Spinbox(opt, textvariable=var, from_=lo, to=hi, increment=inc, width=9, font=FONT, relief="flat",
                            bg=FIELD, fg=INK, disabledbackground="#e9edf1", buttonbackground=BG, highlightthickness=1,
                            highlightbackground=LINE, highlightcolor=ACC)
            sp.grid(row=row, column=1, pady=3, ipady=3)
            return sp
        loops = field(0, "จำนวนรอบ", self.loops_var, 1, 100000, 1)
        check(1, "ไม่จำกัดจำนวนรอบ", self.inf_var,
              lambda: loops.config(state="disabled" if self.inf_var.get() else "normal"))
        field(2, "พักระหว่างรอบ (วินาที)", self.gap_var, 0, 3600, 0.5)
        field(3, "ความเร็ว (เท่า)", self.speed_var, 0.25, 10, 0.25)
        field(4, "นับถอยหลังก่อนเล่น (วินาที)", self.countdown_var, 0, 30, 1)
        check(5, "บันทึกการเลื่อนเมาส์ด้วย", self.rec_move_var)
        pair(6, make_button(top, "บันทึกไฟล์", self.save_file), make_button(top, "เปิดไฟล์", self.load_file), 8)
        tk.Label(top, text="F9 เริ่มหรือหยุดการบันทึก   F10 เริ่มหรือหยุดการทำงาน\n"
                           "หยุดฉุกเฉิน: ลากเมาส์ไปมุมซ้ายบนสุดของจอ",
                 font=SMALL, bg=BG, fg=MUTED).grid(row=7, column=0, columnspan=2)
        foot = tk.Frame(top, bg=BG)
        foot.grid(row=8, column=0, columnspan=2, pady=(4, 0))
        self.ver_lbl = tk.Label(foot, text=f"รุ่น {VERSION}", font=SMALL, bg=BG, fg=MUTED)
        self.ver_lbl.pack(side="left")
        if updater.enabled():
            link = tk.Label(foot, text="ตรวจหาอัปเดต", font=SMALL, bg=BG, fg=ACC, cursor="hand2")
            link.pack(side="left", padx=8)
            link.bind("<Button-1>", lambda e: self.check_update(manual=True))
        self.refresh_buttons()

    def set_status(self, text, color):
        self.ui_queue.put(lambda: self.status_lbl.config(text=text, bg=color))

    def process_ui_queue(self):
        try:
            while True:
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        if self.recording:
            self.count_lbl.config(text=f"บันทึกแล้ว {len(self.raw)} เหตุการณ์")
        self.root.after(50, self.process_ui_queue)

    def refresh_buttons(self):
        self.btn_rec.config(text="■ หยุดการบันทึก (F9)" if self.recording else "● เริ่ม / หยุดการบันทึก (F9)",
                            state="disabled" if self.playing else "normal")
        self.btn_play.config(text="■ หยุดการทำงาน (F10)" if self.playing else "▶ เริ่ม / หยุดการทำงาน (F10)",
                             state="disabled" if self.recording else "normal")
        dur = sum(lead(s) + body(s) for s in self.steps)
        self.count_lbl.config(text=f"จดจำไว้ {len(self.steps)} รายการ  รอบละ {dur:.1f} วินาที")
        if self.editor:
            self.editor.set_enabled(not (self.recording or self.playing))
        self.update_tray()

    def open_editor(self):
        if self.editor is None:
            self.editor = Editor(self)
            self.editor.geometry(f"+{self.root.winfo_rootx() + self.root.winfo_width() + 20}+{self.root.winfo_rooty()}")
            self.refresh_buttons()
        self.editor.deiconify()
        self.editor.lift()

    # ---------------- แก้ไขขั้นตอน ----------------
    def push_undo(self):
        self.undo_stack.append(copy.deepcopy(self.steps))
        del self.undo_stack[:-30]

    def undo(self):
        if self.undo_stack:
            if self.editor:
                self.editor.close_form()
            self.steps = self.undo_stack.pop()
            self.steps_changed()

    def steps_changed(self, select=None):
        self.dirty = bool(self.steps)
        if self.editor:
            self.editor.refresh(select)
        self.refresh_buttons()

    # ---------------- ไอคอนมุมขวาล่าง ----------------
    def tray_image(self):
        color = "#e74c3c" if self.recording else "#27ae60" if self.playing else "#2c6fbb"
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=color)
        if self.playing:
            d.polygon((24, 16, 24, 48, 50, 32), fill="white")
        else:
            d.ellipse((20, 20, 44, 44), fill="white")
        return img

    def start_tray(self):
        if pystray is None:
            return

        def ui(fn):
            return lambda icon, item: self.ui_queue.put(fn)
        menu = pystray.Menu(
            pystray.MenuItem("แสดงหน้าต่าง", ui(self.tray_click), default=True),
            pystray.MenuItem("รายการที่จดจำ / แก้ไข", ui(lambda: (self.show(), self.open_editor()))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("เริ่ม / หยุดการบันทึก (F9)", ui(lambda: self.toggle_record("tray"))),
            pystray.MenuItem("เริ่ม / หยุดการทำงาน (F10)", ui(self.toggle_play)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("ออกจากโปรแกรม", ui(self.on_close)))
        try:
            self.tray = pystray.Icon(APP, self.tray_image(), APP, menu)
            self.tray.run_detached()
        except Exception:
            self.tray = None

    def tray_click(self):
        """คลิกไอคอน: ถ้ากำลังบันทึกให้หยุดบันทึก แล้วแสดงหน้าต่าง"""
        if self.recording:
            self.stop_record("icon")
        else:
            self.show()

    def update_tray(self):
        if self.tray:
            try:
                self.tray.icon = self.tray_image()
                self.tray.title = APP + (" - กำลังบันทึก (F9 = หยุด)" if self.recording else
                                                      " - กำลังทำงาน (F10 = หยุด)" if self.playing else "")
            except Exception:
                pass

    def on_minimize(self, event):
        if event.widget is self.root and not self.hidden and self.tray:
            self.root.after(50, lambda: self.root.state() == "iconic" and self.hide())

    def hide(self):
        if self.tray is None:  # ไม่มี pystray: ย่อหน้าต่างธรรมดาแทน จะได้ไม่หายไปเลย
            self.root.iconify()
            return
        if self.hidden:
            return
        self.hidden = True
        self.editor_was_open = bool(self.editor and self.editor.state() != "withdrawn")
        if self.editor_was_open:
            self.editor.withdraw()
        self.root.withdraw()

    def show(self):
        self.hidden = False
        self.root.deiconify()
        self.root.lift()
        if self.editor_was_open and self.editor:
            self.editor.deiconify()
        self.editor_was_open = False

    # ---------------- ปุ่มลัด / จับปุ่ม ----------------
    def on_hotkey(self, key):
        if key in (HOTKEY_RECORD, HOTKEY_PLAY):
            if key in self.hot_down:  # กดแช่ไว้: นับครั้งเดียว
                return
            self.hot_down.add(key)
            self.ui_queue.put((lambda: self.toggle_record("hotkey")) if key == HOTKEY_RECORD else self.toggle_play)
        elif self.capture_cb and key is not None:
            d = key_to_dict(key)
            if key_id(d) not in self.cap_down:
                self.cap_down.add(key_id(d))
                self.cap_keys.append(d)

    def on_hotkey_up(self, key):
        self.hot_down.discard(key)
        if self.capture_cb and key is not None:
            if self.cap_keys:  # ปล่อยปุ่มแรก = กดครบชุดแล้ว
                cb, keys = self.capture_cb, self.cap_keys
                self.capture_cb = None
                self.ui_queue.put(lambda: cb(keys))

    def start_capture(self, cb):
        self.cap_keys, self.cap_down = [], set()
        self.capture_cb = cb

    # ---------------- บันทึก ----------------
    def toggle_record(self, source="button"):
        if self.playing:
            return
        if self.recording:
            self.stop_record(source)
        else:
            self.start_record()

    def start_record(self):
        self.raw = []
        self.record_moves = self.rec_move_var.get()
        self.last_time, self.last_move = time.perf_counter(), 0.0
        self.recording = True
        self.rec_listeners = [
            mouse.Listener(on_move=self.rec_move, on_click=self.rec_click, on_scroll=self.rec_scroll),
            keyboard.Listener(on_press=lambda k: self.rec_key(k, True), on_release=lambda k: self.rec_key(k, False))]
        for lst in self.rec_listeners:
            lst.start()
        self.set_status("● กำลังบันทึก (F9 = หยุด)", RED)
        self.refresh_buttons()
        self.hide()

    def stop_record(self, source):
        self.recording = False
        for lst in self.rec_listeners:
            lst.stop()
        raw = list(self.raw)
        # ตัดคลิกที่ใช้กดหยุดในโปรแกรม (1 คลิก) หรือในเมนูไอคอน (2 คลิก) ออก
        for _ in range({"button": 1, "icon": 1, "tray": 2}.get(source, 0)):
            while raw and raw[-1]["type"] in ("click", "move"):
                ev = raw.pop()
                if ev["type"] == "click" and ev["pressed"]:
                    break
        clicks = [i for i, e in enumerate(raw) if e["type"] == "click"]
        if source == "icon" and clicks and raw[clicks[-1]]["button"] == "right":  # เปิดเมนูไอคอนด้วยคลิกขวา
            del raw[max(0, clicks[-1] - 1):]
        while source != "hotkey" and raw and raw[-1]["type"] == "move":  # ทางที่เลื่อนไปกดหยุด
            raw.pop()
        if self.steps:
            self.push_undo()
        self.steps = group_events(raw)
        self.set_status(f"บันทึกเสร็จ {len(self.steps)} ขั้นตอน", "#24425f")
        self.steps_changed()
        self.show()
        self.open_editor()

    def add_event(self, ev):
        now = time.perf_counter()
        ev["delay"] = round(now - self.last_time, 4)
        self.last_time = now
        self.raw.append(ev)

    def rec_move(self, x, y, *_):
        now = time.perf_counter()
        if self.recording and self.record_moves and now - self.last_move >= MOVE_INTERVAL:
            self.last_move = now
            self.add_event({"type": "move", "x": int(x), "y": int(y)})

    def rec_click(self, x, y, button, pressed, *_):
        if self.recording:
            self.add_event({"type": "click", "x": int(x), "y": int(y), "button": button.name, "pressed": pressed})

    def rec_scroll(self, x, y, dx, dy, *_):
        if self.recording:
            self.add_event({"type": "scroll", "x": int(x), "y": int(y), "dx": dx, "dy": dy})

    def rec_key(self, key, pressed):
        if self.recording and key is not None and key not in (HOTKEY_RECORD, HOTKEY_PLAY):
            self.add_event({"type": "key", "key": key_to_dict(key), "pressed": pressed})

    # ---------------- เล่นซ้ำ ----------------
    def toggle_play(self):
        if self.recording:
            return
        if self.playing:
            self.stop_play.set()
            return
        if not self.steps:
            messagebox.showinfo("ยังไม่มีข้อมูล", "กรุณากดบันทึก (F9) หรือเปิดไฟล์ก่อน")
            return
        try:
            loops, countdown = 0 if self.inf_var.get() else int(self.loops_var.get()), int(self.countdown_var.get())
            gap, speed = float(self.gap_var.get()), float(self.speed_var.get())
            if (loops < 1 and not self.inf_var.get()) or countdown < 0 or gap < 0 or speed <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("ค่าไม่ถูกต้อง", "กรุณากรอกตัวเลขในช่องตั้งค่าให้ถูกต้อง")
            return
        self.playing = True
        self.stop_play.clear()
        self.refresh_buttons()
        self.play_thread = threading.Thread(target=self.play_worker, daemon=True,
                                            args=(copy.deepcopy(self.steps), loops, gap, speed, countdown))
        self.play_thread.start()
        self.hide()

    def wait_until(self, deadline):
        """รอจนถึงเวลา คืนค่า False ถ้าถูกสั่งหยุด"""
        while True:
            x, y = self.mouse_ctl.position
            if 0 <= x <= 2 and 0 <= y <= 2:
                self.stop_play.set()
            if self.stop_play.is_set():
                return False
            left = deadline - time.perf_counter()
            if left <= 0:
                return True
            time.sleep(min(left, 0.02))

    def mark_row(self, i):
        def go():
            if self.editor and self.playing and self.editor.state() == "normal":
                self.editor.select([i])
        self.ui_queue.put(go)

    def play_worker(self, steps, loops, gap, speed, countdown):
        held_keys, held_btns, done, error = [], [], 0, None
        try:
            for i in range(countdown, 0, -1):
                self.set_status(f"จะเริ่มใน {i} วินาที...", "#9a5b00")
                if not self.wait_until(time.perf_counter() + 1):
                    return
            clock = time.perf_counter()
            while loops == 0 or done < loops:
                self.set_status(f"▶ รอบที่ {done + 1}/{loops or '∞'}  (F10 = หยุด)", GREEN)
                for i, step in enumerate(steps):
                    self.mark_row(i)
                    for ev in step["pre"] + step["events"]:
                        # นับจากเวลาเป้าหมาย ไม่ใช่เวลาจริง เวลาจึงไม่คลาดเคลื่อนสะสม
                        clock += ev["delay"] / speed
                        if not self.wait_until(clock):
                            return
                        self.play_event(ev, held_keys, held_btns)
                        if ev["type"] == "text":
                            clock = max(clock, time.perf_counter())
                done += 1
                if loops == 0 or done < loops:
                    clock = max(clock, time.perf_counter()) + max(gap, 0.01)
                    if not self.wait_until(clock):
                        return
        except Exception as e:
            error = e
        finally:
            for k in reversed(held_keys):  # ป้องกัน Ctrl/Shift ค้าง
                try:
                    self.kb_ctl.release(k)
                except Exception:
                    pass
            for b in held_btns:
                try:
                    self.mouse_ctl.release(b)
                except Exception:
                    pass
            self.playing = False
            if error:
                self.set_status(f"หยุดเพราะข้อผิดพลาด: {error}"[:45], RED)
            elif self.stop_play.is_set():
                self.set_status(f"หยุดแล้ว (ครบ {done} รอบ)", GREY)
            else:
                self.set_status(f"ทำงานเสร็จ {done} รอบ", "#24425f")
            self.ui_queue.put(self.refresh_buttons)
            self.ui_queue.put(self.show)

    def play_event(self, ev, held_keys, held_btns):
        t = ev["type"]
        if t in ("move", "click", "scroll"):
            self.mouse_ctl.position = (ev["x"], ev["y"])
        if t == "click":
            ctl, obj, held = self.mouse_ctl, getattr(mouse.Button, ev["button"]), held_btns
        elif t == "key":
            ctl, obj, held = self.kb_ctl, dict_to_key(ev["key"]), held_keys
        else:
            if t == "scroll":
                self.mouse_ctl.scroll(ev["dx"], ev["dy"])
            elif t == "text":
                for ch in ev["text"]:
                    if self.stop_play.is_set():
                        return
                    self.kb_ctl.type(ch)
                    time.sleep(0.01)
            return
        if ev["pressed"]:
            if obj not in held:
                held.append(obj)
            ctl.press(obj)
        else:
            ctl.release(obj)
            if obj in held:
                held.remove(obj)

    # ---------------- ไฟล์ ----------------
    def save_file(self):
        if not self.steps:
            messagebox.showinfo("ยังไม่มีข้อมูล", "ยังไม่มีรายการให้บันทึก")
            return False
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Macro file", "*.json")])
        if not path:
            return False
        try:
            self.write_file(path)
        except OSError as e:
            messagebox.showerror("บันทึกไฟล์ไม่ได้", str(e))
            return False
        self.set_status("บันทึกไฟล์เรียบร้อย", "#24425f")
        return True

    def write_file(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 2, "steps": self.steps}, f, ensure_ascii=False)
        self.dirty = False

    def read_file(self, path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        steps = data["steps"] if "steps" in data else group_events(data["events"])  # ไฟล์รุ่นแรกก็เปิดได้
        for s in steps:
            describe(s)
            set_lead(s, lead(s))
        if self.steps:
            self.push_undo()
        self.steps = steps
        self.steps_changed()
        self.dirty = False

    def load_file(self):
        if self.recording or self.playing:
            return
        path = filedialog.askopenfilename(filetypes=[("Macro file", "*.json")])
        if path:
            try:
                self.read_file(path)
            except Exception as e:
                messagebox.showerror("เปิดไฟล์ไม่ได้", f"ไฟล์นี้ไม่ใช่ไฟล์มาโคร หรือไฟล์เสีย\n{e}")
                return
            self.set_status(f"เปิดไฟล์แล้ว {len(self.steps)} ขั้นตอน", "#24425f")
            self.open_editor()

    def on_close(self):
        self.stop_play.set()
        if self.recording:
            self.stop_record("button")
        if self.dirty:
            if self.hidden:
                self.show()
            ans = messagebox.askyesnocancel("ออกจากโปรแกรม", "ยังไม่ได้บันทึกรายการเป็นไฟล์ ต้องการบันทึกก่อนออกหรือไม่")
            if ans is None or (ans and not self.save_file()):
                return
        self.hidden = True
        self.root.withdraw()
        if self.play_thread:
            self.play_thread.join(1)  # รอให้ปล่อยปุ่มที่กดค้างก่อนปิด
        if self.pending:  # ติดตั้งรุ่นใหม่หลังปิดโปรแกรม
            self.run_installer(relaunch=False)
        self.quit()

    def quit(self):
        if self.tray:
            self.tray.stop()
        self.root.destroy()

    # ---------------- อัปเดต ----------------
    def check_update(self, manual=False):
        if self.checking or self.pending:
            if manual and self.pending:
                self.try_update(manual=True)
            return
        self.checking = True
        if manual:
            self.ver_lbl.config(text="กำลังตรวจหาอัปเดต...")
        threading.Thread(target=self.update_worker, args=(manual,), daemon=True).start()

    def update_worker(self, manual):
        def note(text):
            self.ui_queue.put(lambda: self.ver_lbl.config(text=text))
        try:
            info = updater.check()
            if not info:
                note(f"รุ่น {VERSION}" + (" เป็นรุ่นล่าสุดแล้ว" if manual else ""))
            elif updater.gave_up(info["version"]) and not manual:
                note(f"รุ่น {VERSION}  ติดตั้งรุ่น {info['version']} เองไม่สำเร็จ")
            else:
                note(f"กำลังดาวน์โหลดรุ่น {info['version']}...")
                path = updater.download(info)
                self.ui_queue.put(lambda: self.update_ready(info["version"], path))
        except Exception as e:  # ไม่มีอินเทอร์เน็ต ฯลฯ: ใช้รุ่นเดิมต่อได้ตามปกติ
            reason = str(e) if isinstance(e, updater.UpdateError) else "เชื่อมต่อ GitHub ไม่ได้"
            note(f"รุ่น {VERSION}" + (f"  {reason}" if manual else ""))
        finally:
            self.checking = False

    def update_ready(self, version, path):
        self.pending = (version, path)
        self.try_update()

    def try_update(self, manual=False):
        """ติดตั้งทันทีถ้ายังไม่ได้เริ่มทำอะไร ไม่เช่นนั้นรอตอนปิดโปรแกรม งานจะได้ไม่หาย"""
        if self.recording or self.playing or self.steps or self.undo_stack or (self.editor and self.editor.form):
            self.ver_lbl.config(text=f"รุ่น {self.pending[0]} พร้อมแล้ว จะติดตั้งเมื่อปิดโปรแกรม")
            return
        self.set_status(f"กำลังอัปเดตเป็นรุ่น {self.pending[0]}...", ACC)
        self.root.after(600, self.finish_update)

    def finish_update(self):
        if self.recording or self.playing or self.steps:
            self.try_update()
        elif self.run_installer(relaunch=True):
            self.quit()

    def run_installer(self, relaunch):
        version, path = self.pending
        try:
            updater.install(path, version, relaunch)
            return True
        except OSError:
            self.pending = None
            self.set_status("เปิดตัวติดตั้งรุ่นใหม่ไม่ได้", RED)
            return False


def already_running():
    """กันเปิดซ้อนสองหน้าต่าง และให้ตัวติดตั้งรู้ว่าโปรแกรมยังเปิดอยู่"""
    if not IS_WIN:
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    already_running.handle = k32.CreateMutexW(None, False, "AutomousekeyRunning")
    return ctypes.get_last_error() == 183


if __name__ == "__main__":
    root = tk.Tk()
    if already_running():
        root.withdraw()
        messagebox.showinfo(APP, "โปรแกรมเปิดอยู่แล้ว ดูที่ไอคอนมุมขวาล่างข้างนาฬิกา")
        sys.exit(0)
    MacroApp(root)
    root.mainloop()
