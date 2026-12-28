#!/usr/bin/env python3
"""Builds assets/ images + Real_Time_Chat_Presentation.pptx.  Run: python3 make_ppt.py

Deck follows the official "Major Project" template outline:
 1  Title / guidance      10 Hardware & software requirements
 2  Abstract              11 Code - Python
 3  Introduction          12 Code - HTML / CSS
 4  Problem statement     13 Code - JavaScript
 5  Objectives            14 Output screens - Join & login
 6  System architecture   15 Output screens - Chat window
 7  Methodology (SDLC +   16 Output screens - Multi-user view
    Module 1)             17 Conclusion & future scope
 8  Methodology (Module2) 18 Thank you
 9  Tools & technologies
"""

import math
import os
import re

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Inches, Pt

AST = "assets"
os.makedirs(AST, exist_ok=True)

ARIAL = "/System/Library/Fonts/Supplemental/Arial.ttf"
ARIAL_B = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
for mono in ("/System/Library/Fonts/Menlo.ttc", "/Library/Fonts/Menlo.ttc",
             "/System/Library/Fonts/Supplemental/Courier New.ttf"):
    if os.path.exists(mono):
        MONO = mono
        break

NAVY = (15, 23, 42)
NAVY2 = (30, 41, 59)
SLATE = (51, 65, 85)
SLATE2 = (100, 116, 139)
MUTED = (148, 163, 184)
TEAL = (8, 145, 178)
CYAN = (34, 211, 238)
GREEN = (74, 222, 128)
WHITE = (255, 255, 255)
LIGHT = (248, 250, 252)
BORDER = (226, 232, 240)
RED = (248, 113, 113)


def F(sz, bold=True):
    return ImageFont.truetype(ARIAL_B if bold else ARIAL, sz)


def MF(sz):
    return ImageFont.truetype(MONO, sz)


def vgrad(size, c1, c2):
    w, h = size
    im = Image.new("RGB", (1, h))
    px = im.load()
    for y in range(h):
        t = y / (h - 1)
        px[0, y] = tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))
    return im.resize((w, h)).convert("RGBA")


def round_corners(im, rad):
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1], rad, fill=255)
    im = im.convert("RGBA")
    im.putalpha(mask)
    return im


def tw(d, text, font):
    return d.textlength(text, font=font)


def wrap(d, text, font, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if tw(d, t, font) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def arrow(d, x1, y1, x2, y2, color, width=7, head=24):
    d.line([(x1, y1), (x2, y2)], fill=color, width=width)
    ang = math.atan2(y2 - y1, x2 - x1)
    bx, by = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
    px, py = -math.sin(ang) * head * 0.5, math.cos(ang) * head * 0.5
    d.polygon([(x2, y2), (bx + px, by + py), (bx - px, by - py)], fill=color)


def elbow(d, pts, color, width=7, head=24):
    d.line(pts, fill=color, width=width, joint="curve")
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    arrow(d, x1, y1, x2, y2, color, width, head)


def label(d, cx, cy, text, font, fg, bg):
    w, h = tw(d, text, font), font.size + 14
    d.rounded_rectangle([cx - w / 2 - 14, cy - h / 2, cx + w / 2 + 14, cy + h / 2], 10, fill=bg)
    d.text((cx, cy), text, font=font, fill=fg, anchor="mm")


# ---------------------------------------------------------------- assets


def title_bg():
    base = vgrad((2000, 1125), NAVY, NAVY2)
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([1450, -350, 2350, 550], fill=TEAL + (46,))
    d.ellipse([-500, 900, 400, 1600], fill=CYAN + (26,))
    d.ellipse([1650, 750, 2250, 1350], fill=TEAL + (34,))
    Image.alpha_composite(base, ov).save(f"{AST}/title_bg.png")


def chat_mock():
    W, H = 1600, 1000
    im = Image.new("RGBA", (W, H), NAVY + (255,))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 70], fill=NAVY2)
    d.text((24, 35), "Real-Time Chat", font=F(30), fill=WHITE, anchor="lm")
    d.ellipse([1478, 27, 1496, 45], fill=GREEN)
    d.text((1510, 35), "live", font=F(21), fill=GREEN, anchor="lm")
    d.rectangle([0, 70, 300, H], fill=NAVY2)
    d.text((24, 112), "ONLINE USERS", font=F(17), fill=MUTED, anchor="lm")
    users = [("Priya", "#334155"), ("Rahul", "#334155"), ("Sneha", "#334155"), ("You", "#0891b2")]
    y = 148
    for name, col in users:
        fill = TEAL if col == "#0891b2" else SLATE
        d.rounded_rectangle([18, y, 282, y + 56], 12, fill=fill)
        d.ellipse([40, y + 21, 56, y + 37], fill=GREEN)
        d.text((70, y + 28), name, font=F(21), fill=WHITE, anchor="lm")
        y += 70

    meta_f, txt_f = F(16, False), F(21, False)
    cy = 105

    def msg(user, text, mine, stamp):
        nonlocal cy
        d.text((330 if not mine else 1570, cy), f"{user} · {stamp}",
               font=meta_f, fill=MUTED, anchor="lm" if not mine else "rm")
        cy += 14
        lines = wrap(d, text, txt_f, 600)
        bw = max(tw(d, l, txt_f) for l in lines) + 48
        bh = len(lines) * 30 + 28
        x1 = 330 if not mine else 1570 - bw
        d.rounded_rectangle([x1, cy, x1 + bw, cy + bh], 18, fill=TEAL if mine else SLATE)
        if mine:
            d.polygon([(x1 + bw - 20, cy + bh - 6), (x1 + bw - 20, cy + bh + 26),
                       (x1 + bw - 58, cy + bh - 6)], fill=TEAL)
        else:
            d.polygon([(x1 + 20, cy + bh - 6), (x1 + 20, cy + bh + 26),
                       (x1 + 58, cy + bh - 6)], fill=SLATE)
        for i, line in enumerate(lines):
            d.text((x1 + 24, cy + 14 + i * 30 + 15), line, font=txt_f, fill=WHITE, anchor="lm")
        cy += bh + 34

    msg("Rahul", "Hey! Is the review tomorrow at 12?", False, "12:04")
    msg("You", "Yes! My real-time chat is ready to demo.", True, "12:05")
    msg("Rahul", "Messages appear instantly, no refresh!", False, "12:06")
    msg("You", "Built it in pure Python, zero dependencies.", True, "12:07")
    msg("Priya", "Amazing, show the multi-user view too!", False, "12:08")
    d.text((330, cy + 8), "Sneha is typing...", font=F(17, False), fill=MUTED, anchor="lm")

    d.rectangle([300, 920, W, H], fill=NAVY2)
    d.rounded_rectangle([330, 936, 1330, 984], 12, fill=NAVY, outline=SLATE, width=2)
    d.text((356, 960), "Type a message...", font=F(21, False), fill=SLATE2, anchor="lm")
    d.rounded_rectangle([1360, 936, 1560, 984], 12, fill=TEAL)
    d.text((1460, 960), "Send", font=F(22), fill=WHITE, anchor="mm")
    round_corners(im, 26).save(f"{AST}/chat_mock.png")


