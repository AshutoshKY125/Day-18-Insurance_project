"""Draw fictional ID cards and selfies with Pillow, for testing e-KYC without real people.

Faces are simple cartoon avatars defined by a few features (skin, hair, glasses, face
shape), so "same person" and "different person" are easy to plant. Every card is clearly
marked SAMPLE and uses no real emblem or logo. Real photos of real people are never used
(CLAUDE.md section 2: synthetic data only).
"""

import io
from dataclasses import dataclass
from datetime import date

from PIL import Image, ImageDraw, ImageFilter, ImageFont


@dataclass(frozen=True)
class Face:
    skin: tuple[int, int, int]
    hair: tuple[int, int, int]
    glasses: bool
    wide: bool  # face shape
    moustache: bool = False


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def draw_face(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, face: Face) -> None:
    w = int(r * (1.0 if face.wide else 0.82))
    d.ellipse([cx - w - r // 3, cy - r // 2, cx - w + r // 6, cy + r // 3], fill=face.skin)  # ear
    d.ellipse([cx + w - r // 6, cy - r // 2, cx + w + r // 3, cy + r // 3], fill=face.skin)  # ear
    d.ellipse([cx - w, cy - r, cx + w, cy + r], fill=face.skin, outline=(60, 40, 30), width=2)
    d.chord([cx - w, cy - r - r // 6, cx + w, cy + r // 3], 180, 360, fill=face.hair)  # hair
    for ex in (cx - w // 2, cx + w // 2):
        d.ellipse([ex - r // 9, cy - r // 6, ex + r // 9, cy + r // 12], fill=(30, 30, 30))
        if face.glasses:
            d.ellipse(
                [ex - r // 4, cy - r // 4, ex + r // 4, cy + r // 6], outline=(20, 20, 20), width=3
            )
    if face.glasses:
        d.line(
            [cx - w // 2 + r // 4, cy - r // 20, cx + w // 2 - r // 4, cy - r // 20],
            fill=(20, 20, 20),
            width=3,
        )
    d.line([cx, cy, cx - r // 10, cy + r // 3], fill=(90, 60, 40), width=3)  # nose
    if face.moustache:
        d.rectangle([cx - r // 3, cy + r // 3, cx + r // 3, cy + r // 3 + r // 10], fill=face.hair)
    d.arc(
        [cx - r // 3, cy + r // 3, cx + r // 3, cy + r // 1.6], 20, 160, fill=(120, 40, 40), width=4
    )


def draw_hand(d: ImageDraw.ImageDraw, x: int, y: int, s: int, gesture: str, skin: tuple) -> None:
    """A simple hand at (x, y): palm plus the fingers the gesture needs."""
    outline = (60, 40, 30)
    if gesture == "touch_ear":
        d.ellipse([x - s, y - s, x + s, y + s], fill=skin, outline=outline, width=2)
        return
    d.rounded_rectangle(
        [x - s, y, x + s, y + int(s * 1.4)], radius=s // 3, fill=skin, outline=outline, width=2
    )
    if gesture == "thumbs_up":
        d.rounded_rectangle(
            [x - s // 4, y - int(s * 1.2), x + s // 4, y + s // 4],
            radius=s // 5,
            fill=skin,
            outline=outline,
            width=2,
        )
        return
    fingers = {"two_fingers": [1, 2], "three_fingers": [1, 2, 3], "open_palm": [0, 1, 2, 3, 4]}[
        gesture
    ]
    spread = (2 * s) / 5
    for i in fingers:
        fx = int(x - s + spread * i + spread / 2)
        tilt = (i - 2) * s // 6 if gesture == "two_fingers" else 0
        top = y - int(s * (1.5 if i in (1, 2) else 1.1))
        d.rounded_rectangle(
            [fx - s // 6 + tilt, top, fx + s // 6 + tilt, y + s // 4],
            radius=s // 7,
            fill=skin,
            outline=outline,
            width=2,
        )


def selfie(face: Face, gesture: str | None, *, seed_colour: tuple = (214, 226, 236)) -> bytes:
    img = Image.new("RGB", (900, 1100), seed_colour)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 820, 900, 1100], fill=(70, 90, 120))  # shoulders / shirt
    d.ellipse([200, 760, 700, 1300], fill=(70, 110, 160))
    draw_face(d, 450, 470, 230, face)
    if gesture:
        draw_hand(
            d,
            760 if gesture != "touch_ear" else 205,
            380 if gesture != "touch_ear" else 430,
            85,
            gesture,
            face.skin,
        )
    d.text((20, 1060), "SAMPLE SELFIE (drawn avatar)", fill=(255, 255, 255), font=font(26))
    return _jpeg(img)


@dataclass(frozen=True)
class CardData:
    id_type: str
    title: str
    full_name: str
    date_of_birth: date
    gender: str
    id_number_printed: str
    address: str | None = None
    expiry: date | None = None
    tamper_name: bool = False
    glare: bool = False


def id_card(card: CardData, face: Face) -> bytes:
    img = Image.new("RGB", (1200, 760), (246, 244, 236))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1200, 110], fill=(25, 60, 110))
    d.text((40, 30), card.title, fill=(255, 255, 255), font=font(44))
    d.text((900, 40), "SAMPLE", fill=(255, 210, 90), font=font(40))
    d.rectangle([40, 160, 360, 560], fill=(225, 232, 240), outline=(120, 120, 120), width=3)
    photo = Image.new("RGB", (320, 400), (225, 232, 240))
    draw_face(ImageDraw.Draw(photo), 160, 210, 120, face)
    if card.tamper_name:  # a photo that looks pasted on: rotated, with a hard white border
        photo = photo.rotate(4, expand=False, fillcolor=(255, 255, 255))
        ImageDraw.Draw(photo).rectangle([0, 0, 319, 399], outline=(255, 255, 255), width=10)
    img.paste(photo, (40, 160))

    label, value = font(26), font(34)
    rows = [
        ("Name", card.full_name),
        ("Date of birth", card.date_of_birth.strftime("%d/%m/%Y")),
        ("Gender", card.gender.upper()),
        ("Number", card.id_number_printed),
    ]
    if card.expiry:
        rows.append(("Valid till", card.expiry.strftime("%d/%m/%Y")))
    y = 170
    for key, text in rows:
        d.text((410, y), key, fill=(90, 90, 90), font=label)
        tampered = card.tamper_name and key == "Name"
        d.text(
            (410, y + 30),
            text,
            fill=(150, 20, 20) if tampered else (20, 20, 20),
            font=font(40) if tampered else value,
        )
        y += 90
    if card.address:
        d.text((40, 600), f"Address: {card.address}", fill=(40, 40, 40), font=font(26))
    d.text(
        (40, 700),
        "Fictional card for software testing. Not a government document.",
        fill=(110, 110, 110),
        font=font(22),
    )
    if card.glare:  # a burnt-out reflection across the name and number
        glare = Image.new("L", img.size, 0)
        ImageDraw.Draw(glare).ellipse([380, 120, 1180, 520], fill=255)
        glare = glare.filter(ImageFilter.GaussianBlur(40))
        img = Image.composite(Image.new("RGB", img.size, (255, 255, 255)), img, glare)
    return _jpeg(img)


def _jpeg(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=92)
    return out.getvalue()
