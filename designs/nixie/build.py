#!/usr/bin/env python3
"""Nixie: your name glowing inside a bank of cold-cathode glass Nixie tubes.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs nixie

Every letter is a bent-wire monoline cathode lit by neon-mercury cold-cathode discharge inside its own
domed borosilicate glass Nixie tube (silver barium getter mirror, hexagonal stainless anode mesh,
stacked unlit depth cathodes, ceramic stem with lead-in pins, machined satin-brass socket collar, and
warm amber reflections pooling across a brushed instrument deck). Pure vector SVG with shared tube
templates and CSS keyframes for full-speed playback in Safari and Chrome.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cathodes as C
import nameplate as NP
from nptext import rich_lines, rich_path, text_path

CFG = NP.config()
NAME = CFG["name"]

SANS = NP.font("IBMPlexSans", "IBMPlexSans[wdth,wght].ttf")
MONO = NP.font("IBMPlexMono", "IBMPlexMono-Medium.ttf")
MONO_REG = NP.font("IBMPlexMono", "IBMPlexMono-Regular.ttf")

W = 846
LOOP = 10.0  # seamless 10 s cycle

THEMES = {
    "dark": dict(
        # Warm gunmetal-charcoal anodized brushed aluminum chassis
        chassis_top="#1c1d21",
        chassis_mid="#141519",
        chassis_bot="#0e0f13",
        chassis_stroke="#2f323b",
        chassis_hi="#464b58",
        chassis_lo="#060709",
        grain="#ffffff",
        grain_op="0.024",
        # Recessed optical bay & brushed socket deck
        bay_top="#070709",
        bay_bot="#121011",
        bay_border="#282b34",
        bay_aura="#ff5200",
        bay_aura_op="0.28",
        bay_rib="#ffffff",
        bay_rib_op="0.028",
        deck_top="#202127",
        deck_mid="#16171c",
        deck_bot="#101115",
        deck_line="#3a3d4a",
        deck_groove="#0a0b0e",
        # Smoked borosilicate chamber & getter mirror
        chamber_top="#130d0b",
        chamber_mid="#0f0a08",
        chamber_bot="#090605",
        getter_hi="#92a0b2",
        getter_mid="#495260",
        getter_lo="#181c22",
        glass_rim="#8faac6",
        glass_rim_op="0.36",
        glass_inner="#ffffff",
        glass_inner_op="0.09",
        glass_warm="#ff8a34",
        glass_warm_op="0.32",
        spec_left="#e4f2ff",
        spec_left_op="0.25",
        spec_right="#ffd7b0",
        spec_right_op="0.18",
        # Hexagonal stainless anode mesh (layered for realistic optical halation)
        mesh_stroke="#120d0a",
        mesh_op="0.58",
        mesh_fg_op="0.17",
        mesh_hi="#ff9c50",
        mesh_hi_op="0.19",
        # Internal hardware: ceramic, pins, support rods, machined brass collar
        ceramic="#3b312b",
        ceramic_hi="#8a6244",
        ceramic_glow="#ff9848",
        pin="#91735a",
        rod="#4d443e",
        brass_l="#5e462a",
        brass_m="#ad8552",
        brass_r="#49351e",
        brass_hi="#e2be8a",
        socket_top="#25272e",
        socket_bot="#101116",
        socket_rim="#3e424e",
        ghost_wire="#3f2d23",
        ghost_op="0.48",
        # Incandescent neon-mercury cold-cathode discharge stack
        plasma_bg="#ff4a00",
        plasma_bg_op="0.46",
        plasma_outer="#ff3300",
        plasma_outer_op="0.23",
        plasma_mid="#ff6a10",
        plasma_mid_op="0.47",
        plasma_inner="#ffb13d",
        plasma_inner_op="0.90",
        plasma_core="#fff9e4",
        plasma_core_op="0.99",
        mercury="#8270ff",
        mercury_op="0.24",
        spill="#ff6a18",
        spill_op="0.50",
        # Analog HV voltmeter & silkscreen
        meter_bg="#18120c",
        meter_glow="#ff8828",
        meter_glow_op="0.22",
        meter_border="#3a3f4c",
        meter_tick="#ceb190",
        meter_needle="#ff7c22",
        silk="#969fae",
        silk_dim="#636a7a",
        screw_ring="#2d3039",
        screw_face="#1b1d23",
        screw_slot="#090a0d",
        # Engraved bottom specification faceplate
        plate_bg="#111216",
        plate_rule="#262932",
        text="#eef2f6",
        emph="#ff9a42",
        muted="#8d95a3",
        # Matching machined front-panel buttons
        btn_top="#1f222a",
        btn_bot="#13151b",
        btn_border="#363a46",
        btn_hi="#4f5668",
        btn_shadow="#050608",
        btn_text="#e9eef4",
        btn_arrow="#ff9238",
        jewel_ring="#0b0c10",
        jewel_glow="#ff6814",
        jewel_core="#ffecb8",
    ),
    "light": dict(
        # Warm brushed satin-aluminum studio instrument (Braun / Dalibor Farny daylight bench)
        chassis_top="#f4f1ea",
        chassis_mid="#eae5db",
        chassis_bot="#ded8cb",
        chassis_stroke="#bfb7a8",
        chassis_hi="#ffffff",
        chassis_lo="#ada595",
        grain="#000000",
        grain_op="0.020",
        # Recessed dark anodized espresso-charcoal optical trough so plasma shines jewel-bright in daylight
        bay_top="#171311",
        bay_bot="#28211c",
        bay_border="#a89f90",
        bay_aura="#ff5608",
        bay_aura_op="0.28",
        bay_rib="#ffffff",
        bay_rib_op="0.032",
        deck_top="#ded8cb",
        deck_mid="#d1cab9",
        deck_bot="#c4bca9",
        deck_line="#fbf8f2",
        deck_groove="#aea696",
        # Smoked borosilicate interior & getter mirror
        chamber_top="#211915",
        chamber_mid="#19120f",
        chamber_bot="#120d0b",
        getter_hi="#cad4de",
        getter_mid="#768290",
        getter_lo="#343b44",
        glass_rim="#424a54",
        glass_rim_op="0.54",
        glass_inner="#ffffff",
        glass_inner_op="0.36",
        glass_warm="#ff862c",
        glass_warm_op="0.32",
        spec_left="#ffffff",
        spec_left_op="0.54",
        spec_right="#ffe6c8",
        spec_right_op="0.30",
        # Hexagonal stainless anode mesh
        mesh_stroke="#18120f",
        mesh_op="0.56",
        mesh_fg_op="0.16",
        mesh_hi="#ff9644",
        mesh_hi_op="0.19",
        # Internal hardware & machined satin-brass collar
        ceramic="#5e5248",
        ceramic_hi="#9e7858",
        ceramic_glow="#ff9c48",
        pin="#a88a6e",
        rod="#5e534c",
        brass_l="#7d5f38",
        brass_m="#cca46b",
        brass_r="#684e2c",
        brass_hi="#f3d8a6",
        socket_top="#4b453f",
        socket_bot="#2a2521",
        socket_rim="#7a7167",
        ghost_wire="#523b2e",
        ghost_op="0.46",
        # Vivid warm burnt-tangerine plasma calibrated for bright studio daylight
        plasma_bg="#ff4c00",
        plasma_bg_op="0.46",
        plasma_outer="#f53600",
        plasma_outer_op="0.23",
        plasma_mid="#ff6a0e",
        plasma_mid_op="0.47",
        plasma_inner="#ffb034",
        plasma_inner_op="0.90",
        plasma_core="#fff9e4",
        plasma_core_op="0.99",
        mercury="#8874ff",
        mercury_op="0.20",
        spill="#eb5e0e",
        spill_op="0.40",
        # Analog HV voltmeter & silkscreen
        meter_bg="#f8f2e4",
        meter_glow="#ff8828",
        meter_glow_op="0.13",
        meter_border="#9d9484",
        meter_tick="#4a4239",
        meter_needle="#d64208",
        silk="#48423a",
        silk_dim="#70685d",
        screw_ring="#b2a999",
        screw_face="#e2dcd0",
        screw_slot="#6d665c",
        # Engraved bottom specification faceplate
        plate_bg="#f0ece3",
        plate_rule="#c7bfb1",
        text="#1d1a17",
        emph="#c94608",
        muted="#5e574e",
        # Matching machined front-panel buttons
        btn_top="#f7f4ed",
        btn_bot="#e6e0d4",
        btn_border="#bdb4a4",
        btn_hi="#ffffff",
        btn_shadow="#b5ad9e",
        btn_text="#1f1c19",
        btn_arrow="#cc4908",
        jewel_ring="#38322c",
        jewel_glow="#f05a0c",
        jewel_core="#fff3cc",
    ),
}


def fmt(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def tokenize_line(line):
    """Turn a name line into physical tube tokens: ('char', ch, weight) | ('dash', '-', w) | ('space', ' ', w)."""
    tokens = []
    for ch in line.strip():
        if ch == " ":
            tokens.append(("space", " ", 0.36))
        elif ch in ("-", "–", "—"):
            tokens.append(("dash", "-", 0.56))
        else:
            tokens.append(("char", ch, 1.0))
    return tokens


def compute_rack():
    """Lay out 1 or 2 rows of Nixie tubes inside the 846 px instrument chassis."""
    raw_lines = NP.split_two(NAME)
    rows = [tokenize_line(ln) for ln in raw_lines]
    max_units = max(sum(t[2] for t in row) for row in rows)
    max_units = max(max_units, 1.0)

    avail_w = 786.0
    pitch = min(95.0, avail_w / max_units)
    gap = max(4.5, min(13.0, pitch * 0.145))
    tw = pitch - gap
    # Balanced classic IN-18 height (122 px for <=8 cols) down to slender IN-14 (104 px for 15 cols)
    th = max(104.0, min(122.0, tw * 1.38 + 14.0))

    header_h = 33.0
    bay_pad_top = 8.0
    nipple_h = 4.6
    socket_h = 10.5
    deck_h = 20.5
    bay_h = bay_pad_top + nipple_h + th + socket_h + deck_h - 6.0
    divider_h = 10.0 if len(rows) > 1 else 0.0

    placed_rows = []
    tube_idx = 0
    y_cursor = 4.0 + header_h + 3.0
    dash_dims = None
    for r_i, row in enumerate(rows):
        total_w = sum(t[2] * pitch for t in row) - gap
        x = (W - total_w) / 2.0
        bay_top = y_cursor
        tube_top = bay_top + bay_pad_top + nipple_h
        deck_top = tube_top + th + socket_h - 5.0
        bay_bot = bay_top + bay_h
        items = []
        for kind, ch, wt in row:
            slot_w = wt * pitch
            if kind == "char":
                cx = x + (slot_w - gap) / 2.0
                items.append(dict(kind="char", ch=ch, idx=tube_idx, cx=cx, top=tube_top, tw=tw, th=th))
                tube_idx += 1
            elif kind == "dash":
                cx = x + (slot_w - gap) / 2.0
                d_tw = max(24.0, min(tw * 0.56, slot_w - gap))
                d_th = th * 0.72
                d_top = tube_top + (th - d_th) * 0.74
                dash_dims = (d_tw, d_th)
                items.append(dict(kind="dash", ch="-", idx=tube_idx, cx=cx, top=d_top, tw=d_tw, th=d_th))
                tube_idx += 1
            x += slot_w
        placed_rows.append(dict(row=r_i, bay_top=bay_top, bay_bot=bay_bot, deck_top=deck_top, items=items))
        y_cursor = bay_bot + (divider_h if r_i < len(rows) - 1 else 0.0)

    return dict(
        rows=placed_rows,
        n_tubes=tube_idx,
        pitch=pitch,
        tw=tw,
        th=th,
        dash_dims=dash_dims,
        bays_bottom=y_cursor,
    )


def balanced_rich_lines(runs, fonts, size, max_w, variations):
    """Wrap rich text into lines, tightening max width when a 2-line wrap would leave a short orphan widow word."""
    lines = rich_lines(runs, fonts, size, max_w, variations=variations)
    if len(lines) == 2 and lines[1][1] < lines[0][1] * 0.34:
        target = (lines[0][1] + lines[1][1]) * 0.56
        trial = rich_lines(runs, fonts, size, max(target, max_w * 0.58), variations=variations)
        if len(trial) == 2:
            return trial
    return lines


def text_plaque(theme, phone=False):
    """Engraved lower faceplate carrying role (with *emphasis*) and optional before line."""
    c = THEMES[theme]
    role = CFG["role"]
    before = CFG["before"]
    if not role and not before:
        return "", 0.0

    fonts_role = {False: SANS, True: SANS}
    vars_role = {False: {"wght": 400}, True: {"wght": 600}}
    fills_role = {False: c["text"], True: c["emph"]}

    max_w = 754.0
    out = []
    y = 0.0

    if phone:
        r_size = 25.0 if len(NP.plain(role)) <= 70 else 20.5
        if role:
            lines = balanced_rich_lines(NP.spans(role), fonts_role, r_size, max_w, variations=vars_role)
            for i, (ln, lw) in enumerate(lines):
                svg, _ = rich_path(ln, fonts_role, r_size, variations=vars_role, fills=fills_role)
                base = r_size * 0.80 + i * (r_size * 1.24)
                out.append(f'<g transform="translate({fmt((W - lw) / 2, 2)} {fmt(base, 2)})">{svg}</g>')
            y = r_size * 0.80 + (len(lines) - 1) * (r_size * 1.24) + r_size * 0.24
        elif before:
            b_size = 21.0
            lines = balanced_rich_lines(NP.spans(before), fonts_role, b_size, max_w, variations={False: {"wght": 400}, True: {"wght": 500}})
            for i, (ln, lw) in enumerate(lines):
                svg, _ = rich_path(ln, fonts_role, b_size, variations={False: {"wght": 400}, True: {"wght": 500}}, fills={False: c["muted"], True: c["emph"]})
                base = b_size * 0.80 + i * (b_size * 1.24)
                out.append(f'<g transform="translate({fmt((W - lw) / 2, 2)} {fmt(base, 2)})">{svg}</g>')
            y = b_size * 0.80 + (len(lines) - 1) * (b_size * 1.24) + b_size * 0.24
        return "".join(out), y

    r_size = 18.0 if len(NP.plain(role)) <= 85 else 15.6
    b_size = 13.2
    if role:
        lines = balanced_rich_lines(NP.spans(role), fonts_role, r_size, max_w, variations=vars_role)
        for i, (ln, lw) in enumerate(lines):
            svg, _ = rich_path(ln, fonts_role, r_size, variations=vars_role, fills=fills_role)
            base = r_size * 0.80 + i * (r_size * 1.28)
            out.append(f'<g transform="translate({fmt((W - lw) / 2, 2)} {fmt(base, 2)})">{svg}</g>')
        y = r_size * 0.80 + (len(lines) - 1) * (r_size * 1.28) + r_size * 0.23
    if before:
        if y > 0:
            y += 5.5
        vars_b = {False: {"wght": 400}, True: {"wght": 500}}
        fills_b = {False: c["muted"], True: c["emph"]}
        lines = balanced_rich_lines(NP.spans(before), fonts_role, b_size, max_w, variations=vars_b)
        for i, (ln, lw) in enumerate(lines):
            svg, _ = rich_path(ln, fonts_role, b_size, variations=vars_b, fills=fills_b)
            base = y + b_size * 0.80 + i * (b_size * 1.30)
            out.append(f'<g transform="translate({fmt((W - lw) / 2, 2)} {fmt(base, 2)})">{svg}</g>')
        y += b_size * 0.80 + (len(lines) - 1) * (b_size * 1.30) + b_size * 0.22
    return "".join(out), y


def dome_path(tw, th, nip=4.6):
    """Borosilicate glass envelope in local coords [0..tw] x [-nip..th]: smooth dome shoulder + petite exhaust tip."""
    cx = tw / 2.0
    ry = min(tw * 0.35, th * 0.25)
    nw = max(2.8, tw * 0.056)  # dainty blown-glass exhaust pip
    return (
        f"M0 {fmt(th, 2)}"
        f"V{fmt(ry, 2)}"
        f"C0 {fmt(ry * 0.34, 2)} {fmt(tw * 0.16, 2)} 0.6 {fmt(cx - nw, 2)} 0.1"
        f"C{fmt(cx - nw * 0.62, 2)} {fmt(-nip * 0.65, 2)} {fmt(cx - nw * 0.34, 2)} {fmt(-nip, 2)} {fmt(cx, 2)} {fmt(-nip, 2)}"
        f"C{fmt(cx + nw * 0.34, 2)} {fmt(-nip, 2)} {fmt(cx + nw * 0.62, 2)} {fmt(-nip * 0.65, 2)} {fmt(cx + nw, 2)} 0.1"
        f"C{fmt(tw * 0.84, 2)} 0.6 {fmt(tw, 2)} {fmt(ry * 0.34, 2)} {fmt(tw, 2)} {fmt(ry, 2)}"
        f"V{fmt(th, 2)}Z"
    )


def tube_templates(tag, tw, th, theme, is_dash=False):
    """Define reusable <defs> templates for one tube size: back hardware (tb-*), mid hex mesh (tm-*), front glass (tf-*)."""
    c = THEMES[theme]
    cx = tw / 2.0
    nip = 3.6 if is_dash else 4.6
    d_env = dome_path(tw, th, nip=nip)
    clip_id = f"tc-{tag}"

    # Stepped phenolic socket base + gleaming machined satin-brass mounting collar
    sock_w = tw * 0.92
    sock_x = (tw - sock_w) / 2.0
    sock_y = th - 2.0
    collar_w = tw * 0.98
    collar_x = (tw - collar_w) / 2.0

    # Internal geometry
    rod_l = tw * 0.125
    rod_r = tw * 0.875
    mica_y = th * 0.155
    cer_y = th * 0.870
    n_pins = 3 if is_dash else (5 if tw < 56 else 7)
    pin_span = tw * 0.62
    pins_d = "".join(
        f"M{fmt(cx - pin_span / 2.0 + pin_span * i / max(1, n_pins - 1), 1)} {fmt(cer_y + 2.2, 1)}V{fmt(th + 1, 1)}"
        for i in range(n_pins)
    )

    # 1. Back template: socket collar, dark smoked interior, silver barium getter dome, rods, ceramic, pins, mercury foot
    tb = (
        f'<clipPath id="{clip_id}"><path d="{d_env}"/></clipPath>'
        f'<g id="tb-{tag}">'
        # Lower phenolic base seated into deck
        f'<rect x="{fmt(collar_x - 1.5, 1)}" y="{fmt(sock_y + 4.8, 1)}" width="{fmt(collar_w + 3, 1)}" height="6.2" rx="2.4" '
        f'fill="{c["socket_bot"]}" stroke="{c["socket_rim"]}" stroke-width="0.6"/>'
        # Machined satin-brass retaining collar ring around glass base
        f'<rect x="{fmt(collar_x, 1)}" y="{fmt(sock_y + 1.0, 1)}" width="{fmt(collar_w, 1)}" height="5.2" rx="1.8" fill="url(#brass)"/>'
        f'<line x1="{fmt(collar_x + 2, 1)}" y1="{fmt(sock_y + 1.6, 1)}" x2="{fmt(collar_x + collar_w - 2, 1)}" y2="{fmt(sock_y + 1.6, 1)}" '
        f'stroke="{c["brass_hi"]}" stroke-opacity="0.72" stroke-width="0.75"/>'
        # Upper phenolic gasket ring
        f'<rect x="{fmt(sock_x, 1)}" y="{fmt(sock_y - 1.6, 1)}" width="{fmt(sock_w, 1)}" height="3.2" rx="1.2" fill="url(#sock)"/>'
        # Smoked glass interior base fill
        f'<path d="{d_env}" fill="url(#chbg)"/>'
        f'<g clip-path="url(#{clip_id})">'
        # Feathered metallic-silver barium getter mirror cap inside upper dome
        f'<ellipse cx="{fmt(cx - tw * 0.05, 1)}" cy="{fmt(-th * 0.015, 1)}" rx="{fmt(tw * 0.62, 1)}" ry="{fmt(th * 0.165, 1)}" fill="url(#getter)"/>'
        f'<ellipse cx="{fmt(cx - tw * 0.12, 1)}" cy="{fmt(th * 0.025, 1)}" rx="{fmt(tw * 0.34, 1)}" ry="{fmt(th * 0.075, 1)}" fill="url(#getterhi)"/>'
        # Vertical stainless anode support rods & top mica insulator
        f'<line x1="{fmt(rod_l, 1)}" y1="{fmt(mica_y, 1)}" x2="{fmt(rod_l, 1)}" y2="{fmt(cer_y + 7, 1)}" '
        f'stroke="{c["rod"]}" stroke-width="1.15" stroke-opacity="0.75"/>'
        f'<line x1="{fmt(rod_r, 1)}" y1="{fmt(mica_y, 1)}" x2="{fmt(rod_r, 1)}" y2="{fmt(cer_y + 7, 1)}" '
        f'stroke="{c["rod"]}" stroke-width="1.15" stroke-opacity="0.75"/>'
        f'<rect x="{fmt(tw * 0.125, 1)}" y="{fmt(mica_y, 1)}" width="{fmt(tw * 0.75, 1)}" height="2.2" rx="1" fill="{c["rod"]}" fill-opacity="0.48"/>'
        # Lead-in contact pins & ceramic base insulator wafer with warm plasma bounce along top lip
        f'<path d="{pins_d}" stroke="{c["pin"]}" stroke-width="1.15" stroke-opacity="0.78"/>'
        f'<rect x="{fmt(tw * 0.10, 1)}" y="{fmt(cer_y, 1)}" width="{fmt(tw * 0.80, 1)}" height="4.2" rx="1.6" '
        f'fill="{c["ceramic"]}" stroke="{c["ceramic_hi"]}" stroke-width="0.65"/>'
        f'<line x1="{fmt(tw * 0.16, 1)}" y1="{fmt(cer_y + 0.4, 1)}" x2="{fmt(tw * 0.84, 1)}" y2="{fmt(cer_y + 0.4, 1)}" '
        f'stroke="{c["ceramic_glow"]}" stroke-opacity="0.42" stroke-width="0.85" stroke-linecap="round"/>'
        # Subtle Penning mercury-violet cathode foot trace glow
        f'<ellipse cx="{fmt(cx, 1)}" cy="{fmt(cer_y - 4.5, 1)}" rx="{fmt(tw * 0.36, 1)}" ry="9" fill="url(#merc)"/>'
        f'</g></g>'
    )

    # 2. Mid template: crisp hexagonal stainless-steel anode mesh (sits between outer plasma halo and white-hot core!)
    mesh_top = th * 0.165
    mesh_h = cer_y - mesh_top - 1.5
    tm = (
        f'<g id="tm-{tag}" clip-path="url(#{clip_id})">'
        f'<rect x="{fmt(tw * 0.08, 1)}" y="{fmt(mesh_top, 1)}" width="{fmt(tw * 0.84, 1)}" height="{fmt(mesh_h, 1)}" rx="3" fill="url(#hex)"/>'
        f'<rect x="{fmt(tw * 0.14, 1)}" y="{fmt(mesh_top + mesh_h * 0.12, 1)}" width="{fmt(tw * 0.72, 1)}" height="{fmt(mesh_h * 0.76, 1)}" rx="3" fill="url(#hexhi)"/>'
        f'</g>'
    )

    # 3. Front template: wispy foreground mesh hint, warm glass light-guide edges, silky crescent studio highlights, rim
    # Sleek tapered left studio light-box crescent highlight
    lx0, lx1 = tw * 0.068, tw * 0.132
    left_spec = (
        f"M{fmt(lx0, 1)} {fmt(th * 0.89, 1)}"
        f"L{fmt(lx0, 1)} {fmt(th * 0.25, 1)}"
        f"Q{fmt(lx0, 1)} {fmt(th * 0.085, 1)} {fmt(tw * 0.32, 1)} {fmt(th * 0.025, 1)}"
        f"Q{fmt(tw * 0.175, 1)} {fmt(th * 0.115, 1)} {fmt(lx1, 1)} {fmt(th * 0.27, 1)}"
        f"L{fmt(lx1 * 0.90, 1)} {fmt(th * 0.86, 1)}"
        f"Q{fmt((lx0 + lx1) * 0.45, 1)} {fmt(th * 0.92, 1)} {fmt(lx0, 1)} {fmt(th * 0.89, 1)}Z"
    )
    # Tapered right secondary rim reflection
    rx0, rx1 = tw * 0.892, tw * 0.936
    right_spec = (
        f"M{fmt(rx1, 1)} {fmt(th * 0.87, 1)}"
        f"L{fmt(rx1, 1)} {fmt(th * 0.26, 1)}"
        f"Q{fmt(rx1, 1)} {fmt(th * 0.11, 1)} {fmt(tw * 0.72, 1)} {fmt(th * 0.035, 1)}"
        f"Q{fmt(tw * 0.85, 1)} {fmt(th * 0.13, 1)} {fmt(rx0, 1)} {fmt(th * 0.28, 1)}"
        f"L{fmt(rx0, 1)} {fmt(th * 0.85, 1)}Z"
    )
    # Warm internal amber light-guide reflections along left & right glass cylinder walls
    wg_y0, wg_y1 = th * 0.26, th * 0.84
    tf = (
        f'<g id="tf-{tag}">'
        f'<g clip-path="url(#{clip_id})">'
        # Faint foreground mesh hint over core so wire still sits physically behind anode cage without chopping letters
        f'<rect x="{fmt(tw * 0.08, 1)}" y="{fmt(mesh_top, 1)}" width="{fmt(tw * 0.84, 1)}" height="{fmt(mesh_h, 1)}" rx="3" fill="url(#hexfg)"/>'
        # Warm internal borosilicate glass-wall amber edge bounce
        f'<line x1="{fmt(tw * 0.032, 1)}" y1="{fmt(wg_y0, 1)}" x2="{fmt(tw * 0.032, 1)}" y2="{fmt(wg_y1, 1)}" '
        f'stroke="url(#wglass)" stroke-width="2.1" stroke-linecap="round"/>'
        f'<line x1="{fmt(tw * 0.968, 1)}" y1="{fmt(wg_y0, 1)}" x2="{fmt(tw * 0.968, 1)}" y2="{fmt(wg_y1, 1)}" '
        f'stroke="url(#wglass)" stroke-width="2.1" stroke-linecap="round"/>'
        # Studio softbox curved crescent highlights
        f'<path d="{left_spec}" fill="url(#specl)"/>'
        f'<path d="{right_spec}" fill="url(#specr)"/>'
        # Crisp bright catchlight dot on upper-left shoulder & exhaust pip
        f'<ellipse cx="{fmt(tw * 0.24, 1)}" cy="{fmt(th * 0.075, 1)}" rx="{fmt(tw * 0.055, 1)}" ry="2.0" '
        f'transform="rotate(-24 {fmt(tw * 0.24, 1)} {fmt(th * 0.075, 1)})" fill="{c["spec_left"]}" fill-opacity="{fmt(float(c["spec_left_op"]) * 0.9, 2)}"/>'
        f'<ellipse cx="{fmt(cx - 0.9, 1)}" cy="{fmt(-nip * 0.45, 1)}" rx="1.2" ry="1.8" fill="{c["spec_left"]}" fill-opacity="{c["spec_left_op"]}"/>'
        f'</g>'
        # Inner refractive glass thickness + crisp outer borosilicate contour
        f'<path d="{d_env}" fill="none" stroke="{c["glass_inner"]}" stroke-opacity="{c["glass_inner_op"]}" stroke-width="2.0"/>'
        f'<path d="{d_env}" fill="none" stroke="{c["glass_rim"]}" stroke-opacity="{c["glass_rim_op"]}" stroke-width="1.05"/>'
        f'</g>'
    )
    return tb + tm + tf


def mono_label(text, size, x, y, fill, tracking=0.4, anchor="start", font=MONO):
    d, w, _, _ = text_path(font, text, size, tracking=tracking)
    if not d:
        return ""
    tx = x if anchor == "start" else (x - w / 2.0 if anchor == "middle" else x - w)
    return f'<path fill="{fill}" transform="translate({fmt(tx, 2)} {fmt(y, 2)})" d="{d}"/>'


def screw_svg(cx, cy, angle, c):
    r = 4.0
    dx = math.cos(math.radians(angle)) * (r - 1.1)
    dy = math.sin(math.radians(angle)) * (r - 1.1)
    return (
        f'<circle cx="{fmt(cx, 1)}" cy="{fmt(cy, 1)}" r="{r + 0.8}" fill="{c["screw_ring"]}"/>'
        f'<circle cx="{fmt(cx, 1)}" cy="{fmt(cy, 1)}" r="{r}" fill="{c["screw_face"]}"/>'
        f'<line x1="{fmt(cx - dx, 2)}" y1="{fmt(cy - dy, 2)}" x2="{fmt(cx + dx, 2)}" y2="{fmt(cy + dy, 2)}" '
        f'stroke="{c["screw_slot"]}" stroke-width="1.1" stroke-linecap="round"/>'
    )


def render_tube(item, theme, defs_used, trigger_s, row_idx):
    """Instantiate one Nixie tube using shared hardware/glass templates + unique glowing wire cathodes."""
    c = THEMES[theme]
    cx, top, tw, th = item["cx"], item["top"], item["tw"], item["th"]
    x = cx - tw / 2.0
    idx = item["idx"]
    is_dash = item["kind"] == "dash"
    tag = "dash" if is_dash else "reg"

    # Negative animation delay: at t=0 all tubes sit cleanly in steady bright hold; cascade sweeps at trigger_s
    delay = -(LOOP - trigger_s) % LOOP
    if delay > 0:
        delay -= LOOP
    breath_delay = -((idx * 0.73 + row_idx * 1.4) % 3.2)

    # Inner chamber wire cathode placement (local to tube origin (0, 0))
    pad_x = tw * 0.14
    pad_top = th * 0.18
    pad_bot = th * 0.175
    in_w = tw - 2 * pad_x
    in_h = th - pad_top - pad_bot
    scale = min(in_w / 100.0, in_h / 160.0)
    gx = tw / 2.0 - 50.0 * scale
    gy = pad_top + (in_h - 160.0 * scale) * 0.46
    cer_y = th * 0.870

    main_markup = C.glyph_svg(item["ch"], defs_used)
    base_key = C.resolve_char(item["ch"])[0]
    legs = C.STEM_LEGS.get(base_key, (50,))
    leg_d = "".join(f"M{fmt(gx + lx * scale, 1)} {fmt(gy + 144 * scale, 1)}V{fmt(cer_y + 1, 1)}" for lx in legs)

    parts = [f'<g transform="translate({fmt(x, 2)} {fmt(top, 2)})">']

    # 1. Warm ambient back-wall glow halo cast onto the recessed dark bay behind the tube
    parts.append(
        f'<ellipse class="cb" style="animation-delay:{fmt(breath_delay, 2)}s" '
        f'cx="{fmt(tw / 2, 1)}" cy="{fmt(th * 0.50, 1)}" rx="{fmt(tw * 0.78, 1)}" ry="{fmt(th * 0.54, 1)}" fill="url(#baura)"/>'
    )

    # 2. Shared back hardware & smoked chamber (socket, brass collar, barium getter, rods, ceramic, pins, mercury)
    parts.append(f'<use href="#tb-{tag}"/>')

    # 3. Visible warm orange floor reflection spilling across the brushed metal deck IN FRONT OF the brass socket
    parts.append(
        f'<ellipse class="sp" style="animation-delay:{fmt(breath_delay, 2)}s" '
        f'cx="{fmt(tw / 2, 1)}" cy="{fmt(th + 13.5, 1)}" rx="{fmt(tw * 0.54, 1)}" ry="7.2" fill="url(#spill)"/>'
    )

    # 4. Back plasma layer (chamber glow, cathode mounting stems, unlit ghosts, wide/mid outer plasma BEHIND hex mesh)
    parts.append(
        f'<ellipse class="cb" style="animation-delay:{fmt(breath_delay, 2)}s" '
        f'cx="{fmt(tw / 2, 1)}" cy="{fmt(th * 0.52, 1)}" rx="{fmt(tw * 0.46, 1)}" ry="{fmt(th * 0.36, 1)}" fill="url(#cbg)"/>'
        f'<path d="{leg_d}" stroke="{c["rod"]}" stroke-width="1.0" stroke-opacity="0.65"/>'
    )

    # Build back (halo + sheath) and front (inner + white-hot core) wire groups
    back_wires = []
    front_wires = []
    if not is_dash:
        g0, g1, g2 = C.ghost_digits_for(idx)
        for g_ch in (g0, g1, g2):
            defs_used.add(g_ch)
        back_wires.append(
            f'<g class="ghw" transform="translate(-3.4 -2.2)"><use href="#cg-{g0}"/></g>'
            f'<g class="ghw" transform="translate(3.4 2.4)"><use href="#cg-{g1}"/></g>'
        )
        for gi, (g_ch, ox, oy) in enumerate(((g0, -3.4, -2.2), (g1, 3.4, 2.4), (g2, -1.6, 1.4))):
            back_wires.append(
                f'<g class="cg{gi}" style="animation-delay:{fmt(delay, 3)}s" transform="translate({ox} {oy})">'
                f'<g class="po"><use href="#cg-{g_ch}"/></g><g class="pm"><use href="#cg-{g_ch}"/></g></g>'
            )
            front_wires.append(
                f'<g class="cg{gi}" style="animation-delay:{fmt(delay, 3)}s" transform="translate({ox} {oy})">'
                f'<g class="pi"><use href="#cg-{g_ch}"/></g><g class="pc"><use href="#cg-{g_ch}"/></g></g>'
            )

    cls_main = "cm" if not is_dash else "cd"
    back_wires.append(
        f'<g class="{cls_main}" style="animation-delay:{fmt(delay, 3)}s">'
        f'<g class="po">{main_markup}</g><g class="pm">{main_markup}</g></g>'
    )
    front_wires.append(
        f'<g class="{cls_main}" style="animation-delay:{fmt(delay, 3)}s">'
        f'<g class="pi">{main_markup}</g><g class="pc">{main_markup}</g></g>'
    )
    if not is_dash:
        front_wires.append(f'<g class="st" style="animation-delay:{fmt(delay, 3)}s">{main_markup}</g>')

    wt_xf = f'translate({fmt(gx, 2)} {fmt(gy, 2)}) scale({fmt(scale, 4)})'
    parts.append(f'<g transform="{wt_xf}">{"".join(back_wires)}</g>')

    # 5. Shared hexagonal stainless anode mesh cage (silhouetted across outer plasma & chamber)
    parts.append(f'<use href="#tm-{tag}"/>')

    # 6. Incandescent inner plasma & white-hot cathode wire halation shining through the anode mesh
    parts.append(f'<g transform="{wt_xf}">{"".join(front_wires)}</g>')

    # 7. Shared front glass envelope (wispy fg mesh hint, warm light-guide wall bounce, tapered speculars, rim)
    parts.append(f'<use href="#tf-{tag}"/>')

    # 8. Crisp engraved tube designation on brushed metal deck (V1..Vn)
    if not is_dash and tw >= 54:
        parts.append(
            f'<g class="idx">{mono_label(f"V{idx + 1}", 7.6, tw / 2.0, th + 19.0, c["silk_dim"], tracking=0.5, anchor="middle", font=MONO_REG)}</g>'
        )

    parts.append("</g>")
    return "".join(parts)


def build_svg(theme, rack):
    c = THEMES[theme]
    desk_svg, desk_h = text_plaque(theme, phone=False)
    mob_svg, mob_h = text_plaque(theme, phone=True)

    has_text = bool(desk_svg or mob_svg)
    # Hug desktop typography tightly while ensuring phone text fits comfortably
    plaque_h = max(desk_h + 22.0, mob_h + 14.0) if has_text else 0.0
    plaque_top = rack["bays_bottom"] + (6.0 if has_text else 0.0)
    chassis_bot = (plaque_top + plaque_h + 7.0) if has_text else (rack["bays_bottom"] + 8.0)
    H = math.ceil(chassis_bot + 6.0)

    n = max(1, rack["n_tubes"])
    span = min(5.4, max(2.0, n * 0.36))
    t_start = 1.85

    defs_used = set()
    tubes_svg = []
    bays_svg = []

    for r in rack["rows"]:
        bt, bb, dt = r["bay_top"], r["bay_bot"], r["deck_top"]
        bh = bb - bt
        # Recessed dark optical bay with micro-fluted anodized backplane, 3D overhang & side shadows, brushed deck
        bays_svg.append(
            f'<rect x="18" y="{fmt(bt, 1)}" width="810" height="{fmt(bh, 1)}" rx="7" '
            f'fill="url(#baybg)" stroke="{c["bay_border"]}" stroke-width="0.9"/>'
            f'<rect x="18.8" y="{fmt(bt + 0.8, 1)}" width="808.4" height="{fmt(dt - bt, 1)}" rx="6" fill="url(#rib)"/>'
            f'<rect x="18.8" y="{fmt(bt + 0.8, 1)}" width="808.4" height="18" rx="6" fill="url(#baysh)"/>'
            f'<rect x="18.8" y="{fmt(bt + 0.8, 1)}" width="22" height="{fmt(dt - bt, 1)}" rx="6" fill="url(#bayshl)"/>'
            f'<rect x="805.2" y="{fmt(bt + 0.8, 1)}" width="22" height="{fmt(dt - bt, 1)}" rx="6" fill="url(#bayshr)"/>'
            f'<rect x="18.8" y="{fmt(dt, 1)}" width="808.4" height="{fmt(bb - dt - 0.8, 1)}" rx="5" fill="url(#deck)"/>'
            f'<line x1="20" y1="{fmt(dt, 1)}" x2="826" y2="{fmt(dt, 1)}" stroke="{c["deck_line"]}" stroke-width="0.85"/>'
            f'<line x1="24" y1="{fmt(dt + 6.5, 1)}" x2="822" y2="{fmt(dt + 6.5, 1)}" stroke="{c["deck_groove"]}" stroke-opacity="0.45" stroke-width="0.7"/>'
        )
        for item in r["items"]:
            frac = item["idx"] / max(1, n - 1) if n > 1 else 0.0
            trig = t_start + frac * span
            tubes_svg.append(render_tube(item, theme, defs_used, trig, r["row"]))

    glyph_defs = "".join(
        f'<path id="cg-{k}" d="{C.GLYPHS[k]}"/>' for k in sorted(defs_used) if k in C.GLYPHS
    )

    # Reusable hardware & glass templates (regular tube + optional narrow dash tube)
    tpl_defs = tube_templates("reg", rack["tw"], rack["th"], theme, is_dash=False)
    if rack["dash_dims"]:
        tpl_defs += tube_templates("dash", rack["dash_dims"][0], rack["dash_dims"][1], theme, is_dash=True)

    # Seamless regular hexagonal stainless anode mesh tile
    hex_path = "M2.685 0V1.55L5.369 3.1V6.2L2.685 7.75V9.3M2.685 1.55L0 3.1V6.2L2.685 7.75"

    # Clean, zero-overlap Analog HV Anode Voltmeter (top-right bezel)
    mx, my, mw, mh = 710.0, 9.5, 102.0, 20.0
    mcx, mcy = mx + mw / 2.0, my + mh + 15.0
    ticks = []
    for ang in range(-36, 37, 12):
        rad = math.radians(ang - 90)
        major = (ang % 24 == 0)
        r0 = 24.5 if major else 26.5
        r1 = 30.5
        ticks.append(
            f"M{fmt(mcx + math.cos(rad) * r0, 1)} {fmt(mcy + math.sin(rad) * r0, 1)}"
            f"L{fmt(mcx + math.cos(rad) * r1, 1)} {fmt(mcy + math.sin(rad) * r1, 1)}"
        )
    meter_svg = (
        f'<g class="hud">'
        f'<g class="hudt">{mono_label("ANODE V", 7.6, mx - 8.5, 22.2, c["silk_dim"], tracking=0.7, anchor="end", font=MONO)}</g>'
        f'<clipPath id="mclip"><rect x="{mx}" y="{my}" width="{mw}" height="{mh}" rx="3.2"/></clipPath>'
        f'<rect x="{mx}" y="{my}" width="{mw}" height="{mh}" rx="3.2" fill="{c["meter_bg"]}" stroke="{c["meter_border"]}" stroke-width="0.95"/>'
        f'<g clip-path="url(#mclip)">'
        f'<ellipse cx="{mcx}" cy="{my + mh + 2}" rx="46" ry="15" fill="{c["meter_glow"]}" fill-opacity="{c["meter_glow_op"]}"/>'
        f'<path d="M{mx + 25} {my + 13.8}Q{mcx} {my + 4.4} {mx + mw - 25} {my + 13.8}" fill="none" stroke="{c["meter_tick"]}" stroke-opacity="0.48" stroke-width="0.65"/>'
        f'<path d="{"".join(ticks)}" stroke="{c["meter_tick"]}" stroke-opacity="0.82" stroke-width="0.85"/>'
        f'{mono_label("150", 5.6, mx + 6.5, my + 16.8, c["meter_tick"], tracking=0.1, anchor="start", font=MONO_REG)}'
        f'{mono_label("190", 5.6, mx + mw - 6.5, my + 16.8, c["meter_tick"], tracking=0.1, anchor="end", font=MONO_REG)}'
        f'<g transform="translate({fmt(mcx, 1)} {fmt(mcy, 1)})">'
        f'<line class="ndl" x1="0" y1="0" x2="0" y2="-30.8" stroke="{c["meter_needle"]}" stroke-width="1.35" stroke-linecap="round"/>'
        f'</g>'
        f'<circle cx="{mcx}" cy="{my + mh + 1.2}" r="4.0" fill="{c["meter_border"]}"/>'
        f'<rect x="{mx + 1}" y="{my + 1}" width="{mw - 2}" height="5.2" fill="#ffffff" fill-opacity="0.09"/>'
        f'</g></g>'
    )

    # Top bezel header strip (clean horizontal alignment along y = 19.5)
    header_svg = (
        f'<g class="hud">'
        f'<circle cx="38" cy="19.5" r="5.4" fill="{c["jewel_ring"]}"/>'
        f'<circle class="pil" cx="38" cy="19.5" r="5.0" fill="url(#pilg)"/>'
        f'<circle class="pil" cx="38" cy="19.5" r="2.5" fill="{c["jewel_glow"]}"/>'
        f'<circle cx="37.3" cy="18.7" r="0.95" fill="{c["jewel_core"]}"/>'
        f'<g class="hudt">{mono_label("HV 170V DC · COLD CATHODE · Ne-Hg", 8.4, 51.0, 22.3, c["silk"], tracking=0.85, font=MONO)}</g>'
        f'</g>{meter_svg}'
    )

    # Engraved bottom specification faceplate (cleanly flanked by the lower chassis screws!)
    plaque_svg = ""
    bot_screw_y = chassis_bot - 12.0
    if has_text:
        dk_y = plaque_top + (plaque_h - desk_h) / 2.0
        ph_y = plaque_top + (plaque_h - mob_h) / 2.0
        bot_screw_y = plaque_top + plaque_h / 2.0
        plaque_svg = (
            f'<rect x="30" y="{fmt(plaque_top, 1)}" width="786" height="{fmt(plaque_h, 1)}" rx="6" '
            f'fill="{c["plate_bg"]}" stroke="{c["plate_rule"]}" stroke-width="0.85"/>'
            f'<g class="dk" transform="translate(0 {fmt(dk_y, 2)})">{desk_svg}</g>'
            f'<g class="ph" transform="translate(0 {fmt(ph_y, 2)})">{mob_svg}</g>'
        )

    # 4 corner precision slotted machine screws (flanking top bezel and lower specification plaque cleanly)
    screws = "".join(
        screw_svg(sx, sy, ang, c)
        for sx, sy, ang in (
            (16.0, 19.5, 32),
            (830.0, 19.5, 118),
            (16.0, bot_screw_y, 145),
            (830.0, bot_screw_y, 24),
        )
    )

    # Pure vector CSS keyframes (snappy electronic cathode switching + organic 60 Hz plasma breath)
    css = f"""
