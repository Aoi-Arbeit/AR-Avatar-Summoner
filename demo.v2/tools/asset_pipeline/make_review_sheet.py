from PIL import Image, ImageDraw, ImageFont
import os

labels = ["normal", "blink", "smile", "surprise"]
files = {
    "face_01": [f"face_01_{l}.png" for l in labels],
    "face_02": [f"face_02_{l}.png" for l in labels],
}
size = 256
W = size * len(labels)
H = size * len(files)
sheet = Image.new("RGB", (W, H), (255, 255, 255))
draw = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 16)
except Exception:
    font = ImageFont.load_default()
row_h = 0
for face, imgs in files.items():
    for col, name in enumerate(imgs):
        path = os.path.join(os.path.dirname(__file__), "_build", "review", name)
        img = Image.open(path).convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
        sheet.paste(img, (col * size, row_h))
        draw.text((col * size + 8, row_h + size - 22), f"{face} {labels[col]}", fill=(255, 0, 0), font=font)
    row_h += size
out = os.path.join(os.path.dirname(__file__), "_build", "review", "review_sheet.png")
sheet.save(out)
print(out)