def join_mock():
    """Output screen 1 - join / login screen."""
    W, H = 1600, 1000
    im = Image.new("RGBA", (W, H), NAVY + (255,))
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    do = ImageDraw.Draw(ov)
    do.ellipse([1200, -250, 1900, 450], fill=TEAL + (40,))
    do.ellipse([-250, 650, 450, 1350], fill=CYAN + (24,))
    im = Image.alpha_composite(im, ov)
    d = ImageDraw.Draw(im)

    x1, y1, x2, y2 = 470, 200, 1130, 800
    d.rounded_rectangle([x1, y1, x2, y2], 28, fill=NAVY2, outline=SLATE, width=3)

    # speech-bubble icon
    d.rounded_rectangle([740, 268, 860, 352], 18, fill=TEAL)
    d.polygon([(768, 348), (812, 348), (772, 392)], fill=TEAL)
    for i in range(3):
        d.ellipse([766 + i * 26, 302, 780 + i * 26, 316], fill=WHITE)

    d.text((800, 440), "Real-Time Chat", font=F(46), fill=WHITE, anchor="mm")
    d.text((800, 494), "Enter your name to join the conversation",
           font=F(23, False), fill=MUTED, anchor="mm")

    d.rounded_rectangle([560, 545, 1040, 620], 14, fill=NAVY, outline=SLATE2, width=3)
    d.text((592, 583), "Enter your name", font=F(25, False), fill=SLATE2, anchor="lm")

    d.rounded_rectangle([560, 655, 1040, 730], 14, fill=TEAL)
    d.text((800, 693), "Join Chat", font=F(28), fill=WHITE, anchor="mm")

    d.text((800, 860), "No signup required  ·  works offline on the local network",
           font=F(22, False), fill=MUTED, anchor="mm")
    round_corners(im, 28).save(f"{AST}/join_mock.png")


def multiclient_mock():
    """Output screen 3 - two browsers receiving the same live broadcast."""
    W, H = 1600, 1000
    im = Image.new("RGBA", (W, H), LIGHT + (255,))
    d = ImageDraw.Draw(im)

    msgs = [("Rahul", "Hey! Review tomorrow at 12?", False, "12:04"),
            ("You", "Yes - my chat is live!", True, "12:05"),
            ("Rahul", "Messages appear instantly, no refresh!", False, "12:06"),
            ("You", "Same server, zero dependencies.", True, "12:07")]

    def window(x, caption):
        y, w, h = 120, 700, 790
        d.rounded_rectangle([x, y, x + w, y + h], 22, fill=WHITE, outline=BORDER, width=3)
        # browser chrome
        d.rounded_rectangle([x, y, x + w, y + 64], 22, fill=(241, 245, 249))
        d.rectangle([x, y + 40, x + w, y + 64], fill=(241, 245, 249))
        for i, c in enumerate((RED, (254, 188, 46), GREEN)):
            d.ellipse([x + 24 + i * 32, y + 24, x + 42 + i * 32, y + 42], fill=c)
        d.rounded_rectangle([x + 150, y + 16, x + w - 24, y + 48], 16,
                            fill=WHITE, outline=BORDER, width=2)
        d.text((x + 172, y + 32), "localhost:8000", font=F(17, False), fill=SLATE2, anchor="lm")
        d.text((x + w / 2, y + 88), caption, font=F(24), fill=NAVY, anchor="mm")

        # app header
        hy = y + 118
        d.rectangle([x + 1, hy, x + w - 1, hy + 62], fill=NAVY2)
        d.text((x + 24, hy + 31), "Real-Time Chat", font=F(22), fill=WHITE, anchor="lm")
        d.ellipse([x + w - 118, hy + 22, x + w - 102, hy + 38], fill=GREEN)
        d.text((x + w - 94, hy + 31), "live", font=F(18), fill=GREEN, anchor="lm")

        # messages
        mf, tf_ = F(15, False), F(19, False)
        cy = hy + 92
        for user, text, mine, stamp in msgs:
            d.text((x + 30 if not mine else x + w - 30, cy), f"{user} · {stamp}",
                   font=mf, fill=MUTED, anchor="lm" if not mine else "rm")
            cy += 12
            lines = wrap(d, text, tf_, 380)
            bw = max(tw(d, l, tf_) for l in lines) + 40
            bh = len(lines) * 27 + 24
            bx = x + 30 if not mine else x + w - 30 - bw
            d.rounded_rectangle([bx, cy, bx + bw, cy + bh], 16,
                                fill=TEAL if mine else SLATE)
            for i, line in enumerate(lines):
                d.text((bx + 20, cy + 13 + i * 27 + 11), line, font=tf_, fill=WHITE, anchor="lm")
            cy += bh + 26

        # input bar
        d.rectangle([x + 1, y + h - 78, x + w - 1, y + h - 1], fill=(241, 245, 249))
        d.rounded_rectangle([x + 24, y + h - 62, x + w - 150, y + h - 22], 12,
                            fill=WHITE, outline=BORDER, width=2)
        d.text((x + 44, y + h - 42), "Type a message...", font=F(18, False), fill=SLATE2, anchor="lm")
        d.rounded_rectangle([x + w - 138, y + h - 62, x + w - 24, y + h - 22], 12, fill=TEAL)
        d.text((x + w - 81, y + h - 42), "Send", font=F(19), fill=WHITE, anchor="mm")

    window(40, "Client A  ·  Chrome")
    window(860, "Client B  ·  Firefox")

    # live broadcast link between the two windows
    arrow(d, 762, 500, 838, 500, TEAL, width=8, head=22)
    label(d, 800, 448, "SSE", F(21), WHITE, TEAL)
    d.text((800, 552), "same event", font=F(17, False), fill=SLATE2, anchor="mm")

    d.text((800, 62), "One server  ·  every tab updates in real time",
           font=F(30), fill=NAVY, anchor="mm")
    im.save(f"{AST}/multiclient_mock.png")


