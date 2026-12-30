"""
================================================================================
  SHOREKEEPER ASSET CONTROL // MOTOR DE ÍCONES SVG & WIDGETS VISUAIS (v4.0)
  - Carrega arquivos vetoriais .svg reais de assets/icons/
  - Rasteriza em 4x supersampling via Pillow (sem dependências C/Cairo)
  - Fornece SVGs inline para relatórios PDF/HTML
  - Componentes visuais modernos: RadialGauge (arco neon) e LiveSparkline
================================================================================
"""

import os
import re
import sys
import math
import xml.etree.ElementTree as ET
from collections import deque

import tkinter as tk
import customtkinter as ctk
from PIL import Image, ImageDraw


def _get_icons_dir():
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = os.path.join(meipass, "assets", "icons")
            if os.path.isdir(cand):
                return cand
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "assets", "icons")


def _hex_to_rgba(color_hex, alpha=255):
    c = (color_hex or "#F1F5F9").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (241, 245, 249, alpha)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)


def _sample_cubic(p0, p1, p2, p3, steps=14):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def _sample_quad(p0, p1, p2, steps=10):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**2 * p0[0] + 2 * mt * t * p1[0] + t**2 * p2[0]
        y = mt**2 * p0[1] + 2 * mt * t * p1[1] + t**2 * p2[1]
        pts.append((x, y))
    return pts


def _sample_arc(p0, rx, ry, rot_deg, large_arc, sweep, p1, steps=16):
    """Amostra arco elíptico SVG (comando A/a) em pontos (x, y) conforme especificação W3C."""
    x1, y1 = p0
    x2, y2 = p1
    if rx == 0 or ry == 0 or (abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6):
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(rot_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)

    dx2 = (x1 - x2) / 2.0
    dy2 = (y1 - y2) / 2.0
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2

    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s

    num = max(0.0, rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p)
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(num / den) if den > 1e-9 else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)

    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def _angle(ux, uy, vx, vy):
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        val = max(-1.0, min(1.0, dot / mag)) if mag > 1e-9 else 1.0
        ang = math.acos(val)
        return -ang if (ux * vy - uy * vx) < 0 else ang

    t1 = _angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = _angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi

    pts = []
    for i in range(1, steps + 1):
        ang = t1 + dt * (i / steps)
        ca, sa = math.cos(ang), math.sin(ang)
        x = cx + cos_p * (rx * ca) - sin_p * (ry * sa)
        y = cy + sin_p * (rx * ca) + cos_p * (ry * sa)
        pts.append((x, y))
    return pts


