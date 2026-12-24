from functools import lru_cache
import hashlib
import math
import os
from pathlib import Path
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps


FORMATS = {"JPEG", "PNG", "WEBP", "BMP", "HEIF"}
PALETTE = {"흰색": "#ffffff", "노랑": "#facc15", "민트": "#86efac",
           "하늘": "#93c5fd", "분홍": "#fda4af", "검정": "#141820"}


def open_photo(path):
    if path.suffix.lower() in {".heic", ".heif"}:
        from pillow_heif import register_heif_opener

        register_heif_opener(thumbnails=False)
    with Image.open(path) as source:
        if source.format not in FORMATS:
            raise ValueError("지원 형식은 JPG, JFIF, PNG, WebP, BMP, HEIC/HEIF입니다.")
        photo = ImageOps.exif_transpose(source).convert("RGBA")
    photo.info.clear()
    photo_id = hashlib.sha256(f"{photo.width}x{photo.height}:".encode())
    photo_id.update(photo.tobytes())
    return photo, photo_id.hexdigest()


@lru_cache(maxsize=160)
def font(size):
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    choices = (
        windows / "malgunbd.ttf", windows / "malgun.ttf",
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    )
    for candidate in choices:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default(size=size)


def bounds(text, size):
    padding = max(3, round(size * 0.20))
    x0, y0, x1, y1 = font(size).getbbox(text)
    return x1 - x0 + padding * 2, y1 - y0 + padding * 2


def clamp_position(position, dimensions, image_size):
    return tuple(max(0, min(round(value), edge - length))
                 for value, edge, length in zip(position, image_size, dimensions))


def intersection(first, second):
    return max(0, min(first[2], second[2]) - max(first[0], second[0])) * max(
        0, min(first[3], second[3]) - max(first[1], second[1]))


def rectangle(position, dimensions):
    x, y = position
    w, h = dimensions
    return x, y, x + w, y + h


