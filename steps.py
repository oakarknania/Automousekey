# -*- coding: utf-8 -*-
"""แปลงการกดปุ่มและคลิกเมาส์เป็นขั้นตอนที่คนอ่านและแก้ไขได้"""
import copy
import re
import sys

from pynput import keyboard

IS_WIN = sys.platform == "win32"
if IS_WIN:
    import ctypes

# ==================== ปุ่มคีย์บอร์ด ====================
MODS = {"ctrl": "Ctrl", "ctrl_l": "Ctrl", "ctrl_r": "Ctrl", "shift": "Shift", "shift_l": "Shift",
        "shift_r": "Shift", "alt": "Alt", "alt_l": "Alt", "alt_r": "Alt", "alt_gr": "AltGr",
        "cmd": "Win", "cmd_l": "Win", "cmd_r": "Win"}
NICE = {"enter": "Enter", "esc": "Esc", "tab": "Tab", "space": "Space", "backspace": "Backspace",
        "delete": "Delete", "up": "↑", "down": "↓", "left": "←", "right": "→", "page_up": "PageUp",
        "page_down": "PageDown", "home": "Home", "end": "End", "insert": "Insert",
        "caps_lock": "CapsLock", "num_lock": "NumLock", "print_screen": "PrintScreen"}
ALIASES = {"ctrl": "ctrl_l", "control": "ctrl_l", "alt": "alt_l", "win": "cmd", "windows": "cmd",
           "altgr": "alt_gr", "escape": "esc", "return": "enter", "del": "delete", "ins": "insert",
           "pageup": "page_up", "pagedown": "page_down", "pgup": "page_up", "pgdn": "page_down",
           "capslock": "caps_lock", "numlock": "num_lock", "printscreen": "print_screen",
           "↑": "up", "↓": "down", "←": "left", "→": "right"}


def key_to_dict(key):
    if isinstance(key, keyboard.Key):
        return {"k": "special", "name": key.name}
    vk = getattr(key, "vk", None)
    if vk is not None:
        return {"k": "vk", "vk": vk, "char": key.char}
    return {"k": "char", "char": key.char}


def dict_to_key(d):
    if d["k"] == "special":
        return getattr(keyboard.Key, d["name"])
    if d["k"] == "vk":
        return keyboard.KeyCode.from_vk(d["vk"])
    return keyboard.KeyCode.from_char(d["char"])


def key_id(d):
    if d["k"] == "special":
        return ("s", d["name"])
    if d["k"] == "vk":
        return ("v", d["vk"])
    return ("c", (d["char"] or "").lower())


def mod_name(d):
    return MODS.get(d["name"]) if d["k"] == "special" else None


def key_label(d, combo=False):
    if d["k"] == "special":
        n = d["name"]
        return MODS.get(n) or NICE.get(n) or n.replace("_", " ").title()
    ch, vk = d.get("char"), d.get("vk")
    if IS_WIN and vk is not None:
        if 0x60 <= vk <= 0x69:
            return f"Num{vk - 0x60}"
        if combo and (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A):
            return chr(vk)
    if ch and ch.isprintable():
        return ch.upper() if combo else ch
    if vk is not None and (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A):
        return chr(vk)
    return f"ปุ่มรหัส {vk}"


def parse_combo(text):
    """'ctrl+v' -> รายการปุ่ม  (ผิดรูปแบบ = ValueError)"""
    text = text.strip()
    if text.endswith("++") or text == "+":
        parts = [p for p in text[:-1].split("+") if p.strip()] + ["+"]
    else:
        parts = text.split("+")
    keys = []
    for p in parts:
        p = p.strip()
        if not p:
            raise ValueError("รูปแบบปุ่มไม่ถูกต้อง")
        if len(p) == 1 and p not in ALIASES:
            up = p.upper()
            if IS_WIN and up.isascii() and up.isalnum():
                keys.append({"k": "vk", "vk": ord(up), "char": p})
                continue
            if IS_WIN:
                r = ctypes.windll.user32.VkKeyScanW(ctypes.c_wchar(p)) & 0xFFFF
                if r != 0xFFFF and r >> 8 == 0:
                    keys.append({"k": "vk", "vk": r & 0xFF, "char": p})
                    continue
            keys.append({"k": "char", "char": p})
            continue
        m = re.fullmatch(r"num([0-9])|ปุ่มรหัส (\d+)", p.lower())
        if m:
            keys.append({"k": "vk", "vk": 0x60 + int(m[1]) if m[1] else int(m[2]), "char": None})
            continue
        n = p.lower().replace(" ", "_")
        n = ALIASES.get(n, n)
        if n in ("f9", "f10"):
            raise ValueError("F9 และ F10 สงวนไว้เป็นปุ่มลัดของโปรแกรม")
        if n not in keyboard.Key.__members__:
            raise ValueError(f"ไม่รู้จักปุ่ม “{p}”")
        keys.append({"k": "special", "name": n})
    return keys