svg{{overflow:hidden}}
.ghw{{fill:none;stroke:{c["ghost_wire"]};stroke-width:3.4;stroke-linecap:round;stroke-linejoin:round;opacity:{c["ghost_op"]}}}
.po,.pm,.pi,.pc,.st{{fill:none;stroke-linecap:round;stroke-linejoin:round}}
.po{{stroke:{c["plasma_outer"]};stroke-width:21;opacity:{c["plasma_outer_op"]}}}
.pm{{stroke:{c["plasma_mid"]};stroke-width:11.5;opacity:{c["plasma_mid_op"]}}}
.pi{{stroke:{c["plasma_inner"]};stroke-width:5.4;opacity:{c["plasma_inner_op"]}}}
.pc{{stroke:{c["plasma_core"]};stroke-width:2.3;opacity:{c["plasma_core_op"]}}}
.st{{stroke:{c["plasma_core"]};stroke-width:12;opacity:0;animation:strike {LOOP}s linear infinite}}
.cm{{animation:mainlit {LOOP}s linear infinite}}
.cd{{animation:dashlit 3.2s ease-in-out infinite}}
.cg0{{opacity:0;animation:g0 {LOOP}s linear infinite}}
.cg1{{opacity:0;animation:g1 {LOOP}s linear infinite}}
.cg2{{opacity:0;animation:g2 {LOOP}s linear infinite}}
.cb{{animation:breath 3.2s ease-in-out infinite}}
.sp{{animation:spillp 3.2s ease-in-out infinite}}
.pil{{animation:pilot 2.6s ease-in-out infinite}}
.ndl{{animation:needle {LOOP}s ease-in-out infinite}}
.ph{{visibility:hidden}}
@keyframes mainlit{{
  0%{{opacity:1}}
  0.35%{{opacity:0.05}}
  5.35%{{opacity:0.05}}
  5.75%{{opacity:1}}
  34%{{opacity:0.95}}
  58%{{opacity:1}}
  82%{{opacity:0.96}}
  100%{{opacity:1}}
}}
@keyframes g0{{
  0%,0.35%{{opacity:0}}
  0.65%,1.80%{{opacity:0.94}}
  2.05%,100%{{opacity:0}}
}}
@keyframes g1{{
  0%,2.00%{{opacity:0}}
  2.30%,3.45%{{opacity:0.94}}
  3.70%,100%{{opacity:0}}
}}
@keyframes g2{{
  0%,3.65%{{opacity:0}}
  3.95%,5.10%{{opacity:0.96}}
  5.35%,100%{{opacity:0}}
}}
@keyframes strike{{
  0%,5.45%{{opacity:0}}
  5.95%{{opacity:0.52}}
  8.4%,100%{{opacity:0}}
}}
@keyframes dashlit{{0%,100%{{opacity:0.92}}50%{{opacity:1}}}}
@keyframes breath{{0%,100%{{opacity:0.80}}50%{{opacity:1}}}}
@keyframes spillp{{0%,100%{{opacity:0.74}}50%{{opacity:1}}}}
@keyframes pilot{{0%,100%{{opacity:0.78}}45%{{opacity:1}}70%{{opacity:0.86}}}}
@keyframes needle{{
  0%,14%{{transform:rotate(0deg)}}
  24%{{transform:rotate(-8deg)}}
  38%{{transform:rotate(-13deg)}}
  54%{{transform:rotate(-10deg)}}
  72%{{transform:rotate(-14deg)}}
  80%{{transform:rotate(5deg)}}
  88%,100%{{transform:rotate(0deg)}}
}}
@media (max-width:420px){{
  .dk,.idx,.hudt{{visibility:hidden}}
  .ph{{visibility:visible}}
}}
@media (prefers-reduced-motion:reduce){{
  .cm,.cd,.cg0,.cg1,.cg2,.st,.cb,.sp,.pil,.ndl{{animation:none!important}}
  .cg0,.cg1,.cg2,.st{{opacity:0!important}}
  .cm,.cd{{opacity:1!important}}
}}
"""

    defs = f"""<defs>
