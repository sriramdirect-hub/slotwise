from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path("docs/screenshots")
OUT.mkdir(parents=True, exist_ok=True)

NAVY = (22, 36, 58)
TEAL = (29, 122, 110)
TEAL_2 = (47, 165, 148)
GOLD = (233, 185, 73)
BG = (243, 246, 251)
CARD = (255, 255, 255)
TEXT = (22, 36, 58)
MUTED = (75, 90, 110)
BORDER = (219, 227, 236)
LIGHT_TEAL = (227, 244, 240)

W, H = 1200, 720


def font(size, bold=False):
    names = ["segoeuib.ttf" if bold else "segoeui.ttf", "arialbd.ttf" if bold else "arial.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


F_TITLE = font(30, True)
F_H2 = font(20, True)
F_BODY = font(17)
F_SMALL = font(14)
F_BIG = font(26, True)


def base(title):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 62], fill=NAVY)
    d.text((28, 16), "Slotwise", font=F_H2, fill=(255, 255, 255))
    x = 300
    for item in ["Dashboard", "Calendar", "Book", "Group", "Recurring", "Profile"]:
        color = (255, 255, 255) if item == title else (190, 200, 215)
        d.text((x, 21), item, font=F_SMALL, fill=color)
        x += 110
    return img, d


def card(d, box, title=None):
    d.rounded_rectangle(box, radius=18, fill=CARD, outline=BORDER, width=1)
    if title:
        d.text((box[0] + 26, box[1] + 20), title, font=F_H2, fill=TEXT)


def pill(d, xy, text, fill, color):
    x, y = xy
    w = d.textlength(text, font=F_SMALL) + 22
    d.rounded_rectangle([x, y, x + w, y + 26], radius=13, fill=fill)
    d.text((x + 11, y + 4), text, font=F_SMALL, fill=color)


def book():
    img, d = base("Book")
    d.text((40, 84), "Book a meeting", font=F_TITLE, fill=TEXT)
    card(d, [40, 140, 1160, 240])
    for i, (label, value) in enumerate([("Their email", "maya@example.com"),
                                        ("Date", "04 Mar 2027"),
                                        ("Duration", "30 minutes")]):
        x = 66 + i * 340
        d.text((x, 162), label, font=F_SMALL, fill=MUTED)
        d.rounded_rectangle([x, 186, x + 300, 222], radius=10, outline=BORDER, fill=CARD)
        d.text((x + 12, 194), value, font=F_BODY, fill=TEXT)

    slots = [("10:00 AM", "Best fit", 92), ("02:30 PM", "", 78), ("04:00 PM", "", 64)]
    for i, (time_text, badge, score) in enumerate(slots):
        x = 40 + i * 380
        best = i == 0
        fill = LIGHT_TEAL if best else CARD
        d.rounded_rectangle([x, 270, x + 340, 630], radius=18, fill=fill,
                            outline=TEAL if best else BORDER, width=2 if best else 1)
        if badge:
            pill(d, (x + 22, 292), badge.upper(), TEAL, (255, 255, 255))
        d.text((x + 22, 340), "You", font=F_SMALL, fill=MUTED)
        d.text((x + 22, 362), time_text, font=F_BIG, fill=TEXT)
        d.text((x + 22, 410), "Maya", font=F_SMALL, fill=MUTED)
        d.text((x + 22, 432), "03:30 PM" if i == 0 else "08:30 PM", font=F_BODY, fill=TEXT)
        d.rounded_rectangle([x + 22, 478, x + 318, 486], radius=4, fill=BORDER)
        d.rounded_rectangle([x + 22, 478, x + 22 + int(296 * score / 100), 486], radius=4, fill=TEAL)
        for j, reason in enumerate(["Inside core hours for everyone", "Clear time before and after"]):
            d.text((x + 22, 508 + j * 26), "• " + reason, font=F_SMALL, fill=MUTED)
        d.rounded_rectangle([x + 22, 570, x + 318, 612], radius=12, fill=TEAL)
        d.text((x + 120, 583), "Request this time", font=F_BODY, fill=(255, 255, 255))
    img.save(OUT / "book.png")