def stamp_rect(stamp, image_size):
    if not stamp:
        return None
    width, height = image_size
    size = max(12, round(min(width, height) * 0.027))
    w, h = bounds(stamp.text, size)
    while w > width and size > 5:
        size -= 1
        w, h = bounds(stamp.text, size)
    margin = max(4, round(min(width, height) * 0.026))
    x = {"왼쪽": margin, "가운데": (width - w) // 2, "오른쪽": width - w - margin}[stamp.alignment]
    return rectangle(clamp_position((x, height - h - margin), (w, h), image_size), (w, h)), size


def label_text(label, editing=False):
    return f"제안 · {label.name}" if editing and label.name and not label.confirmed else label.display_name


def label_metrics(label, image_size, default_size, *, editing=False):
    requested = label.size or default_size
    low, high = 1, requested
    while low < high:
        middle = (low + high + 1) // 2
        dimensions = bounds(label_text(label, editing), middle)
        if all(length <= edge for length, edge in zip(dimensions, image_size)):
            low = middle
        else:
            high = middle - 1
    return low, bounds(label_text(label, editing), low)


def label_rect(label, image_size, default_size, *, editing=False):
    _, dimensions = label_metrics(label, image_size, default_size, editing=editing)
    position = clamp_position(label.position or label.anchor, dimensions, image_size)
    return rectangle(position, dimensions)


def place_label(label, labels, image_size, size, stamp, *, placed=None):
    _, (width, height) = label_metrics(label, image_size, size)
    ax, ay = label.anchor
    left, top, right, bottom = label.face_box or (ax, ay, ax, ay)
    gap = max(5, size // 3)
    candidates = []
    for steps in range(5):
        extra = steps * (height + gap)
        for horizontal in (0, -width // 2, width // 2):
            candidates.extend([
                (ax - width / 2 + horizontal, bottom + gap + extra),
                (ax - width / 2 + horizontal, top - height - gap - extra),
            ])
        candidates.extend([(right + gap + extra, ay - height / 2),
                           (left - width - gap - extra, ay - height / 2)])
    occupied = [label_rect(other, image_size, size) for other in (labels if placed is None else placed)
                if other is not label and not other.excluded and other.position is not None]
    faces = [other.face_box for other in labels if other.face_box]
    watermark = stamp_rect(stamp, image_size)
    if watermark:
        occupied.append(watermark[0])

    def cost(point):
        box = rectangle(point, (width, height))
        overlap = sum(intersection(box, other) for other in occupied)
        covered = sum(intersection(box, face) for face in faces)
        distance = math.hypot(point[0] + width / 2 - ax, point[1] + height / 2 - ay)
        return (covered, overlap, distance)

    label.position = min(
        (clamp_position(point, (width, height), image_size) for point in candidates), key=cost
    )



def reflow_labels(labels, image_size, size, stamp):
    visible = [label for label in labels if label.name and not label.excluded]
    placed = [label for label in visible if label.pinned]
    for label in visible:
        if not label.pinned:
            place_label(label, labels, image_size, size, stamp, placed=placed)
            placed.append(label)


def layout_conflicts(labels, image_size, size, stamp, *, output_only=False):
    names = [(label, label_rect(label, image_size, size, editing=not output_only)) for label in labels
             if label.printable or (not output_only and label.name and not label.excluded)]
    faces = [label.face_box for label in labels if label.face_box]
    conflicts = []
    for index, (_, rect) in enumerate(names):
        conflicts.extend(overlap_region(rect, other) for _, other in names[index + 1:]
                         if intersection(rect, other))
        conflicts.extend(overlap_region(rect, face) for face in faces if intersection(rect, face))
    watermark = stamp_rect(stamp, image_size)
    if watermark:
        rect = watermark[0]
        conflicts.extend(overlap_region(rect, area)
                         for area in (*faces, *(area for _, area in names)) if intersection(rect, area))
    return conflicts


def overlap_region(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def chip_fill(color):
    red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return (246, 249, 252, 220) if luminance < 110 else (15, 24, 30, 200)


def connector_segment(label, rect):
    ax, ay = label.anchor
    x0, y0, x1, y1 = rect
    edge = (max(x0, min(ax, x1)), max(y0, min(ay, y1)))
    if edge == label.anchor:
        return None
    if label.face_box is None:
        return label.anchor, edge

    left, top, right, bottom = label.face_box
    if left <= edge[0] <= right and top <= edge[1] <= bottom:
        return None
    dx, dy = edge[0] - ax, edge[1] - ay
    horizontal = ((right if dx > 0 else left) - ax) / dx if dx else math.inf
    vertical = ((bottom if dy > 0 else top) - ay) / dy if dy else math.inf
    t = min(horizontal, vertical)
    return (ax + t * dx, ay + t * dy), edge

def draw_overlays(base, labels, image_size, size, color, stamp=None, *,
                  lines=False, editing=False, active=None, scale=1, offset=(0, 0)):
    draw = ImageDraw.Draw(base, "RGBA")
    stroke_width = max(1, round(min(image_size) * 0.0018 * scale))

    def point(x, y):
        return round(x * scale + offset[0]), round(y * scale + offset[1])

    def box(rect):
        return (*point(*rect[:2]), *point(*rect[2:]))

    def dashed(start, end):
        dx, dy = end[0] - start[0], end[1] - start[1]
        distance = math.hypot(dx, dy)
        dash = max(3, stroke_width * 3)
        for along in range(0, math.ceil(distance), dash * 2):
            a, b = along / distance, min(1, (along + dash) / distance)
            segment = [(start[0] + dx * t, start[1] + dy * t) for t in (a, b)]
            draw.line(segment, fill=(12, 19, 26, 150), width=stroke_width + 2)
            draw.line(segment, fill=(244, 251, 250, 200), width=stroke_width)

    def text(content, rect, source_size, fill, chip=True):
        x0, y0, x1, y1 = box(rect)
        font_size = max(1, round(source_size * scale))
        padding = round(max(3, round(source_size * 0.2)) * scale)
        current_font = font(font_size)
        tx, ty, _, _ = current_font.getbbox(content)
        if chip:
            draw.rounded_rectangle((x0, y0, x1, y1), radius=max(1, padding),
                                   fill=chip_fill(fill))
        draw.text((x0 + padding - tx, y0 + padding - ty), content, font=current_font, fill=fill,
                  stroke_width=0 if chip else max(1, round(font_size / 18)),
                  stroke_fill=(12, 18, 22, 210))

    visible = [(label, label_rect(label, image_size, size, editing=editing))
               for label in labels if not label.excluded and (editing or label.printable)]
    if lines:
        for label, rect in visible:
            segment = connector_segment(label, rect)
            if segment:
                start, end = segment
                dashed(point(*start), point(*end))
    if editing and active and active.face_box and not active.excluded:
        draw.rectangle(box(active.face_box), outline=(45, 232, 198, 205), width=stroke_width + 1)
    for label, rect in visible:
        font_size, _ = label_metrics(label, image_size, size, editing=editing)
        text(label_text(label, editing), rect, font_size,
             (label.color or color) if label.name else "#ffdd83")
        if editing and label is active:
            draw.rounded_rectangle(box(rect), radius=max(2, stroke_width * 2),
                                   outline=(55, 242, 210, 255), width=stroke_width + 1)
    watermark = stamp_rect(stamp, image_size)
    if watermark:
        text(stamp.text, watermark[0], watermark[1], "#ffffff", chip=False)


def compose_photo(photo, labels, size, color, stamp, include_lines):
    render = Image.new("RGB", photo.size, (255, 255, 255))
    render.paste(photo, mask=photo.getchannel("A"))
    draw_overlays(render, labels, photo.size, size, color, stamp, lines=include_lines)
    return render


def export_photo(path, photo, labels, size, color, stamp, include_lines):
    render = compose_photo(photo, labels, size, color, stamp, include_lines)
    encoding = "PNG" if path.suffix.lower() == ".png" else "JPEG"
    handle, temporary = tempfile.mkstemp(suffix=path.suffix, dir=path.parent)
    os.close(handle)
    try:
        options = {"quality": 95, "subsampling": 0} if encoding == "JPEG" else {}
        render.save(temporary, encoding, **options)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
