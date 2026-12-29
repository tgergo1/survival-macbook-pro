"""Draws the finished boards: <board>_layout.pdf with one page per layer, and the two pictures with both faces.

    python3 hardware/draw_layouts.py [board ...]          (needs KiCad 9, pymupdf and pillow; no name: all boards)

KICAD_CLI names the program where it is not simply kicad-cli."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

HW = Path(__file__).resolve().parent
CLI = os.environ.get("KICAD_CLI", "kicad-cli")
BOARDS = {                                                      # name -> (file without its ending, title)
    "dock": ("dock/dock", "Dock"),
    "usb_hub": ("boards/usb_hub/usb_hub", "USB hub"),
    "modem": ("boards/modem/modem", "Modem carrier"),
    "front_end": ("boards/front_end/front_end", "HackRF front end"),
    "flipper": ("boards/flipper/flipper", "Flipper Zero circuits"),
    "linux": ("boards/linux/linux", "Linux carrier"),
    "lora": ("boards/lora/lora", "LoRa carrier"),
    "coils": ("boards/coils/coils", "Tuning tab"),
    "coil_proxmark3": ("boards/coils/coil_proxmark3", "Proxmark3 coil"),
    "coil_flipper": ("boards/coils/coil_flipper", "Flipper Zero coil"),
}
SHEET = [["usb_hub"], ["flipper", "front_end"], ["modem", "linux"], ["lora", "coil_proxmark3"], ["coils", "coil_flipper"]]
MASK, COPPER, BARE, PASTE = (44, 73, 56), (82, 87, 64), (245, 215, 35), (180, 180, 180)
MM = 72 / 25.4


def copper(name):
    """The board's copper layers from the lid down."""
    head = (HW / f"{BOARDS[name][0]}.kicad_pcb").read_text()[:6000]
    inner = re.findall(r'"(In\d\.Cu)"', head)
    return ["F.Cu", *sorted(set(inner)), "B.Cu"]


def pages(name):
    return copper(name) + ["F.Fab", "B.Fab"]


def export(name, tmp, layers, *more):
    """One PDF with a page per layer. KiCad wants a folder and names the file after the board."""
    out = Path(tempfile.mkdtemp(dir=tmp))
    r = subprocess.run([CLI, "pcb", "export", "pdf", "--mode-multipage", "-l", ",".join(layers), *more, "-o", str(out),
                        str(HW / f"{BOARDS[name][0]}.kicad_pcb")], capture_output=True, text=True)
    made = list(out.glob("*.pdf"))
    if r.returncode or len(made) != 1:
        sys.exit(f"{name}: KiCad did not draw {layers}: {r.stdout}{r.stderr}")
    return made[0]


def frame(name, tmp):
    """Where the board is on the page, in points."""
    page = pymupdf.open(export(name, tmp, ["Edge.Cuts"], "--black-and-white"))[0]
    pix = page.get_pixmap(dpi=288, colorspace=pymupdf.csGRAY)
    x0, y0, x1, y1 = ImageOps.invert(Image.frombytes("L", (pix.width, pix.height), pix.samples)).getbbox()
    return pymupdf.Rect(x0, y0, x1, y1) / 4


def faces(name, tmp, px):
    """Both faces as pictures, px dots per mm; the lower one mirrored as it is seen from there."""
    box = frame(name, tmp)
    size = (round(box.width / MM * px), round(box.height / MM * px))

    def layer(which, *more):
        page = pymupdf.open(export(name, tmp, [which], "--black-and-white", *more))[0]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(size[0] / box.width, size[1] / box.height), clip=box, colorspace=pymupdf.csGRAY)
        return Image.frombytes("L", (pix.width, pix.height), pix.samples).resize(size)

    edge = layer("Edge.Cuts")
    solid = Image.new("L", (size[0] + 2, size[1] + 2), 255)                                     # flood from outside, then the holes
    solid.paste(edge.point(lambda v: 0 if v < 200 else 255), (1, 1))
    ImageDraw.floodfill(solid, (0, 0), 128)
    if name.startswith("coil_"):                                                               # the coils' opening
        ImageDraw.floodfill(solid, (size[0] // 2, size[1] // 2), 128)
    board = solid.crop((1, 1, size[0] + 1, size[1] + 1)).point(lambda v: 0 if v == 128 else 255)
    out = []
    for side in "FB":
        full, holed = layer(f"{side}.Cu", "--drill-shape-opt", "0"), layer(f"{side}.Cu", "--drill-shape-opt", "2")
        im = Image.new("RGB", size, MASK)
        ink = ImageOps.invert(full)
        im.paste(COPPER, mask=ink)
        im.paste(BARE, mask=ImageChops.multiply(ink, ImageOps.invert(layer(f"{side}.Mask", "--drill-shape-opt", "0"))))
        paste, screws = layer(f"{side}.Paste", "--drill-shape-opt", "0"), layer(f"{side}.Paste")    # KiCad adds the holes without copper there
        im.paste(PASTE, mask=ImageOps.invert(paste))
        im.paste("white", mask=ImageChops.subtract(paste, screws))
        im.paste("white", mask=ImageChops.subtract(holed, full))
        im.paste("white", mask=ImageOps.invert(board))
        out.append(im if side == "F" else ImageOps.mirror(im))
    return out


def dock_picture(tmp):
    a, b = faces("dock", tmp, 13.7)
    im = Image.new("RGB", (a.width + 40, 2 * a.height + 80), "white")
    im.paste(a, (20, 20))
    im.paste(b, (20, a.height + 60))
    im.save(HW / "dock/dock_layout.png")


def boards_picture(tmp):
    font = ImageFont.truetype(next(p for p in ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                                               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "Arial Bold.ttf") if Path(p).exists() or p[0] != "/"), 20)
    names = [n for row in SHEET for n in row]
    with ThreadPoolExecutor(4) as pool:
        art = dict(zip(names, pool.map(lambda n: faces(n, tmp, 10.2), names)))
    sheet, y, right = Image.new("RGB", (2600, 3000), "white"), 20, 0
    draw = ImageDraw.Draw(sheet)
    for row in SHEET:
        x = 26
        for n in row:
            a, b = art[n]
            draw.text((x, y), f"{BOARDS[n][1]}, {a.width / 10.2:.0f} x {a.height / 10.2:.0f} mm", "black", font)
            sheet.paste(a, (x, y + 28))
            sheet.paste(b, (x + a.width + 20, y + 28))
            x += 2 * a.width + 80
        right = max(right, x)
        y += 28 + max(art[n][0].height for n in row) + 40
    sheet.crop((0, 0, right - 34, y)).save(HW / "boards/boards_layout.png")


def main(names):
    with tempfile.TemporaryDirectory(dir=os.environ.get("LAYOUT_TMP")) as t:
        with ThreadPoolExecutor(4) as pool:
            made = list(pool.map(lambda n: export(n, t, pages(n), "--cl", "Edge.Cuts"), names))
        for n, pdf in zip(names, made):
            shutil.copyfile(pdf, HW / f"{BOARDS[n][0]}_layout.pdf")
        if "dock" in names:
            dock_picture(Path(t))
        if set(names) - {"dock"}:
            boards_picture(Path(t))
    print("drawn:", ", ".join(names))


if __name__ == "__main__":
    main(sys.argv[1:] or list(BOARDS))