def parse_keys(text):
    """'ctrl+c, ctrl+v' -> [ชุดปุ่ม, ชุดปุ่ม]"""
    if not text.strip():
        raise ValueError("กรุณาใส่ปุ่มที่ต้องการกด")
    return [parse_combo(p) for p in re.split(r",\s+", text.strip())]


def combo_text(keys):
    combo = len(keys) > 1
    return "+".join(key_label(k, combo) for k in keys)


# ==================== ขั้นตอน (step) ====================
# step = {"pre": [การเลื่อนเมาส์ก่อนถึงขั้นตอนนี้], "events": [เหตุการณ์จริง]}
# ทุกเหตุการณ์มี delay = เวลาที่รอจากเหตุการณ์ก่อนหน้า
BTN = {"left": "คลิกซ้าย", "right": "คลิกขวา", "middle": "คลิกกลาง"}


def ev_id(ev):
    return ("key",) + key_id(ev["key"]) if ev["type"] == "key" else ("btn", ev["button"])


def group_events(raw):
    """รวมเหตุการณ์ดิบเป็นขั้นตอนที่คนอ่านเข้าใจ เช่น กด Ctrl, กด V, ปล่อย V, ปล่อย Ctrl = Ctrl+V"""
    raw = copy.deepcopy(raw)
    will_release, seen = set(), set()
    for i in range(len(raw) - 1, -1, -1):
        ev = raw[i]
        if ev["type"] in ("key", "click"):
            if not ev["pressed"]:
                seen.add(ev_id(ev))
            elif ev_id(ev) in seen:
                will_release.add(i)
    steps, pre, cur, held, carry = [], [], None, set(), 0.0
    for i, ev in enumerate(raw):
        ev["delay"] += carry
        carry = 0.0
        t = ev["type"]
        if cur is None:
            if t == "move":
                pre.append(ev)
                continue
            if t in ("key", "click") and not ev["pressed"]:
                carry = ev["delay"]  # ปล่อยปุ่มที่กดไว้ก่อนเริ่มบันทึก: ข้าม
                continue
            if t == "scroll" and not pre and steps and ev["delay"] < 0.5:
                last = steps[-1]["events"][-1]
                if last["type"] == "scroll" and last["dy"] * ev["dy"] > 0:
                    steps[-1]["events"].append(ev)
                    continue
            cur = {"pre": pre, "events": []}
            pre = []
        cur["events"].append(ev)
        if t in ("key", "click"):
            if ev["pressed"]:
                if i in will_release:
                    held.add(ev_id(ev))
            else:
                held.discard(ev_id(ev))
        if not held:
            steps.append(cur)
            cur = None
    if cur:
        steps.append(cur)
    steps = join_double_clicks(steps)
    if pre:
        steps.append({"pre": [], "events": pre})
    return steps


def join_double_clicks(steps):
    out = []
    for s in steps:
        a, b = out[-1]["events"] if out else [], s["events"]
        if (len(a) == len(b) == 2 and not s["pre"] and all(e["type"] == "click" and e["button"] == "left" for e in a + b)
                and b[0]["delay"] < 0.4 and all(abs(e["x"] - a[0]["x"]) + abs(e["y"] - a[0]["y"]) <= 6 for e in a + b)):
            a.extend(b)
        else:
            out.append(s)
    return out


def lead(step):
    return sum(e["delay"] for e in step["pre"]) + step["events"][0]["delay"]


def body(step):
    return sum(e["delay"] for e in step["events"][1:])