def architecture():
    W, H = 1900, 1050
    im = Image.new("RGBA", (W, H), LIGHT + (255,))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, H - 1], 30, outline=BORDER, width=4)

    def client(x, y, name, bubbles):
        d.rounded_rectangle([x, y, x + 430, y + 300], 22, fill=WHITE, outline=BORDER, width=3)
        for i, c in enumerate((RED, (254, 188, 46), GREEN)):
            d.ellipse([x + 24 + i * 34, y + 26, x + 44 + i * 34, y + 46], fill=c)
        d.text((x + 140, y + 36), name, font=F(22), fill=SLATE, anchor="lm")
        by = y + 80
        for text, mine in bubbles:
            f = F(19, False)
            bw = tw(d, text, f) + 36
            bx = x + 300 - bw if mine else x + 30
            d.rounded_rectangle([bx, by, bx + bw, by + 46], 12, fill=TEAL if mine else SLATE)
            d.text((bx + 18, by + 23), text, font=f, fill=WHITE, anchor="lm")
            by += 66
        d.text((x + 215, y + 278), "Browser  ·  HTML / JS", font=F(17), fill=MUTED, anchor="mm")

    client(60, 130, "Client A · Chrome", [("Hi there!", False), ("Hello!", True)])
    client(60, 610, "Client B · Firefox", [("Review at 12?", False), ("Yes, ready!", True)])

    d.rounded_rectangle([640, 250, 1210, 780], 26, fill=NAVY)
    d.text((925, 320), "Python Server", font=F(40), fill=WHITE, anchor="mm")
    d.text((925, 372), "ThreadingHTTPServer  ·  threading  ·  queue",
           font=F(20), fill=MUTED, anchor="mm")
    chips = ["POST /message   →   validate & store",
             "GET /events        →   SSE stream",
             "GET /history      →   load messages"]
    for i, c in enumerate(chips):
        y0 = 440 + i * 100
        d.rounded_rectangle([685, y0, 1165, y0 + 74], 14, fill=SLATE)
        d.text((925, y0 + 37), c, font=F(21), fill=WHITE, anchor="mm")

    d.rounded_rectangle([1350, 130, 1840, 430], 24, fill=TEAL)
    d.text((1595, 195), "SSE Broadcast", font=F(32), fill=WHITE, anchor="mm")
    d.text((1595, 245), "one queue per client", font=F(20), fill=WHITE, anchor="mm")
    for i in range(3):
        d.rounded_rectangle([1400, 285 + i * 38, 1790, 313 + i * 38], 8,
                            fill=(186, 230, 242))

    d.rounded_rectangle([1350, 610, 1840, 910], 24, fill=WHITE, outline=BORDER, width=3)
    d.rounded_rectangle([1400, 665, 1480, 745], 8, fill=SLATE2)
    d.line([(1420, 665), (1420, 645), (1460, 645), (1460, 665)], fill=SLATE2, width=6)
    d.text((1510, 700), "chat_history.json", font=F(26), fill=NAVY, anchor="lm")
    d.text((1400, 790), "persists last 200 messages", font=F(20), fill=SLATE2, anchor="lm")
    d.text((1400, 830), "survives server restarts", font=F(20), fill=SLATE2, anchor="lm")

    arrow(d, 495, 280, 635, 420, TEAL)
    arrow(d, 495, 760, 635, 600, TEAL)
    label(d, 560, 320, "POST", F(18), NAVY, (207, 250, 254))
    label(d, 560, 720, "POST", F(18), NAVY, (207, 250, 254))
    arrow(d, 1215, 400, 1345, 300, TEAL)
    arrow(d, 1215, 640, 1345, 720, SLATE2)
    label(d, 1280, 330, "broadcast", F(18), NAVY, (207, 250, 254))
    label(d, 1280, 700, "save", F(18), NAVY, (226, 232, 240))
    elbow(d, [(1840, 280), (1875, 280), (1875, 985), (35, 985), (35, 280), (54, 280)],
          TEAL, width=6)
    label(d, 950, 985, "live updates  (SSE stream, no refresh)", F(20), WHITE, TEAL)
    round_corners(im, 30).save(f"{AST}/architecture.png")


