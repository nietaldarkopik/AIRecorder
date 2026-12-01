"""Visual edit styles. Colors are RGB tuples; renderer converts to BGR."""
F = "C:/Windows/Fonts/"

STYLES = {
    "pop": {
        "label": "Pop Kuning",
        "desc": "Edukasi energik: caption kapital putih dengan kata aktif kuning, panel kaca gelap, zoom tegas, SFX pop & whoosh.",
        "ref": "Edukasi / tips (gaya edit awal kita)",
        "font_head": F + "seguibl.ttf", "font_body": F + "arialbd.ttf", "font_cap": F + "seguibl.ttf",
        "cap_upper": True, "cap_color": (255, 255, 255), "cap_hl": (255, 210, 63), "cap_hl_mode": "color", "cap_stroke": 7, "cap_words": 3,
        "accent": (255, 210, 63), "accent2": (255, 77, 77), "good": (61, 220, 132),
        "panel_fill": (14, 14, 20, 220), "panel_border": (255, 255, 255, 45), "panel_text": (255, 255, 255), "radius": 28, "shadow": "soft",
        "chip_bg": (14, 14, 20, 225), "chip_num_bg": (255, 210, 63), "chip_text": (255, 255, 255), "chip_num_text": (15, 15, 15),
        "stamp_color": (255, 77, 77), "stamp_tilt": 0, "title_color": (255, 210, 63),
        "grade": {"sat": 1.0, "contrast": 1.04, "lift": 0, "tint": (1.0, 1.0, 1.0)}, "vignette": 0.28, "letterbox": False,
        "progress": True, "zoom_amt": 1.0, "sfx": {"whoosh": 1.0, "pop": 1.0, "ding": 1.0, "boom": 1.0}, "boom_hz": 110,
    },
    "investigasi": {
        "label": "Investigasi / Berita",
        "desc": "Ala explainer berita (Gerald Vincent): aksen merah, kartu putih teks hitam, stempel miring, label BREAKING, potongan cepat.",
        "ref": "Gerald Vincent, Narasi, explainer politik",
        "font_head": F + "impact.ttf", "font_body": F + "arialbd.ttf", "font_cap": F + "seguibl.ttf",
        "cap_upper": True, "cap_color": (255, 255, 255), "cap_hl": (255, 255, 255), "cap_hl_mode": "box", "cap_box": (225, 29, 42), "cap_stroke": 6, "cap_words": 3,
        "accent": (225, 29, 42), "accent2": (225, 29, 42), "good": (0, 170, 90),
        "panel_fill": (250, 250, 247, 245), "panel_border": (0, 0, 0, 0), "panel_text": (20, 20, 22), "radius": 6, "shadow": "soft",
        "chip_bg": (20, 20, 22, 240), "chip_num_bg": (225, 29, 42), "chip_text": (255, 255, 255), "chip_num_text": (255, 255, 255),
        "stamp_color": (225, 29, 42), "stamp_tilt": -6, "stamp_box": True, "title_color": (255, 255, 255), "breaking": True,
        "grade": {"sat": 0.92, "contrast": 1.10, "lift": -4, "tint": (1.02, 1.0, 0.98)}, "vignette": 0.32, "letterbox": False,
        "progress": True, "zoom_amt": 1.25, "sfx": {"whoosh": 1.2, "pop": 0.7, "ding": 0.6, "boom": 1.2}, "boom_hz": 95,
    },
    "misteri": {
        "label": "Misteri Gelap",
        "desc": "Ala Nessie Judge: grading gelap dingin, letterbox sinematik, font serif, aksen merah darah, zoom pelan, boom dalam.",
        "ref": "Nessie Judge, true crime, misteri, horor",
        "font_head": F + "georgiab.ttf", "font_body": F + "georgia.ttf", "font_cap": F + "georgiab.ttf",
        "cap_upper": False, "cap_color": (240, 236, 228), "cap_hl": (230, 40, 40), "cap_hl_mode": "color", "cap_stroke": 5, "cap_words": 4,
        "accent": (200, 22, 30), "accent2": (200, 22, 30), "good": (200, 200, 200),
        "panel_fill": (8, 6, 8, 215), "panel_border": (200, 22, 30, 140), "panel_text": (240, 236, 228), "radius": 4, "shadow": "soft",
        "chip_bg": (8, 6, 8, 220), "chip_num_bg": (200, 22, 30), "chip_text": (240, 236, 228), "chip_num_text": (255, 255, 255),
        "stamp_color": (210, 25, 30), "stamp_tilt": 0, "title_color": (240, 236, 228),
        "grade": {"sat": 0.72, "contrast": 1.14, "lift": -10, "tint": (0.97, 0.99, 1.06)}, "vignette": 0.55, "letterbox": True,
        "progress": False, "zoom_amt": 0.7, "slow_zoom": True, "sfx": {"whoosh": 0.8, "pop": 0.0, "ding": 0.0, "boom": 1.4}, "boom_hz": 70,
    },
    "minimal": {
        "label": "Clean Minimal",
        "desc": "Bersih & premium: kartu putih membulat, teks gelap, caption huruf biasa, zoom halus, SFX lembut.",
        "ref": "Tech review, bisnis, edukasi kalem",
        "font_head": F + "seguisb.ttf", "font_body": F + "segoeui.ttf", "font_cap": F + "seguisb.ttf",
        "cap_upper": False, "cap_color": (255, 255, 255), "cap_hl": (120, 200, 255), "cap_hl_mode": "color", "cap_stroke": 0, "cap_shadow": 10, "cap_words": 4,
        "accent": (40, 120, 255), "accent2": (240, 80, 80), "good": (30, 170, 100),
        "panel_fill": (255, 255, 255, 240), "panel_border": (0, 0, 0, 0), "panel_text": (25, 25, 30), "radius": 36, "shadow": "soft",
        "chip_bg": (255, 255, 255, 235), "chip_num_bg": (40, 120, 255), "chip_text": (25, 25, 30), "chip_num_text": (255, 255, 255),
        "stamp_color": (255, 255, 255), "stamp_tilt": 0, "title_color": (255, 255, 255),
        "grade": {"sat": 1.02, "contrast": 1.02, "lift": 4, "tint": (1.0, 1.0, 1.01)}, "vignette": 0.12, "letterbox": False,
        "progress": False, "zoom_amt": 0.6, "slow_zoom": True, "sfx": {"whoosh": 0.5, "pop": 0.5, "ding": 0.6, "boom": 0.0}, "boom_hz": 110,
    },
    "genz": {
        "label": "Gen-Z Warna",
        "desc": "Ala Sepulang Sekolah: neo-brutalism, kotak berwarna dengan outline & bayangan tebal, kata aktif dalam kotak warna, animasi memantul.",
        "ref": "Sepulang Sekolah, Kamar Jeri, komedi-edukasi",
        "font_head": F + "seguibl.ttf", "font_body": F + "seguibl.ttf", "font_cap": F + "seguibl.ttf",
        "cap_upper": True, "cap_color": (255, 255, 255), "cap_hl": (20, 20, 20), "cap_hl_mode": "box", "cap_box_cycle": [(255, 214, 0), (0, 224, 200), (255, 92, 168), (140, 110, 255)], "cap_stroke": 7, "cap_words": 3,
        "accent": (255, 214, 0), "accent2": (255, 92, 168), "good": (0, 224, 200),
        "panel_fill": (255, 252, 240, 255), "panel_border": (20, 20, 20, 255), "panel_text": (20, 20, 20), "radius": 18, "shadow": "hard",
        "chip_bg": (255, 252, 240, 255), "chip_num_bg": (255, 92, 168), "chip_text": (20, 20, 20), "chip_num_text": (255, 255, 255),
        "stamp_color": (255, 214, 0), "stamp_tilt": -4, "title_color": (255, 214, 0),
        "grade": {"sat": 1.15, "contrast": 1.05, "lift": 2, "tint": (1.0, 1.0, 1.0)}, "vignette": 0.15, "letterbox": False,
        "progress": True, "zoom_amt": 1.2, "bouncy": True, "sfx": {"whoosh": 1.0, "pop": 1.3, "ding": 1.0, "boom": 0.8}, "boom_hz": 120,
    },
}


def public():
    return [{"id": k, "label": v["label"], "desc": v["desc"], "ref": v["ref"]} for k, v in STYLES.items()]