def set_lead(step, new):
    new, old = max(0.0, new), lead(step)
    evs = step["pre"] + step["events"][:1]
    if new >= old:
        evs[0]["delay"] += new - old
    else:
        for e in evs:
            e["delay"] *= new / old


def start_times(steps):
    out, t = [], 0.0
    for s in steps:
        t += lead(s)
        out.append(t)
        t += body(s)
    return out


def retime(steps, starts):
    """จัดเวลาใหม่ให้แต่ละขั้นตอนเริ่มตามเวลาที่กำหนด (ไม่เริ่มก่อนขั้นตอนก่อนหน้าจบ)"""
    end = 0.0
    for s, t in zip(steps, starts):
        set_lead(s, t - end)
        end += lead(s) + body(s)


CLICKS = {"คลิกซ้าย": ("left", 1), "คลิกขวา": ("right", 1), "ดับเบิลคลิก": ("left", 2), "คลิกกลาง": ("middle", 1)}
MOUSE_ACTS = list(CLICKS) + ["ลากเมาส์", "หมุนลูกกลิ้ง", "เลื่อนเมาส์"]
KEY_ACTS = ["กดปุ่ม", "พิมพ์ข้อความ"]
ACTS = MOUSE_ACTS + KEY_ACTS + ["รอ"]
KEY_CHOICES = ["Enter", "Tab", "Space", "Backspace", "Delete", "Esc", "Up", "Down", "Left", "Right", "Home", "End",
               "Ctrl+A", "Ctrl+C", "Ctrl+V", "Ctrl+S", "Alt+Tab"]