_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def _parse_svg_path(d_str):
    """Converte atributo `d` de um <path> SVG em lista de sub-polilinhas [(pts, closed), ...]."""
    tokens = _TOKEN_RE.findall(d_str or "")
    idx = 0
    n = len(tokens)
    subpaths = []
    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    last_ctrl = None
    last_cmd = ""
    pts = []

    def _num():
        nonlocal idx
        v = float(tokens[idx])
        idx += 1
        return v

    def _is_num():
        return idx < n and not tokens[idx][0].isalpha()

    cmd = ""
    while idx < n:
        if tokens[idx][0].isalpha():
            cmd = tokens[idx]
            idx += 1
        if cmd in ("M", "m"):
            if pts:
                subpaths.append((pts, False))
                pts = []
            x, y = _num(), _num()
            if cmd == "m":
                x += cur[0]
                y += cur[1]
            cur = (x, y)
            start = cur
            pts = [cur]
            last_ctrl = None
            last_cmd = cmd
            cmd = "L" if cmd == "M" else "l"
        elif cmd in ("L", "l"):
            while _is_num():
                x, y = _num(), _num()
                if cmd == "l":
                    x += cur[0]
                    y += cur[1]
                cur = (x, y)
                pts.append(cur)
                last_ctrl = None
                last_cmd = cmd
        elif cmd in ("H", "h"):
            while _is_num():
                x = _num() + (cur[0] if cmd == "h" else 0.0)
                cur = (x, cur[1])
                pts.append(cur)
                last_ctrl = None
                last_cmd = cmd
        elif cmd in ("V", "v"):
            while _is_num():
                y = _num() + (cur[1] if cmd == "v" else 0.0)
                cur = (cur[0], y)
                pts.append(cur)
                last_ctrl = None
                last_cmd = cmd
        elif cmd in ("C", "c"):
            while _is_num():
                x1, y1, x2, y2, x, y = _num(), _num(), _num(), _num(), _num(), _num()
                if cmd == "c":
                    x1 += cur[0]; y1 += cur[1]
                    x2 += cur[0]; y2 += cur[1]
                    x += cur[0]; y += cur[1]
                pts.extend(_sample_cubic(cur, (x1, y1), (x2, y2), (x, y)))
                last_ctrl = (x2, y2)
                cur = (x, y)
                last_cmd = cmd
        elif cmd in ("S", "s"):
            while _is_num():
                x2, y2, x, y = _num(), _num(), _num(), _num()
                if cmd == "s":
                    x2 += cur[0]; y2 += cur[1]
                    x += cur[0]; y += cur[1]
                if last_cmd in ("C", "c", "S", "s") and last_ctrl:
                    x1 = 2 * cur[0] - last_ctrl[0]
                    y1 = 2 * cur[1] - last_ctrl[1]
                else:
                    x1, y1 = cur
                pts.extend(_sample_cubic(cur, (x1, y1), (x2, y2), (x, y)))
                last_ctrl = (x2, y2)
                cur = (x, y)
                last_cmd = cmd
        elif cmd in ("Q", "q"):
            while _is_num():
                x1, y1, x, y = _num(), _num(), _num(), _num()
                if cmd == "q":
                    x1 += cur[0]; y1 += cur[1]
                    x += cur[0]; y += cur[1]
                pts.extend(_sample_quad(cur, (x1, y1), (x, y)))
                last_ctrl = (x1, y1)
                cur = (x, y)
                last_cmd = cmd
        elif cmd in ("T", "t"):
            while _is_num():
                x, y = _num(), _num()
                if cmd == "t":
                    x += cur[0]; y += cur[1]
                if last_cmd in ("Q", "q", "T", "t") and last_ctrl:
                    x1 = 2 * cur[0] - last_ctrl[0]
                    y1 = 2 * cur[1] - last_ctrl[1]
                else:
                    x1, y1 = cur
                pts.extend(_sample_quad(cur, (x1, y1), (x, y)))
                last_ctrl = (x1, y1)
                cur = (x, y)
                last_cmd = cmd
        elif cmd in ("A", "a"):
            while _is_num():
                rx, ry, rot = _num(), _num(), _num()
                large_arc, sweep = int(_num()), int(_num())
                x, y = _num(), _num()
                if cmd == "a":
                    x += cur[0]; y += cur[1]
                pts.extend(_sample_arc(cur, rx, ry, rot, large_arc, sweep, (x, y)))
                cur = (x, y)
                last_ctrl = None
                last_cmd = cmd
        elif cmd in ("Z", "z"):
            if pts:
                pts.append(start)
                subpaths.append((pts, True))
                pts = []
            cur = start
            last_ctrl = None
            last_cmd = cmd
        else:
            idx += 1

    if pts:
        subpaths.append((pts, False))
    return subpaths