def group():
    img, d = base("Group")
    d.text((40, 84), "When everyone could meet", font=F_TITLE, fill=TEXT)
    card(d, [40, 140, 1160, 690])
    d.text((66, 164), "Meeting with Maya, Leo, and Ravi · 60 minutes", font=F_SMALL, fill=MUTED)
    levels = [
        [1, 2, 3, 4, 4, 2],
        [0, 2, 4, 4, 3, 1],
        [2, 3, 4, 4, 4, 2],
        [1, 1, 2, 3, 2, 0],
    ]
    times = ["09:00", "10:00", "11:00", "12:00", "13:00", "14:00"]
    tints = {
        0: (246, 248, 251), 1: (214, 238, 233), 2: (170, 222, 212),
        3: (104, 193, 178), 4: TEAL,
    }
    for r, row in enumerate(levels):
        for c, level in enumerate(row):
            x = 66 + c * 180
            y = 200 + r * 110
            fill = tints[level]
            text_color = (255, 255, 255) if level == 4 else TEXT
            d.rounded_rectangle([x, y, x + 164, y + 96], radius=12, fill=fill, outline=BORDER)
            d.text((x + 14, y + 12), times[c], font=F_BODY, fill=text_color)
            label = "Everyone free" if level == 4 else f"{level} of 3 free"
            d.text((x + 14, y + 52), label, font=F_SMALL, fill=text_color)
    d.text((66, 650), "Darker cells mean more people are free. Fully open times can be requested.",
           font=F_SMALL, fill=MUTED)
    img.save(OUT / "group.png")


def dashboard():
    img, d = base("Dashboard")
    d.text((40, 84), "Your meetings", font=F_TITLE, fill=TEXT)
    card(d, [40, 140, 1160, 250], "Waiting for your reply")
    d.text((66, 188), "Product review · from Maya · Mon 4 Mar, 10:00 AM", font=F_BODY, fill=TEXT)
    pill(d, (880, 184), "Accept", TEAL, (255, 255, 255))
    pill(d, (1000, 184), "Decline", (253, 236, 234), (180, 35, 24))

    card(d, [40, 270, 1160, 640], "Upcoming")
    rows = [
        ("Design sync", "Tue 5 Mar, 02:30 PM", "confirmed"),
        ("Weekly check-in", "Wed 6 Mar, 09:00 AM", "confirmed"),
        ("Client intro", "Thu 7 Mar, 11:30 AM", "pending"),
    ]
    for i, (name, when, status) in enumerate(rows):
        y = 316 + i * 74
        d.line([66, y + 56, 1134, y + 56], fill=BORDER)
        d.text((66, y + 6), name, font=F_BODY, fill=TEXT)
        d.text((420, y + 8), when, font=F_BODY, fill=MUTED)
        if status == "confirmed":
            pill(d, (930, y + 6), "Confirmed", LIGHT_TEAL, TEAL)
        else:
            pill(d, (930, y + 6), "Pending", (255, 246, 220), (107, 77, 0))
    img.save(OUT / "dashboard.png")


def calendar():
    img, d = base("Calendar")
    d.text((40, 84), "Calendar", font=F_TITLE, fill=TEXT)
    card(d, [40, 140, 1160, 690])
    days = ["Mon 1", "Tue 2", "Wed 3", "Thu 4", "Fri 5"]
    for i, day in enumerate(days):
        d.text((150 + i * 200, 168), day, font=F_BODY, fill=MUTED)
    for hour in range(9, 18):
        y = 200 + (hour - 9) * 50
        d.text((66, y), f"{hour:02d}:00", font=F_SMALL, fill=MUTED)
        d.line([120, y + 10, 1130, y + 10], fill=BORDER)
    events = [
        (0, 10, 1.5, "Standup", TEAL, (255, 255, 255)),
        (1, 14, 1, "Design sync", TEAL, (255, 255, 255)),
        (2, 9, 1, "Check-in", TEAL, (255, 255, 255)),
        (3, 11, 1, "Client intro", (255, 246, 220), (107, 77, 0)),
        (4, 15, 2, "Busy: dentist", (230, 236, 243), MUTED),
    ]
    for col, start, length, label, fill, color in events:
        x = 140 + col * 200
        y = 200 + (start - 9) * 50
        d.rounded_rectangle([x, y, x + 170, y + int(length * 50) - 6], radius=8, fill=fill)
        d.text((x + 12, y + 8), label, font=F_SMALL, fill=color)
    img.save(OUT / "calendar.png")


if __name__ == "__main__":
    book()
    group()
    dashboard()
    calendar()
    print("Saved to", OUT.resolve())