<linearGradient id="chas" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["chassis_top"]}"/>
  <stop offset="0.18" stop-color="{c["chassis_mid"]}"/>
  <stop offset="1" stop-color="{c["chassis_bot"]}"/>
</linearGradient>
<pattern id="grain" width="120" height="4" patternUnits="userSpaceOnUse">
  <line x1="0" y1="1" x2="120" y2="1" stroke="{c["grain"]}" stroke-opacity="{c["grain_op"]}" stroke-width="0.6"/>
  <line x1="0" y1="3" x2="120" y2="3" stroke="{c["grain"]}" stroke-opacity="{c["grain_op"]}" stroke-width="0.4"/>
</pattern>
<linearGradient id="baybg" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["bay_top"]}"/>
  <stop offset="1" stop-color="{c["bay_bot"]}"/>
</linearGradient>
<linearGradient id="baysh" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#000000" stop-opacity="0.56"/>
  <stop offset="1" stop-color="#000000" stop-opacity="0"/>
</linearGradient>
<linearGradient id="bayshl" x1="0" y1="0" x2="1" y2="0">
  <stop offset="0" stop-color="#000000" stop-opacity="0.46"/>
  <stop offset="1" stop-color="#000000" stop-opacity="0"/>
</linearGradient>
<linearGradient id="bayshr" x1="1" y1="0" x2="0" y2="0">
  <stop offset="0" stop-color="#000000" stop-opacity="0.46"/>
  <stop offset="1" stop-color="#000000" stop-opacity="0"/>
