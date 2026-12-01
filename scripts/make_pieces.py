"""Draw the turned-wood pieces used by the HTML board."""

from pathlib import Path


# All pieces share the same lathe-turned foot. The crown and body identify the piece.
SHAPES = {
    "P": ('M20 43h24c-1-5-5-7-7-12a11 11 0 1 0-10 0c-2 5-6 7-7 12z', 'M25 37h14'),
    "N": ('M16 44c3-6 4-13 12-19l-7 3-7-4 9-11 5-2 4-8 8 8c8 5 12 15 11 26l-3 7z',
          'M27 18h1m10-6c6 5 8 11 8 20M20 39h29'),
    "B": ('M19 44h26c-2-6-5-9-8-11 7-2 11-7 10-12C47 13 37 7 32 4 27 7 17 13 17 21c-1 5 3 10 10 12-3 2-6 5-8 11z',
          'm37 11-9 13m-6 6c5 4 15 4 20 0'),
    "R": ('M16 7h8v7h5V7h6v7h5V7h8v15l-6 5v13l4 4H18l4-4V27l-6-5z',
          'M17 21h30m-26 7h22M25 38h14'),
    "Q": ('M12 15l10 9 2-13 8 12 8-12 2 13 10-9-6 20-6 5 4 4H20l4-4-6-5z',
          'M18 35h28m-22 5h16', ((11, 13, 3), (24, 9, 3), (32, 7, 3), (40, 9, 3), (53, 13, 3))),
    "K": ('M20 44h24l-3-8c6-4 13-11 11-18-2-6-9-7-15-2l-5 5-5-5c-6-5-13-4-15 2-2 7 5 14 11 18z',
          'M23 36h18M32 21v12', (), 'M29 4h6v5h5v5h-5v6h-6v-6h-5V9h5z'),
}

PALETTES = {
    "w": ("#fff1cc", "#dfb881", "#ab7548", "#59402a", "#fff6df"),
    "b": ("#84513a", "#553222", "#241912", "#21150e", "#c38e60"),
}


def drawing(kind: str, side: str) -> str:
    top, middle, bottom, outline, glint = PALETTES[side]
    body, detail, *parts = SHAPES[kind]
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in (parts[0] if parts else ()))
    crown = f'<path d="{parts[1]}"/>' if len(parts) == 2 else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient id="wood" x1="0" y1="0" x2="1" y2="1">
<stop stop-color="{top}"/><stop offset=".44" stop-color="{middle}"/><stop offset="1" stop-color="{bottom}"/>
</linearGradient></defs>
<ellipse cx="33" cy="58" rx="23" ry="3" fill="#170f0a" opacity=".28"/>
<g fill="url(#wood)" stroke="{outline}" stroke-width="1.7" stroke-linejoin="round">
<path d="{body}"/>{dots}{crown}
<path d="M18 43h28l1 6c4 1 6 3 6 6v2H11v-2c0-3 2-5 6-6z"/>
</g>
<path d="{detail}M19 47h26m-30 7h34" fill="none" stroke="{glint}" stroke-width="1.3" opacity=".65" stroke-linecap="round"/>
</svg>"""


destination = Path(__file__).resolve().parents[1] / "web" / "pieces"
destination.mkdir(exist_ok=True)
for color in PALETTES:
    for piece in SHAPES:
        (destination / (color + piece + ".svg")).write_text(drawing(piece, color), encoding="utf-8")