def sdlc():
    """Flat SDLC chevron strip used on the Methodology slide."""
    W, H = 1900, 360
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    phases = ["Planning", "Analysis", "Design", "Implementation", "Testing", "Deployment"]
    w, notch, y1, y2 = 350, 42, 34, 326
    x = 10
    for i, name in enumerate(phases):
        fill = TEAL if i % 2 == 0 else NAVY
        pts = [(x, y1), (x + w - notch, y1), (x + w, (y1 + y2) // 2),
               (x + w - notch, y2), (x, y2), (x + notch, (y1 + y2) // 2)]
        d.polygon(pts, fill=fill + (255,))
        cx = x + w / 2 + notch / 2
        d.text((cx, 128), f"0{i+1}", font=F(22), fill=WHITE + (160,), anchor="mm")
        d.text((cx, 210), name, font=F(28), fill=WHITE, anchor="mm")
        x += 306
    im.save(f"{AST}/sdlc.png")


def terminal():
    W, H = 1600, 640
    im = Image.new("RGBA", (W, H), NAVY + (255,))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, H - 1], 24, fill=NAVY + (255,), outline=SLATE, width=3)
    d.rounded_rectangle([0, 0, W, 66], 24, fill=NAVY2)
    d.rectangle([0, 40, W, 66], fill=NAVY2)
    for i, c in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
        d.ellipse([28 + i * 40, 23, 48 + i * 40, 43], fill=c)
    d.text((800, 33), "bash — python3 chat.py", font=F(20), fill=MUTED, anchor="mm")
    pf, cf = MF(29), MF(29)
    y = 130
    d.text((44, y), "$", font=pf, fill=GREEN)
    d.text((44 + tw(d, "$ ", pf), y), "python3 chat.py --selftest", font=cf, fill=WHITE)
    y += 58
    d.text((44, y), "selftest: OK (live SSE broadcast, history persistence, roster)",
           font=cf, fill=GREEN)
    y += 74
    d.text((44, y), "$", font=pf, fill=GREEN)
    d.text((44 + tw(d, "$ ", pf), y), "python3 chat.py", font=cf, fill=WHITE)
    y += 58
    d.text((44, y), "Real-Time Chat running on http://localhost:8000", font=cf, fill=CYAN)
    y += 74
    d.text((44, y), "$", font=pf, fill=GREEN)
    cx = 44 + tw(d, "$ ", pf)
    d.rectangle([cx, y + 4, cx + 18, y + 34], fill=CYAN)
    round_corners(im, 24).save(f"{AST}/terminal.png")


def tech_tiles():
    W, H = 1900, 400
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tiles = [
        ("Py", "Python 3", "Pure standard library"),
        ("SSE", "SSE", "Server-Sent Events"),
        ("</>", "HTML · CSS · JS", "Vanilla frontend"),
        ("{}", "JSON", "File-based persistence"),
    ]
    tw_, gap, y0, h = 442, 30, 30, 340
    x = 15
    for mono, title, sub in tiles:
        d.rounded_rectangle([x, y0, x + tw_, y0 + h], 26, fill=WHITE + (255,),
                            outline=BORDER + (255,), width=3)
        cx, cy = x + 95, y0 + h / 2
        d.ellipse([cx - 55, cy - 55, cx + 55, cy + 55], fill=TEAL + (255,))
        d.text((cx, cy), mono, font=F(30), fill=WHITE + (255,), anchor="mm")
        d.text((x + 180, cy - 24), title, font=F(30), fill=NAVY + (255,), anchor="lm")
        d.text((x + 180, cy + 30), sub, font=F(21), fill=SLATE2 + (255,), anchor="lm")
        x += tw_ + gap
    im.save(f"{AST}/tech_tiles.png")


def compare():
    W, H = 1600, 900
    im = Image.new("RGBA", (W, H), LIGHT + (255,))
    d = ImageDraw.Draw(im)

    def cross(cx, cy, s):
        d.line([(cx - s, cy - s), (cx + s, cy + s)], fill=RED, width=10)
        d.line([(cx + s, cy - s), (cx - s, cy + s)], fill=RED, width=10)

    def check(cx, cy, s):
        d.line([(cx - s, cy), (cx - s * 0.15, cy + s * 0.75), (cx + s, cy - s * 0.7)],
               fill=(16, 185, 129), width=11, joint="curve")

    def card(x, header, color, items, mark):
        d.rounded_rectangle([x, 30, x + 750, 870], 30, fill=WHITE, outline=BORDER, width=3)
        d.rounded_rectangle([x, 30, x + 750, 140], 30, fill=color)
        d.rectangle([x, 80, x + 750, 140], fill=color)
        d.text((x + 375, 85), header, font=F(30), fill=WHITE, anchor="mm")
        y = 210
        for text in items:
            mark(x + 80, y + 30, 26)
            f = F(24, False)
            for line in wrap(d, text, f, 570):
                d.text((x + 145, y), line, font=f, fill=SLATE, anchor="lm")
                y += 36
            y += 62

    card(30, "Traditional Chat Apps", (100, 116, 139),
         ["Closed-source, runs on paid servers",
          "Requires internet + personal accounts",
          "Heavy mobile apps, frequent updates",
          "Your data sits on third-party servers"], cross)
    card(820, "Our Python Project", TEAL,
         ["Open-source, runs on your own machine",
          "No signup, works offline on LAN",
          "Single file, zero pip dependencies",
          "Message history stays local"], check)
    round_corners(im, 30).save(f"{AST}/compare.png")


# ------------------------------------------------------------ code screenshots

KEYWORDS = {
    # python
    "def", "return", "if", "elif", "else", "for", "while", "import", "from",
    "global", "with", "as", "in", "not", "and", "or", "True", "False", "None",
    "try", "except", "finally", "class", "lambda", "yield", "pass", "break",
    "continue", "async", "await", "self",
    # javascript / css / html
    "function", "const", "let", "var", "new", "typeof", "this", "document",
    "window", "true", "false", "null", "undefined", "fetch", "setTimeout",
    "of", "do", "switch", "case", "delete", "typeof",
}

C_DEF = (244, 114, 182)
TOK = re.compile(r"(?P<comment>\#\s[^\n]*|//[^\n]*)"
                 r"|(?P<str>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
                 r"|(?P<num>\b\d+(?:\.\d+)?\b)"
                 r"|(?P<id>[A-Za-z_][A-Za-z0-9_]*)")


def tokenize(line):
    if line.lstrip().startswith(("//", "/*", "*")):
        return [(line, SLATE2)]
    out, pos, prev = [], 0, None
    for m in TOK.finditer(line):
        if m.start() > pos:
            out.append((line[pos:m.start()], WHITE))
        if m.group("comment"):
            out.append((m.group("comment"), SLATE2))
            prev = None
        elif m.group("str"):
            out.append((m.group("str"), GREEN))
            prev = None
        elif m.group("num"):
            out.append((m.group("num"), (251, 191, 36)))
            prev = None
        else:
            w = m.group("id")
            if w in KEYWORDS:
                out.append((w, CYAN))
            elif prev in ("def", "function", "class"):
                out.append((w, C_DEF))
            else:
                out.append((w, WHITE))
            prev = w
        pos = m.end()
    if pos < len(line):
        out.append((line[pos:], WHITE))
    return out


def code_shot(filename, code, out):
    """Render a snippet as a dark editor screenshot with line numbers."""
    lines = code.strip("\n").split("\n")
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    size, longest = 27, 0
    for cand in (27, 25, 23, 21, 19, 17):
        size = cand
        longest = max(probe.textlength(l, font=MF(cand)) for l in lines)
        if longest <= 1270:
            break
    W = int(max(1100, longest + 250))
    font, numf = MF(size), MF(size - 4)
    lh = int(size * 1.45)
    H = 78 + len(lines) * lh + 40

    im = Image.new("RGBA", (W, H), NAVY + (255,))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, 100], 26, fill=NAVY2)
    d.rectangle([0, 50, W, 100], fill=NAVY2)
    for i, c in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
        d.ellipse([30 + i * 38, 30, 50 + i * 38, 50], fill=c)
    d.text((W / 2, 40), filename, font=MF(22), fill=MUTED, anchor="mm")

    y = 78 + lh // 2
    for i, line in enumerate(lines):
        d.text((110, y), str(i + 1), font=numf, fill=(71, 85, 105), anchor="rm")
        x = 150
        for text, col in tokenize(line):
            d.text((x, y), text, font=font, fill=col, anchor="lm")
            x += d.textlength(text, font=font)
        y += lh
    round_corners(im, 26).save(out)