</linearGradient>
<pattern id="rib" width="8" height="16" patternUnits="userSpaceOnUse">
  <line x1="2" y1="0" x2="2" y2="16" stroke="{c["bay_rib"]}" stroke-opacity="{c["bay_rib_op"]}" stroke-width="1"/>
  <line x1="6" y1="0" x2="6" y2="16" stroke="#000000" stroke-opacity="0.16" stroke-width="1"/>
</pattern>
<linearGradient id="deck" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["deck_top"]}"/>
  <stop offset="0.55" stop-color="{c["deck_mid"]}"/>
  <stop offset="1" stop-color="{c["deck_bot"]}"/>
</linearGradient>
<linearGradient id="brass" x1="0" y1="0" x2="1" y2="0">
  <stop offset="0" stop-color="{c["brass_l"]}"/>
  <stop offset="0.28" stop-color="{c["brass_m"]}"/>
  <stop offset="0.52" stop-color="{c["brass_hi"]}"/>
  <stop offset="0.76" stop-color="{c["brass_m"]}"/>
  <stop offset="1" stop-color="{c["brass_r"]}"/>
</linearGradient>
<linearGradient id="chbg" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["chamber_top"]}"/>
  <stop offset="0.65" stop-color="{c["chamber_mid"]}"/>
  <stop offset="1" stop-color="{c["chamber_bot"]}"/>