def _draw_thick_polyline(draw, pts, color, width):
    if len(pts) < 2:
        if len(pts) == 1:
            r = width / 2.0
            x, y = pts[0]
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
        return
    draw.line(pts, fill=color, width=max(1, int(round(width))), joint="curve")
    r = width / 2.0
    for x, y in (pts[0], pts[-1]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def render_svg_to_pil(svg_text, size=20, color="#F1F5F9", ss=4):
    """Renderiza um arquivo SVG vetorial (24x24 viewBox) em PIL RGBA com supersampling 4x."""
    canvas_sz = size * ss
    img = Image.new("RGBA", (canvas_sz, canvas_sz), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    try:
        root = ET.fromstring(svg_text)
    except Exception:
        return img.resize((size, size), Image.Resampling.LANCZOS)

    vb = (root.attrib.get("viewBox") or "0 0 24 24").replace(",", " ").split()
    vb_x = float(vb[0]) if len(vb) >= 4 else 0.0
    vb_y = float(vb[1]) if len(vb) >= 4 else 0.0
    vb_w = float(vb[2]) if len(vb) >= 4 else 24.0
    vb_h = float(vb[3]) if len(vb) >= 4 else 24.0
    scale = canvas_sz / max(vb_w, vb_h)

    default_stroke = root.attrib.get("stroke", "currentColor")
    default_fill = root.attrib.get("fill", "none")
    default_sw = float(root.attrib.get("stroke-width", "2"))

    def _pt(x, y):
        return ((x - vb_x) * scale, (y - vb_y) * scale)

    def _resolve_color(val, opacity=1.0):
        if not val or val == "none":
            return None
        c_hex = color if val == "currentColor" else val
        return _hex_to_rgba(c_hex, int(round(255 * max(0.0, min(1.0, opacity)))))

    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag in ("svg", "g", "defs", "title"):
            continue
        op = float(elem.attrib.get("opacity", "1"))
        fill_attr = elem.attrib.get("fill", default_fill)
        stroke_attr = elem.attrib.get("stroke", default_stroke)
        sw = float(elem.attrib.get("stroke-width", default_sw)) * scale

        fill_rgba = _resolve_color(fill_attr, op * float(elem.attrib.get("fill-opacity", "1")))
        stroke_rgba = _resolve_color(stroke_attr, op * float(elem.attrib.get("stroke-opacity", "1")))

        if tag == "line":
            p1 = _pt(float(elem.attrib.get("x1", 0)), float(elem.attrib.get("y1", 0)))
            p2 = _pt(float(elem.attrib.get("x2", 0)), float(elem.attrib.get("y2", 0)))
            if stroke_rgba:
                _draw_thick_polyline(draw, [p1, p2], stroke_rgba, sw)

        elif tag == "circle":
            cx, cy = _pt(float(elem.attrib.get("cx", 0)), float(elem.attrib.get("cy", 0)))
            r = float(elem.attrib.get("r", 0)) * scale
            bbox = (cx - r, cy - r, cx + r, cy + r)
            if fill_rgba:
                draw.ellipse(bbox, fill=fill_rgba)
            if stroke_rgba:
                draw.ellipse(bbox, outline=stroke_rgba, width=max(1, int(round(sw))))

        elif tag == "ellipse":
            cx, cy = _pt(float(elem.attrib.get("cx", 0)), float(elem.attrib.get("cy", 0)))
            rx = float(elem.attrib.get("rx", 0)) * scale
            ry = float(elem.attrib.get("ry", 0)) * scale
            bbox = (cx - rx, cy - ry, cx + rx, cy + ry)
            if fill_rgba:
                draw.ellipse(bbox, fill=fill_rgba)
            if stroke_rgba:
                draw.ellipse(bbox, outline=stroke_rgba, width=max(1, int(round(sw))))

        elif tag == "rect":
            x = float(elem.attrib.get("x", 0))
            y = float(elem.attrib.get("y", 0))
            w = float(elem.attrib.get("width", 0))
            h = float(elem.attrib.get("height", 0))
            rx = float(elem.attrib.get("rx", elem.attrib.get("ry", 0))) * scale
            p1 = _pt(x, y)
            p2 = _pt(x + w, y + h)
            bbox = (p1[0], p1[1], p2[0], p2[1])
            if rx > 0.5:
                if fill_rgba:
                    draw.rounded_rectangle(bbox, radius=rx, fill=fill_rgba)
                if stroke_rgba:
                    draw.rounded_rectangle(bbox, radius=rx, outline=stroke_rgba, width=max(1, int(round(sw))))
            else:
                if fill_rgba:
                    draw.rectangle(bbox, fill=fill_rgba)
                if stroke_rgba:
                    draw.rectangle(bbox, outline=stroke_rgba, width=max(1, int(round(sw))))

        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)", elem.attrib.get("points", ""))]
            pts = [_pt(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                if tag == "polygon" and fill_rgba:
                    draw.polygon(pts, fill=fill_rgba)
                if stroke_rgba:
                    draw_pts = pts + [pts[0]] if tag == "polygon" else pts
                    _draw_thick_polyline(draw, draw_pts, stroke_rgba, sw)

        elif tag == "path":
            subpaths = _parse_svg_path(elem.attrib.get("d", ""))
            for raw_pts, closed in subpaths:
                pts = [_pt(x, y) for x, y in raw_pts]
                if len(pts) >= 3 and fill_rgba and closed:
                    draw.polygon(pts, fill=fill_rgba)
                if stroke_rgba:
                    _draw_thick_polyline(draw, pts, stroke_rgba, sw)

    return img.resize((size, size), Image.Resampling.LANCZOS)


class IconBank:
    """Carregador e cache de ícones SVG vetoriais (CTkImage + SVG inline para PDF/HTML)."""

    _ctk_cache = {}
    _svg_cache = {}
    _icons_dir = None

    @classmethod
    def icons_dir(cls):
        if cls._icons_dir is None:
            cls._icons_dir = _get_icons_dir()
        return cls._icons_dir

    @classmethod
    def read_svg(cls, name):
        if name not in cls._svg_cache:
            path = os.path.join(cls.icons_dir(), f"{name}.svg")
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    cls._svg_cache[name] = f.read()
            else:
                cls._svg_cache[name] = ""
        return cls._svg_cache[name]

    @classmethod
    def get(cls, name, size=18, color="#F1F5F9"):
        """Retorna um CTkImage nítido renderizado do arquivo assets/icons/<name>.svg."""
        key = (name, size, color)
        if key not in cls._ctk_cache:
            svg_text = cls.read_svg(name)
            if not svg_text:
                return None
            pil_img = render_svg_to_pil(svg_text, size=size, color=color, ss=4)
            cls._ctk_cache[key] = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(size, size))
        return cls._ctk_cache[key]

    @classmethod
    def inline_svg(cls, name, size=14, color="#0284C7"):
        """Retorna tag <svg> pronta para embutir inline nos relatórios executivos HTML/PDF."""
        raw = cls.read_svg(name).strip()
        if not raw:
            return ""
        raw = re.sub(r'width="[^"]*"', f'width="{size}"', raw, count=1)
        raw = re.sub(r'height="[^"]*"', f'height="{size}"', raw, count=1)
        raw = raw.replace("currentColor", color)
        raw = raw.replace("<svg ", '<svg style="vertical-align:-2px; margin-right:5px; flex-shrink:0;" ', 1)
        return raw


# ==============================================================================
# WIDGETS VISUAIS MODERNOS (MEDIDOR RADIAL & SPARKLINE AO VIVO)
# ==============================================================================

class RadialGauge(ctk.CTkFrame):
    """Medidor circular neon de alta nitidez (supersampled PIL arc) com valor central."""

    def __init__(self, parent, title, icon_name="cpu", accent="#38BDF8", size=112, **kwargs):
        super().__init__(parent, fg_color="#131824", border_color="#1E2638", border_width=1, corner_radius=12, **kwargs)
        self.accent = accent
        self.size = size
        self._last_bucket = -1
        self._gauge_photo = None

        # Cabeçalho com ícone SVG + título curto
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=12, pady=(10, 2))
        ico = IconBank.get(icon_name, size=16, color=accent)
        if ico:
            ctk.CTkLabel(head, text="", image=ico).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(head, text=title, font=("Segoe UI", 11, "bold"), text_color="#94A3B8").pack(side="left")
        self.badge_lbl = ctk.CTkLabel(head, text="", font=("Consolas", 9, "bold"), text_color=accent)
        self.badge_lbl.pack(side="right")

        # Arco circular central
        self.gauge_lbl = ctk.CTkLabel(self, text="")
        self.gauge_lbl.pack(pady=(2, 2))

        self.sub_lbl = ctk.CTkLabel(self, text="--", font=("Consolas", 10), text_color="#94A3B8", wraplength=180, justify="center")
        self.sub_lbl.pack(padx=10, pady=(0, 10))

        self.set_value(0.0, "0%", "--")

    def set_value(self, fraction, center_text, sub_text=None, color=None, badge=None):
        frac = max(0.0, min(1.0, float(fraction)))
        clr = color or self.accent
        bucket = (int(round(frac * 100)), center_text, clr)
        if bucket != self._last_bucket:
            self._last_bucket = bucket
            img = self._render_ring(frac, center_text, clr)
            self._gauge_photo = ctk.CTkImage(light_image=img, dark_image=img, size=(self.size, self.size))
            self.gauge_lbl.configure(image=self._gauge_photo)
        if sub_text is not None:
            self.sub_lbl.configure(text=sub_text)
        if badge is not None:
            self.badge_lbl.configure(text=badge, text_color=clr)

    def _render_ring(self, fraction, center_text, color_hex):
        ss = 3
        s = self.size * ss
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        pad = 9 * ss
        stroke = 8 * ss
        bbox = (pad, pad, s - pad, s - pad)

        # Trilha de fundo (arco 240 graus: 150° até 390°)
        draw.arc(bbox, start=150, end=390, fill=(30, 38, 56, 255), width=stroke)

        # Arco ativo + halo suave
        sweep = max(2, int(round(240 * fraction)))
        glow_rgba = _hex_to_rgba(color_hex, 55)
        main_rgba = _hex_to_rgba(color_hex, 255)
        if fraction > 0.005:
            draw.arc((pad - 2 * ss, pad - 2 * ss, s - pad + 2 * ss, s - pad + 2 * ss),
                     start=150, end=150 + sweep, fill=glow_rgba, width=stroke + 3 * ss)
            draw.arc(bbox, start=150, end=150 + sweep, fill=main_rgba, width=stroke)

        out = img.resize((self.size, self.size), Image.Resampling.LANCZOS)
        font_sz = 18 if len(center_text) <= 5 else (15 if len(center_text) <= 8 else 12)
        if not hasattr(self, "_center_val_lbl"):
            self._center_val_lbl = ctk.CTkLabel(
                self.gauge_lbl,
                text=center_text,
                font=("Segoe UI", font_sz, "bold"),
                text_color=color_hex,
                fg_color="#131824"
            )
            self._center_val_lbl.place(relx=0.5, rely=0.52, anchor="center")
        else:
            self._center_val_lbl.configure(text=center_text, text_color=color_hex, font=("Segoe UI", font_sz, "bold"))
        return out


class LiveSparkline(ctk.CTkFrame):
    """Gráfico de linha em tempo real leve (Tk Canvas) para CPU, RAM e Rede."""

    def __init__(self, parent, title, icon_name="activity", color="#38BDF8", max_points=45, height=74, auto_scale=False, **kwargs):
        super().__init__(parent, fg_color="#131824", border_color="#1E2638", border_width=1, corner_radius=10, **kwargs)
        self.color = color
        self.auto_scale = auto_scale
        self.values = deque([0.0] * max_points, maxlen=max_points)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(8, 2))
        ico = IconBank.get(icon_name, size=14, color=color)
        if ico:
            ctk.CTkLabel(top, text="", image=ico).pack(side="left", padx=(0, 5))
        ctk.CTkLabel(top, text=title, font=("Segoe UI", 10, "bold"), text_color="#94A3B8").pack(side="left")
        self.val_lbl = ctk.CTkLabel(top, text="--", font=("Consolas", 11, "bold"), text_color=color)
        self.val_lbl.pack(side="right")

        self.canvas = tk.Canvas(self, height=height, bg="#0C101A", highlightthickness=0, bd=0)
        self.canvas.pack(fill="x", padx=10, pady=(2, 10))
        self.canvas.bind("<Configure>", lambda e: self._redraw())

    def push(self, val, label_text=None):
        self.values.append(max(0.0, float(val)))
        if label_text is not None:
            self.val_lbl.configure(text=label_text)
        self._redraw()

    def _redraw(self):
        c = self.canvas
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 20 or h < 16:
            return
        c.delete("all")

        # Linhas de grade sutis
        for frac in (0.25, 0.5, 0.75):
            y = int(h * frac)
            c.create_line(0, y, w, y, fill="#161E2E", dash=(2, 4))

        vals = list(self.values)
        n = len(vals)
        if n < 2:
            return
        max_v = max(100.0, max(vals)) if not self.auto_scale else max(1.0, max(vals) * 1.15)
        step_x = w / (n - 1)
        pad_y = 6

        coords = []
        for i, v in enumerate(vals):
            x = i * step_x
            y = h - pad_y - ((v / max_v) * (h - pad_y * 2))
            coords.extend((x, y))

        # Área preenchida suave combinando com a cor da linha
        r, g, b, _ = _hex_to_rgba(self.color)
        br, bg, bb = 12, 16, 26  # #0C101A
        fill_hex = f"#{int(br + (r - br) * 0.22):02x}{int(bg + (g - bg) * 0.22):02x}{int(bb + (b - bb) * 0.22):02x}"
        poly = [0, h] + coords + [w, h]
        c.create_polygon(poly, fill=fill_hex, outline="")
        c.create_line(coords, fill=self.color, width=2, smooth=True)
        # Ponto brilhante final
        lx, ly = coords[-2], coords[-1]
        c.create_oval(lx - 3, ly - 3, lx + 3, ly + 3, fill=self.color, outline="#FFFFFF", width=1)