# ---------------------------------------------------------------- pptx helpers

P_NAVY, P_TEAL, P_MUTED = RGBColor(*NAVY), RGBColor(*TEAL), RGBColor(*MUTED)
P_WHITE, P_LIGHT, P_BORDER = RGBColor(255, 255, 255), RGBColor(*LIGHT), RGBColor(*BORDER)
P_SLATE, P_CYAN = RGBColor(*SLATE), RGBColor(*CYAN)
P_GREEN = RGBColor(*GREEN)


def textbox(slide, x, y, w, h):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    return tf


def para(tf, text, size, bold=False, color=P_NAVY, first=False, after=8, before=0,
         align=None, italic=False, bullet=False, font="Arial", spacing=None):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.space_after = Pt(after)
    p.space_before = Pt(before)
    if spacing:
        p.line_spacing = spacing
    if align:
        p.alignment = align
    if bullet:
        r = p.add_run()
        r.text = "•  "
        r.font.size = Pt(size)
        r.font.bold = True
        r.font.color.rgb = P_TEAL
        r.font.name = font
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    r.font.name = font
    return p


def card(slide, x, y, w, h, fill=P_LIGHT, line=P_BORDER, rounded=True):
    """Rounded container. fill=None -> transparent (never covers text)."""
    shp = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line:
        shp.line.color.rgb = line
        shp.line.width = Pt(1)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    shp.text_frame.text = ""
    return shp


def title(slide, text):
    tf = textbox(slide, 0.6, 0.34, 12.2, 0.75)
    para(tf, text, 30, bold=True, first=True, after=0)
    card(slide, 0.62, 1.1, 1.1, 0.08, fill=P_TEAL, line=None)


def subtitle(slide, text, size=15):
    tf = textbox(slide, 0.62, 1.24, 12.1, 0.34)
    para(tf, text, size, bold=True, color=P_TEAL, first=True, after=0)


def footer(slide, n):
    tf = textbox(slide, 0.6, 7.08, 8, 0.3)
    para(tf, "Real-Time Chat Application  ·  Major Project Review-3", 10,
         color=P_MUTED, first=True, after=0)
    tf = textbox(slide, 12.2, 7.08, 0.8, 0.3)
    para(tf, str(n), 10, color=P_MUTED, first=True, after=0, align=PP_ALIGN.RIGHT)


def img(slide, path, x, y, w=None, h=None):
    from PIL import Image as PI
    iw, ih = PI.open(path).size
    if w is None:
        w = h * iw / ih
    return slide.shapes.add_picture(path, Inches(x), Inches(y), width=Inches(w))


def img_c(slide, path, y, h, max_w=12.13):
    """Place an image centered horizontally, fitted to the given height."""
    from PIL import Image as PI
    iw, ih = PI.open(path).size
    w = h * iw / ih
    if w > max_w:
        w, h = max_w, max_w * ih / iw
    return slide.shapes.add_picture(path, Inches((13.333 - w) / 2), Inches(y),
                                    width=Inches(w))


def grid_cards(slide, items, start_n=1, y0=1.55, ch=2.05):
    cols, cw, gx, gy = 3, 3.92, 0.26, 0.3
    for i, (t, desc) in enumerate(items):
        r, c = divmod(i, cols)
        x = 0.6 + c * (cw + gx)
        y = y0 + r * (ch + gy)
        card(slide, x, y, cw, ch, fill=None, line=P_BORDER)
        card(slide, x, y, 0.09, ch, fill=P_TEAL, line=None, rounded=False)
        tf = textbox(slide, x + 0.3, y + 0.22, cw - 0.5, ch - 0.4)
        para(tf, f"{start_n + i:02d}", 16, bold=True, color=P_TEAL, first=True, after=4)
        para(tf, t, 17, bold=True, after=6)
        para(tf, desc, 14, color=P_SLATE, after=0)


def strip(slide, y, text, h=0.62, fill=None, color=P_NAVY, size=17):
    """Callout line — outline only (fill would cover the sentence)."""
    card(slide, 0.6, y, 12.13, h, fill=None, line=P_TEAL)
    tf = textbox(slide, 0.9, y + h / 2 - 0.16, 11.5, 0.4)
    para(tf, text, size, bold=True, color=color, first=True, after=0)