</linearGradient>
<radialGradient id="getter" cx="44%" cy="22%" r="68%">
  <stop offset="0" stop-color="{c["getter_hi"]}" stop-opacity="0.74"/>
  <stop offset="0.48" stop-color="{c["getter_mid"]}" stop-opacity="0.50"/>
  <stop offset="0.78" stop-color="{c["getter_lo"]}" stop-opacity="0.18"/>
  <stop offset="1" stop-color="{c["getter_lo"]}" stop-opacity="0"/>
</radialGradient>
<radialGradient id="getterhi" cx="50%" cy="40%" r="55%">
  <stop offset="0" stop-color="{c["getter_hi"]}" stop-opacity="0.34"/>
  <stop offset="1" stop-color="{c["getter_hi"]}" stop-opacity="0"/>
</radialGradient>
<linearGradient id="sock" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["socket_top"]}"/>
  <stop offset="1" stop-color="{c["socket_bot"]}"/>
</linearGradient>
<radialGradient id="baura" cx="50%" cy="50%" r="50%">
  <stop offset="0" stop-color="{c["bay_aura"]}" stop-opacity="{c["bay_aura_op"]}"/>
  <stop offset="0.55" stop-color="{c["bay_aura"]}" stop-opacity="{fmt(float(c["bay_aura_op"]) * 0.30, 2)}"/>
  <stop offset="1" stop-color="{c["bay_aura"]}" stop-opacity="0"/>
