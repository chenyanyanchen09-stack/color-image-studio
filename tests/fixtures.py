"""生成可重复的测试图，所有图像都在本次测试的临时目录中。"""
from PIL import Image, ImageDraw


def generate(folder):
    card = Image.new("RGB", (800, 400))
    draw = ImageDraw.Draw(card)
    colors = ["red", "lime", "blue", "cyan", "magenta", "yellow", "black", "white"]
    for index, color in enumerate(colors):
        x = index % 4 * 200
        y = index // 4 * 200
        draw.rectangle((x, y, x + 199, y + 199), fill=color)
    card.save(folder / "色卡.png")
    card.resize((1456, 816)).save(folder / "宽幅色块.png")

    hue = Image.new("HSV", (768, 256))
    for x in range(hue.width):
        hue.paste((x // 3, 255, 255), (x, 0, x + 1, hue.height))
    hue.convert("RGB").save(folder / "色相渐变.bmp")

    gradient = Image.new("RGB", (256, 256))
    gradient.putdata([(x, y, 255 - x) for y in range(256) for x in range(256)])
    gradient.save(folder / "渐变.png")
    gradient.resize((2400, 1600)).save(folder / "彩色渐变.jpg", quality=95)