def cell_borders(cell, color="CBD5E1", w=12700):
    """Explicit light grid lines — the default table style uses white borders."""
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:lnB", "a:lnT", "a:lnR", "a:lnL"):
        for e in tcPr.findall(qn(tag)):
            tcPr.remove(e)
        tcPr.insert(0, parse_xml(
            f'<{tag} {nsdecls("a")} w="{w}">'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:prstDash val="solid"/></{tag}>'))


def table(slide, x, y, widths, rows, header_h=0.45, row_h=0.6,
          fs=13.5, hfs=14, first_col_bold=True):
    shape = slide.shapes.add_table(
        len(rows), len(widths), Inches(x), Inches(y),
        Inches(sum(widths)), Inches(header_h + row_h * (len(rows) - 1)))
    t = shape.table
    t.first_row = False
    t.horz_banding = False
    for i, w in enumerate(widths):
        t.columns[i].width = Inches(w)
    t.rows[0].height = Inches(header_h)
    for r in range(1, len(rows)):
        t.rows[r].height = Inches(row_h)
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            cell = t.cell(r, c)
            cell.margin_left = Inches(0.16)
            cell.margin_right = Inches(0.1)
            cell.margin_top = Inches(0.04)
            cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.background()   # no fill anywhere -> nothing can cover text
            cell_borders(cell)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = val
            run.font.size = Pt(hfs if r == 0 else fs)
            run.font.bold = (r == 0) or (c == 0 and first_col_bold)
            run.font.name = "Arial"
            run.font.color.rgb = P_NAVY if (r == 0 or c == 0) else P_SLATE
    return t


# ---------------------------------------------------------------- slides

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]

print("generating assets...")
title_bg()
chat_mock()
join_mock()
multiclient_mock()
architecture()
sdlc()
terminal()
tech_tiles()
compare()

code_shot("chat.py  —  server core", r'''
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

clients = {}                 # queue -> username
lock = threading.Lock()

def broadcast(event):        # push one event to every client
    with lock:
        for q in list(clients):
            q.put_nowait(event)

def _stream(self, user):     # GET /events -> SSE stream
    q = queue.Queue(maxsize=100)
    with lock:
        clients[q] = user
    self.send_response(200)
    self.send_header("Content-Type", "text/event-stream")
''', f"{AST}/code_python.png")

code_shot("index.html  —  UI markup & styling", r'''
<style>
  body { background: #0f172a; color: #e2e8f0;
         height: 100vh; display: flex; }
  #sidebar { width: 220px; background: #1e293b; }
  .bubble { background: #334155; padding: 8px 12px;
            border-radius: 10px; }
  .mine .bubble { background: #0891b2; color: #fff; }
  button { background: #0891b2; color: #fff;
           border-radius: 8px; }
</style>

<div id="join">
  <h1>Real-Time Chat</h1>
  <input id="nameInput" placeholder="Enter your name">
  <button onclick="joinChat()">Join Chat</button>
</div>
''', f"{AST}/code_html.png")

code_shot("index.html  —  live client logic (JS)", r'''
function joinChat() {
  me = document.getElementById('nameInput').value.trim();
  if (!me) return;
  fetch('/history').then(r => r.json())
       .then(msgs => msgs.forEach(addMsg));
  es = new EventSource('/events?user=' + encodeURIComponent(me));
  es.onopen = () => status.textContent = '● live';
  es.onmessage = e => handle(JSON.parse(e.data));
  es.onerror = () => status.textContent = 'reconnecting...';
}

function sendMsg(e) {
  e.preventDefault();
  fetch('/message', {method: 'POST',
        body: JSON.stringify({user: me, text: text})});
  input.value = '';
}
''', f"{AST}/code_js.png")

# 1 - Title  (template slide 1)
s = prs.slides.add_slide(BLANK)
s.shapes.add_picture(f"{AST}/title_bg.png", 0, 0, width=prs.slide_width, height=prs.slide_height)
card(s, 0.9, 2.0, 3.4, 0.5, fill=None, line=P_TEAL)
tf = textbox(s, 1.15, 2.12, 3.0, 0.3)
para(tf, "MAJOR PROJECT", 16, bold=True, color=P_CYAN, first=True, after=0)
tf = textbox(s, 0.9, 2.8, 11.5, 1.2)
para(tf, "Real-Time Chat Application", 46, bold=True, color=P_WHITE, first=True, after=0)
card(s, 0.92, 4.07, 2.0, 0.07, fill=P_CYAN, line=None)
tf = textbox(s, 0.9, 4.4, 7.4, 1.4)
para(tf, "P. Abhishek  ·  Roll No: 23923030039", 20, color=P_WHITE, first=True, after=6)
para(tf, "BCA 6th Semester  ·  Review-3", 18, color=P_MUTED, after=0)

tf = textbox(s, 7.4, 4.35, 5.2, 1.6)
para(tf, "Under the Guidance of", 16, color=P_CYAN, first=True, after=6,
     align=PP_ALIGN.RIGHT)
para(tf, "Mrs. P Sri Latha", 24, bold=True, color=P_WHITE, after=4,
     align=PP_ALIGN.RIGHT)
para(tf, "Assistant Professor", 17, color=P_WHITE, after=2, align=PP_ALIGN.RIGHT)
para(tf, "Centre for Distance and Online Learning", 15, color=P_MUTED, after=0,
     align=PP_ALIGN.RIGHT)

# 2 - Abstract  (template slide 2)
s = prs.slides.add_slide(BLANK)
title(s, "Abstract")
body = card(s, 0.6, 1.55, 12.13, 3.6, fill=None, line=P_BORDER)
tf = textbox(s, 0.95, 1.9, 11.4, 3.0)
para(tf, "This project develops a Real-Time Chat Application that lets several users "
         "exchange messages instantly from any browser on the same network. The system "
         "is built entirely on the Python standard library — no frameworks, no database "
         "and no packages to install. The browser opens a Server-Sent Events (SSE) "
         "stream to the server, so every message, roster update and typing event is "
         "pushed live to all connected clients without refreshing the page. Messages "
         "are stored in a JSON file, so the conversation history survives a server "
         "restart, and an optional AI bot powered by the OpenAI API can take part in "
         "the conversation automatically.",
     18, first=True, after=0, spacing=1.25)

chips = ["Python 3 stdlib", "Server-Sent Events", "JSON persistence", "Optional AI bot"]
for i, c in enumerate(chips):
    x = 0.6 + i * 3.06
    card(s, x, 5.5, 2.88, 0.62, fill=None, line=P_BORDER)
    tf = textbox(s, x + 0.15, 5.67, 2.58, 0.32)
    para(tf, c, 15, bold=True, color=P_TEAL, first=True, after=0, align=PP_ALIGN.CENTER)
footer(s, 2)

# 3 - Introduction  (template slide 3)
s = prs.slides.add_slide(BLANK)
title(s, "Introduction")
tf = textbox(s, 0.6, 1.6, 12.13, 2.7)
para(tf, "Modern messaging is dominated by large, closed-source applications that "
         "require an internet connection, personal accounts and third-party servers. "
         "For classrooms, labs and local teams a lighter solution is enough: a chat "
         "that runs on a single machine, works on the local network and keeps the data "
         "under the user's control.",
     18, first=True, after=14, spacing=1.25)
para(tf, "This project therefore implements the complete system — join screen, message "
         "wall, presence list, typing indicator and persistent history — inside a single "
         "Python file, using Server-Sent Events to push live updates to every browser.",
     18, after=0, spacing=1.25)

grid_cards(s, [
    ("Real-time", "SSE push — no refresh, every tab updates instantly."),
    ("Self-hosted", "Runs offline on LAN; data never leaves the machine."),
    ("One file", "Server, API and UI all live inside one chat.py."),
], y0=4.5, ch=1.95)
footer(s, 3)

# 4 - Problem statement  (template slide 4)
s = prs.slides.add_slide(BLANK)
title(s, "Problem Statement")
tf = textbox(s, 0.6, 1.7, 6.4, 4.2)
for i, t in enumerate([
        "Popular chat apps are closed-source and run on paid, third-party servers.",
        "They need internet access and a personal account for every user.",
        "Message data stays on servers outside the user's control.",
        "Heavy clients and frequent updates for simple conversations.",
        "Labs and classrooms need an offline, LAN-only chat."]):
    para(tf, t, 17, bullet=True, first=(i == 0), after=14, spacing=1.15)
img(s, f"{AST}/compare.png", 7.3, 1.75, w=5.45)
strip(s, 6.15, "Required: a lightweight, self-hosted chat that runs anywhere "
                "Python 3 is installed.")
footer(s, 4)

# 5 - Objectives  (template slide 5)
s = prs.slides.add_slide(BLANK)
title(s, "Objectives")
grid_cards(s, [
    ("Real-time delivery", "Every tab updates instantly, no refresh."),
    ("Presence list", "Online-users sidebar, live roster."),
    ("Typing indicator", "Shows who is typing right now."),
    ("Persistent history", "JSON file, last 200 messages."),
    ("Zero dependencies", "Python standard library only."),
    ("Single-file build", "Everything inside one chat.py."),
])
strip(s, 6.15, "All six objectives are implemented and demonstrated live.")
footer(s, 5)

# 6 - System architecture  (template slide 6)
s = prs.slides.add_slide(BLANK)
title(s, "System Architecture")
subtitle(s, "Workflow diagram  ·  data flow (DFD)  ·  browser → Python server → "
             "SSE broadcast → JSON storage")
img(s, f"{AST}/architecture.png", 2.02, 1.72, w=9.3)
footer(s, 6)

# 7 - Methodology + SDLC + Module 1  (template slide 7)
s = prs.slides.add_slide(BLANK)
title(s, "Methodology")
subtitle(s, "Module 1  ·  Client (Browser) Module")
tf = textbox(s, 0.62, 1.6, 12.1, 0.3)
para(tf, "Runs inside the user's browser: joins the room, sends messages and renders "
         "the live conversation pushed by the server.", 14, color=P_SLATE,
     first=True, after=0)
img(s, f"{AST}/sdlc.png", 1.37, 1.98, w=10.6)
table(s, 0.72, 4.05, [3.5, 8.3], [
    ["Sub-Module", "Description"],
    ["Join / Login Module", "Enter a display name and connect — no signup or password required"],
    ["Message Module", "POST /message, render bubbles with timestamps, auto-scroll to latest"],
    ["History Loading", "GET /history on join replays the last 200 stored messages"],
    ["Presence & Typing", "Live online-users list and typing events throttled to 2 seconds"],
], header_h=0.45, row_h=0.6)
footer(s, 7)

# 8 - Methodology + Module 2  (template slide 8)
s = prs.slides.add_slide(BLANK)
title(s, "Methodology")
subtitle(s, "Module 2  ·  Server Module")
tf = textbox(s, 0.62, 1.6, 12.1, 0.3)
para(tf, "The Python backend serves the client, streams events to every browser and "
         "stores the conversation.", 14, color=P_SLATE, first=True, after=0)
table(s, 0.72, 2.15, [3.5, 8.3], [
    ["Sub-Module", "Description"],
    ["HTTP Server Module", "ThreadingHTTPServer serves the page, /history, /events and /message"],
    ["SSE Broadcast Module", "One queue per client pushes every event to all live streams"],
    ["History Module", "Appends to chat_history.json and reloads last 200 messages on start"],
    ["AI Bot Module (optional)", "Calls the OpenAI API and posts its reply back into the room"],
], header_h=0.45, row_h=0.68)
strip(s, 5.7, "Thread-safe broadcast with a lock  ·  single file  ·  "
               "zero external dependencies", h=0.66)
tf = textbox(s, 0.6, 6.55, 12.13, 0.35)
para(tf, "Verified by an automated self-test: live SSE broadcast, history persistence "
         "and roster updates all pass.", 14, color=P_SLATE, first=True, after=0,
     align=PP_ALIGN.CENTER)
footer(s, 8)

# 9 - Tools & technologies  (template slide 9)
s = prs.slides.add_slide(BLANK)
title(s, "Tools & Technologies Used")
img(s, f"{AST}/tech_tiles.png", 0.85, 1.5, w=11.63)
tools = [
    ("Frontend", "HTML5, CSS3, vanilla JavaScript"),
    ("Real-time transport", "Server-Sent Events (SSE), auto-reconnect"),
    ("Backend", "Python 3 stdlib — ThreadingHTTPServer"),
    ("Storage", "JSON file (chat_history.json)"),
    ("AI integration", "OpenAI Chat Completions API (optional)"),
    ("Editor & AI assist", "Visual Studio Code, ChatGPT / Claude"),
]
for i, (name, desc) in enumerate(tools):
    r, c = divmod(i, 3)
    x = 0.6 + c * 4.18
    y = 4.25 + r * 1.4
    card(s, x, y, 3.92, 1.24, fill=None, line=P_BORDER)
    card(s, x, y, 0.09, 1.24, fill=P_TEAL, line=None, rounded=False)
    tf = textbox(s, x + 0.3, y + 0.18, 3.4, 0.95)
    para(tf, name, 15, bold=True, color=P_TEAL, first=True, after=5)
    para(tf, desc, 14, color=P_SLATE, after=0, spacing=1.05)
footer(s, 9)

# 10 - Hardware & software requirements  (template slide 10)
s = prs.slides.add_slide(BLANK)
title(s, "Hardware and Software Requirement")

def requirement_panel(x, head, hw, sw, note):
    card(s, x, 1.5, 6.05, 5.4, fill=None, line=P_BORDER)
    card(s, x, 1.5, 6.05, 0.68, fill=None, line=P_TEAL)
    tf = textbox(s, x + 0.3, 1.69, 5.5, 0.32)
    para(tf, head, 18, bold=True, color=P_TEAL, first=True, after=0)

    def block(y, label, items):
        tf = textbox(s, x + 0.35, y, 5.4, 0.3)
        para(tf, label, 15, bold=True, color=P_TEAL, first=True, after=0)
        tf = textbox(s, x + 0.35, y + 0.36, 5.4, 1.5)
        for i, it in enumerate(items):
            para(tf, it, 15, bullet=True, first=(i == 0), after=7, color=P_SLATE)

    block(2.4, "Hardware", hw)
    block(4.3, "Software", sw)
    tf = textbox(s, x + 0.35, 6.15, 5.4, 0.6)
    para(tf, note, 13, color=P_MUTED, first=True, after=0, italic=True)

requirement_panel(
    0.6, "Server  (hosts the application)",
    ["Processor: Intel i3 and above", "RAM: at least 8 GB",
     "Storage: at least 256 GB HDD / SSD"],
    ["OS: Windows / Linux / macOS", "Python 3.8 or later (stdlib only)",
     "Any modern web browser for testing"],
    "The server can also run on the same machine as the client (localhost).")

requirement_panel(
    6.73, "Client  (accesses the system)",
    ["A basic desktop or laptop", "No dedicated graphics required",
     "LAN or single-machine setup"],
    ["Google Chrome / Firefox / Edge", "No application installation required",
     "Works offline on the local network"],
    "Only a browser is needed — the UI is served by the Python backend.")
footer(s, 10)

# 11 - Code: Python  (template slide 11)
s = prs.slides.add_slide(BLANK)
title(s, "Code — Python")
subtitle(s, "chat.py  ·  server core: SSE stream, thread-safe broadcast, history")
img_c(s, f"{AST}/code_python.png", 1.65, 5.3)
footer(s, 11)

# 12 - Code: HTML / CSS  (template slide 12)
s = prs.slides.add_slide(BLANK)
title(s, "Code — HTML & CSS")
subtitle(s, "index.html  ·  join screen, chat layout and dark-theme styling")
img_c(s, f"{AST}/code_html.png", 1.65, 5.3)
footer(s, 12)

# 13 - Code: JavaScript  (template slide 13)
s = prs.slides.add_slide(BLANK)
title(s, "Code — JavaScript")
subtitle(s, "index.html  ·  EventSource connection, message send & live handling")
img_c(s, f"{AST}/code_js.png", 1.65, 5.3)
footer(s, 13)

# 14 - Output screens: join & login  (template slide 14)
s = prs.slides.add_slide(BLANK)
title(s, "Output Screens — Join & Login Screen")
subtitle(s, "Enter a display name and join — no signup, no password")
img(s, f"{AST}/join_mock.png", 2.57, 1.62, w=8.2)
footer(s, 14)

# 15 - Output screens: chat window  (template slide 15)
s = prs.slides.add_slide(BLANK)
title(s, "Output Screens — Chat Window")
subtitle(s, "Live messages, timestamps, online-users sidebar and typing indicator")
img(s, f"{AST}/chat_mock.png", 2.57, 1.62, w=8.2)
footer(s, 15)

# 16 - Output screens: multi-user view  (template slide 16)
s = prs.slides.add_slide(BLANK)
title(s, "Output Screens — Multi-User View")
subtitle(s, "Two browsers, one server — the same message appears in every tab")
img(s, f"{AST}/multiclient_mock.png", 2.57, 1.62, w=8.2)
footer(s, 16)

# 17 - Conclusion & future scope  (template slide 17)
s = prs.slides.add_slide(BLANK)
title(s, "Conclusion & Future Scope")

tf = textbox(s, 0.6, 1.5, 6.1, 0.35)
para(tf, "Conclusion", 18, bold=True, color=P_TEAL, first=True, after=0)
tf = textbox(s, 0.6, 1.95, 6.1, 2.6)
para(tf, "The Real-Time Chat Application provides instant, reliable messaging with "
         "zero external dependencies. Server-Sent Events deliver every message, roster "
         "update and typing event to all connected browsers in real time, while JSON "
         "persistence keeps the conversation safe across restarts. Because the whole "
         "system runs from a single Python file, it is easy to deploy, audit and extend.",
     16, first=True, after=0, spacing=1.2)

results = [("Live delivery", "under 100 ms, no refresh"),
           ("Persistence", "last 200 messages in JSON"),
           ("Dependencies", "pure Python 3 standard library")]
for i, (t, d_) in enumerate(results):
    y = 4.75 + i * 0.72
    card(s, 0.6, y, 6.1, 0.62, fill=None, line=P_BORDER)
    card(s, 0.6, y, 0.09, 0.62, fill=P_TEAL, line=None, rounded=False)
    tf = textbox(s, 0.9, y + 0.15, 5.6, 0.4)
    para(tf, f"{t} — {d_}", 15, bold=True, first=True, after=0)

card(s, 6.95, 1.5, 5.78, 5.4, fill=None, line=P_BORDER)
card(s, 6.95, 1.5, 5.78, 0.62, fill=None, line=P_NAVY)
tf = textbox(s, 7.3, 1.66, 5.2, 0.32)
para(tf, "Future Scope", 18, bold=True, color=P_NAVY, first=True, after=0)
tf = textbox(s, 7.3, 2.4, 5.1, 4.3)
for i, t in enumerate([
        "Authentication with hashed passwords",
        "Database backend (SQLite / MySQL)",
        "Private and group chat rooms",
        "File and image sharing",
        "End-to-end message encryption",
        "Mobile (Android) client on the same API"]):
    para(tf, t, 17, bullet=True, first=(i == 0), after=16, color=P_SLATE, spacing=1.1)
footer(s, 17)

# 18 - Thank you  (template slide 18)
s = prs.slides.add_slide(BLANK)
s.shapes.add_picture(f"{AST}/title_bg.png", 0, 0, width=prs.slide_width, height=prs.slide_height)
tf = textbox(s, 0.6, 2.3, 12.1, 1.3)
para(tf, "THANK YOU", 60, bold=True, color=P_WHITE, first=True, after=0,
     align=PP_ALIGN.CENTER)
card(s, 5.67, 3.85, 2.0, 0.07, fill=P_CYAN, line=None)
tf = textbox(s, 0.6, 4.2, 12.1, 0.5)
para(tf, "Real-Time Chat Application  ·  Major Project", 20, color=P_CYAN,
     first=True, after=0, align=PP_ALIGN.CENTER)
tf = textbox(s, 0.6, 5.25, 12.1, 1.2)
para(tf, "P. Abhishek  ·  Roll No: 23923030039  ·  BCA 6th Semester", 17,
     color=P_WHITE, first=True, after=8, align=PP_ALIGN.CENTER)
para(tf, "Under the guidance of Mrs. P Sri Latha, Assistant Professor, "
         "Centre for Distance and Online Learning", 15, color=P_MUTED, after=0,
     align=PP_ALIGN.CENTER)

prs.core_properties.title = "Real-Time Chat Application - Major Project"
prs.core_properties.author = "P. Abhishek - BCA 6th Semester Major Project"
prs.save("Real_Time_Chat_Presentation.pptx")
print("saved Real_Time_Chat_Presentation.pptx (18 slides)")
