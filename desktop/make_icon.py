"""Gera o ícone da bandeja do S.E.V.E.R.I.N.O. (sem dependências de rede)."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
SIZE = 256

img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)
draw.rounded_rectangle(
    [8, 8, SIZE - 8, SIZE - 8],
    radius=54,
    fill=(47, 47, 43, 255),
    outline=(221, 206, 164, 255),
    width=10,
)

font_path = Path(r"C:\Windows\Fonts\segoeuib.ttf")
font = ImageFont.truetype(str(font_path), 150) if font_path.is_file() else ImageFont.load_default()
text = "S"
box = draw.textbbox((0, 0), text, font=font)
width = box[2] - box[0]
height = box[3] - box[1]
draw.text(
    ((SIZE - width) / 2 - box[0], (SIZE - height) / 2 - box[1] - 6),
    text,
    font=font,
    fill=(221, 206, 164, 255),
)

out = ROOT / "severino.ico"
img.save(out, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(f"Ícone gerado: {out}")