def analyze(step):
    """แปลงขั้นตอนเป็นข้อมูลที่แก้ไขได้: act = การกระทำ, detail = ข้อความแสดง, อื่น ๆ = ค่าในฟอร์ม"""
    evs, n = step["events"], step.get("n", 1)
    if n > 1:
        evs = evs[:len(evs) // n]
    r = _analyze(evs)
    r["n"] = n
    if n > 1:
        r["detail"] = f"{r['detail']} × {n} ครั้ง".strip()
    return r


def _analyze(evs):
    types, a, b = {e["type"] for e in evs}, evs[0], evs[-1]
    if types == {"move"}:
        return {"act": "เลื่อนเมาส์", "x": b["x"], "y": b["y"], "detail": f"({b['x']}, {b['y']})"}
    if types == {"wait"}:
        sec = round(sum(e["delay"] for e in evs[1:]), 2)
        return {"act": "รอ", "sec": sec, "detail": f"{sec:.2f} วินาที"}
    if types == {"text"}:
        return {"act": "พิมพ์ข้อความ", "text": a["text"], "detail": a["text"].replace("\n", " ⏎ ")}
    if types == {"scroll"}:
        dy = sum(e["dy"] for e in evs)
        return {"act": "หมุนลูกกลิ้ง", "x": a["x"], "y": a["y"], "dy": dy,
                "detail": f"{'ขึ้น' if dy > 0 else 'ลง'} {abs(dy)} ที่ ({a['x']}, {a['y']})"}
    clicks = [e for e in evs if e["type"] == "click"]
    if types <= {"click", "move"} and len(clicks) in (2, 4) and [e["pressed"] for e in clicks[:2]] == [True, False] \
            and len({e["button"] for e in clicks}) == 1:
        far = abs(clicks[1]["x"] - a["x"]) + abs(clicks[1]["y"] - a["y"]) > 8
        if not far:
            act = next((k for k, v in CLICKS.items() if v == (a["button"], len(clicks) // 2)), None)
            if act:
                return {"act": act, "x": a["x"], "y": a["y"], "detail": f"({a['x']}, {a['y']})"}
        elif a["button"] == "left" and len(clicks) == 2:
            return {"act": "ลากเมาส์", "x": a["x"], "y": a["y"], "x2": b["x"], "y2": b["y"],
                    "detail": f"({a['x']}, {a['y']}) → ({b['x']}, {b['y']})"}
    # คีย์บอร์ด หรือคีย์บอร์ดพร้อมเมาส์
    mods, down, parts, where, used = [], set(), [], [], False
    paired = True
    for e in evs:
        if e["type"] == "key":
            kid, m = key_id(e["key"]), mod_name(e["key"])
            if e["pressed"]:
                if kid in down:  # กดแช่ไว้
                    continue
                down.add(kid)
                if m:
                    mods.append(m)
                    used = False
                else:
                    parts.append("+".join(mods + [key_label(e["key"], bool(mods))]))
                    used = True
            else:
                down.discard(kid)
                if m in mods:
                    if not used:
                        parts.append("+".join(mods))
                        used = True
                    mods.remove(m)
        elif e["type"] in ("click", "scroll") and e.get("pressed", True):
            name = BTN.get(e["button"], "คลิก") if e["type"] == "click" else "หมุนลูกกลิ้ง"
            parts.append("+".join(mods + [name]))
            where.append(f"({e['x']}, {e['y']})")
            used = True
    if down:
        paired = False
        parts = parts or ["+".join(mods)]
    label = ", ".join(parts)
    if types == {"key"} and paired:
        return {"act": "กดปุ่ม", "keys": label, "detail": ""}
    return {"act": None, "label": ("" if types - {"key"} else "กดค้าง ") + label, "detail": "  ".join(where)}


def describe(step):
    """คืนค่า (การกระทำ, รายละเอียด) สำหรับแสดงในตาราง"""
    r = analyze(step)
    if r["act"] == "กดปุ่ม":
        return "กดปุ่ม " + r["keys"], r["detail"]
    return r["act"] or r["label"], r["detail"]


def key_events(combos):
    evs = []
    for keys in combos:
        evs += [{"type": "key", "key": k, "pressed": True, "delay": 0.04} for k in keys]
        evs += [{"type": "key", "key": k, "pressed": False, "delay": 0.04} for k in reversed(keys)]
    return evs


def make_events(s, combos=None):
    """สร้างเหตุการณ์จากค่าในฟอร์ม"""
    act = s["act"]
    if act == "รอ":
        return [{"type": "wait", "delay": 0.0}, {"type": "wait", "delay": s["sec"]}]
    if act == "กดปุ่ม":
        one = key_events(combos or parse_keys(s["keys"]))
    elif act == "พิมพ์ข้อความ":
        one = [{"type": "text", "text": s["text"], "delay": 0.0}]
    elif act == "เลื่อนเมาส์":
        one = [{"type": "move", "x": s["x"], "y": s["y"], "delay": 0.0}]
    elif act == "หมุนลูกกลิ้ง":
        one = [{"type": "scroll", "x": s["x"], "y": s["y"], "dx": 0, "dy": 1 if s["dy"] > 0 else -1, "delay": 0.05}
               for _ in range(abs(s["dy"]))]
    elif act == "ลากเมาส์":
        at = [(round(s["x"] + (s["x2"] - s["x"]) * i / 10), round(s["y"] + (s["y2"] - s["y"]) * i / 10))
              for i in range(11)]
        one = [{"type": "click", "x": at[0][0], "y": at[0][1], "button": "left", "pressed": True, "delay": 0.05}]
        one += [{"type": "move", "x": x, "y": y, "delay": 0.03} for x, y in at[1:]]
        one += [{"type": "click", "x": s["x2"], "y": s["y2"], "button": "left", "pressed": False, "delay": 0.05}]
    else:
        button, times = CLICKS[act]
        one = [{"type": "click", "x": s["x"], "y": s["y"], "button": button, "pressed": p, "delay": 0.05}
               for _ in range(times) for p in (True, False)]
    out = []
    for i in range(s["n"]):
        part = copy.deepcopy(one)
        if i:
            part[0]["delay"] = 0.2
        out += part
    return out


def move_events(evs, old, s):
    """ย้ายตำแหน่งโดยคงจังหวะเวลาเดิมที่บันทึกไว้"""
    d1 = (s["x"] - old["x"], s["y"] - old["y"])
    d2 = (s["x2"] - old["x2"], s["y2"] - old["y2"]) if "x2" in s else d1
    last = max(1, len(evs) - 1)
    for i, e in enumerate(evs):
        r = i / last
        e["x"] = round(e["x"] + d1[0] * (1 - r) + d2[0] * r)
        e["y"] = round(e["y"] + d1[1] * (1 - r) + d2[1] * r)