</radialGradient>
<radialGradient id="cbg" cx="50%" cy="50%" r="55%">
  <stop offset="0" stop-color="{c["plasma_bg"]}" stop-opacity="{c["plasma_bg_op"]}"/>
  <stop offset="0.58" stop-color="{c["plasma_bg"]}" stop-opacity="{fmt(float(c["plasma_bg_op"]) * 0.36, 2)}"/>
  <stop offset="1" stop-color="{c["plasma_bg"]}" stop-opacity="0"/>
</radialGradient>
<radialGradient id="merc" cx="50%" cy="50%" r="55%">
  <stop offset="0" stop-color="{c["mercury"]}" stop-opacity="{c["mercury_op"]}"/>
  <stop offset="1" stop-color="{c["mercury"]}" stop-opacity="0"/>
</radialGradient>
<radialGradient id="spill" cx="50%" cy="42%" r="55%">
  <stop offset="0" stop-color="{c["spill"]}" stop-opacity="{c["spill_op"]}"/>
  <stop offset="0.52" stop-color="{c["spill"]}" stop-opacity="{fmt(float(c["spill_op"]) * 0.35, 2)}"/>
  <stop offset="1" stop-color="{c["spill"]}" stop-opacity="0"/>
</radialGradient>
<radialGradient id="pilg" cx="50%" cy="50%" r="50%">
  <stop offset="0" stop-color="{c["jewel_glow"]}" stop-opacity="0.78"/>
  <stop offset="1" stop-color="{c["jewel_glow"]}" stop-opacity="0"/>
</radialGradient>
<linearGradient id="specl" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["spec_left"]}" stop-opacity="{c["spec_left_op"]}"/>
  <stop offset="0.68" stop-color="{c["spec_left"]}" stop-opacity="{fmt(float(c["spec_left_op"]) * 0.48, 2)}"/>
  <stop offset="1" stop-color="{c["spec_left"]}" stop-opacity="0"/>
</linearGradient>
<linearGradient id="specr" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["spec_right"]}" stop-opacity="{c["spec_right_op"]}"/>
  <stop offset="1" stop-color="{c["spec_right"]}" stop-opacity="0"/>
</linearGradient>
<linearGradient id="wglass" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{c["glass_warm"]}" stop-opacity="0"/>
  <stop offset="0.5" stop-color="{c["glass_warm"]}" stop-opacity="{c["glass_warm_op"]}"/>
  <stop offset="1" stop-color="{c["glass_warm"]}" stop-opacity="0"/>
</linearGradient>
<pattern id="hex" width="5.369" height="9.3" patternUnits="userSpaceOnUse">
  <path d="{hex_path}" fill="none" stroke="{c["mesh_stroke"]}" stroke-opacity="{c["mesh_op"]}" stroke-width="0.50"/>
</pattern>
<pattern id="hexfg" width="5.369" height="9.3" patternUnits="userSpaceOnUse">
  <path d="{hex_path}" fill="none" stroke="{c["mesh_stroke"]}" stroke-opacity="{c["mesh_fg_op"]}" stroke-width="0.38"/>
</pattern>
<pattern id="hexhi" width="5.369" height="9.3" patternUnits="userSpaceOnUse">
  <path d="{hex_path}" fill="none" stroke="{c["mesh_hi"]}" stroke-opacity="{c["mesh_hi_op"]}" stroke-width="0.34"/>
</pattern>
{glyph_defs}
{tpl_defs}
</defs>"""

    chassis_h = chassis_bot - 4.0
    label = NP.esc(
        f"{NAME} glowing inside a bank of cold-cathode Nixie tubes."
        + (f" {NP.plain(CFG['role'])}" if CFG["role"] else "")
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{label}"><title>{label}</title>'
        f'<style>{css}</style>{defs}'
        f'<rect x="4" y="4" width="838" height="{fmt(chassis_h, 1)}" rx="13" fill="url(#chas)" '
        f'stroke="{c["chassis_stroke"]}" stroke-width="1.2"/>'
        f'<rect x="4.6" y="4.6" width="836.8" height="{fmt(chassis_h - 1.2, 1)}" rx="12.4" fill="url(#grain)"/>'
        f'<path d="M18 5.2H828" stroke="{c["chassis_hi"]}" stroke-opacity="0.68" stroke-width="1" stroke-linecap="round"/>'
        f'<path d="M18 {fmt(chassis_bot - 1.0, 1)}H828" stroke="{c["chassis_lo"]}" stroke-opacity="0.72" stroke-width="1" stroke-linecap="round"/>'
        f'{screws}{header_svg}{"".join(bays_svg)}{"".join(tubes_svg)}{plaque_svg}'
        f'</svg>'
    )


def link_svg(theme, label):
    """Matching machined front-panel switch keycap with a miniature NE-2 glowing amber pilot jewel."""
    c = THEMES[theme]
    h = 36
    d_lbl, w_lbl, _, _ = text_path(MONO, label, 12.2, tracking=0.35)
    d_arr, w_arr, _, _ = text_path(MONO_REG, "↗", 11.5)
    pad_l = 27.0
    pad_r = 13.0
    gap_arr = 7.0
    total_w = min(300, math.ceil(pad_l + w_lbl + gap_arr + w_arr + pad_r))
    avail = total_w - pad_l - gap_arr - w_arr - pad_r
    sx = min(1.0, avail / max(1.0, w_lbl))

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{h}" viewBox="0 0 {total_w} {h}" '
        f'role="img" aria-label="{NP.esc(label)}"><title>{NP.esc(label)}</title>'
        f'<defs>'
        f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{c["btn_top"]}"/><stop offset="1" stop-color="{c["btn_bot"]}"/>'
        f'</linearGradient>'
        f'<radialGradient id="jg" cx="50%" cy="50%" r="50%">'
        f'<stop offset="0" stop-color="{c["jewel_glow"]}" stop-opacity="0.88"/>'
        f'<stop offset="1" stop-color="{c["jewel_glow"]}" stop-opacity="0"/>'
        f'</radialGradient>'
        f'</defs>'
        f'<rect x="1.5" y="3.2" width="{total_w - 3}" height="31.8" rx="7.5" fill="{c["btn_shadow"]}" fill-opacity="0.38"/>'
        f'<rect x="1" y="2" width="{total_w - 2}" height="32" rx="7.5" fill="url(#bg)" '
        f'stroke="{c["btn_border"]}" stroke-width="1"/>'
        f'<line x1="9" y1="3.1" x2="{total_w - 9}" y2="3.1" stroke="{c["btn_hi"]}" stroke-opacity="0.62" stroke-width="0.9"/>'
        f'<circle cx="14.5" cy="18" r="5.2" fill="{c["jewel_ring"]}"/>'
        f'<circle cx="14.5" cy="18" r="4.8" fill="url(#jg)"/>'
        f'<circle cx="14.5" cy="18" r="2.4" fill="{c["jewel_glow"]}"/>'
        f'<circle cx="13.9" cy="17.3" r="0.9" fill="{c["jewel_core"]}"/>'
        f'<path fill="{c["btn_text"]}" transform="translate({fmt(pad_l, 1)} 22.2) scale({fmt(sx, 3)} 1)" d="{d_lbl}"/>'
        f'<path fill="{c["btn_arrow"]}" transform="translate({fmt(pad_l + w_lbl * sx + gap_arr, 1)} 21.6)" d="{d_arr}"/>'
        f'</svg>'
    )


def main():
    rack = compute_rack()
    for theme in ("dark", "light"):
        NP.write(theme, build_svg(theme, rack))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {len(rack['rows'])} row(s), {rack['n_tubes']} tube(s), tube {rack['tw']:.1f}x{rack['th']:.1f} px")


if __name__ == "__main__":
    main()

