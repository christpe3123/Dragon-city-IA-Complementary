import io
import os
from pathlib import Path
import shutil
import unicodedata

from PIL import Image


def _normalize_text(text):
    normalized = unicodedata.normalize("NFKD", text).casefold()
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def group_ocr_words(data):
    grouped = {}
    word_count = len(data.get("text", []))
    for index in range(word_count):
        text = data["text"][index].strip()
        if not text:
            continue

        confidence = float(data["conf"][index])
        if confidence < 0:
            continue

        line_key = (
            int(data["page_num"][index]),
            int(data["block_num"][index]),
            int(data["par_num"][index]),
            int(data["line_num"][index]),
        )
        bounds = {
            "x": int(data["left"][index]),
            "y": int(data["top"][index]),
            "width": int(data["width"][index]),
            "height": int(data["height"][index]),
        }
        grouped.setdefault(line_key, []).append((text, confidence, bounds))

    lines = []
    for words in grouped.values():
        words.sort(key=lambda word: word[2]["x"])
        left = min(word[2]["x"] for word in words)
        top = min(word[2]["y"] for word in words)
        right = max(
            word[2]["x"] + word[2]["width"] for word in words
        )
        bottom = max(
            word[2]["y"] + word[2]["height"] for word in words
        )
        lines.append(
            {
                "text": " ".join(word[0] for word in words),
                "confidence": round(
                    sum(word[1] for word in words) / len(words), 1
                ),
                "bounds": {
                    "x": left,
                    "y": top,
                    "width": right - left,
                    "height": bottom - top,
                },
            }
        )
    return lines


def crop_screen_region(image_bytes, region):
    image = Image.open(io.BytesIO(image_bytes))
    left, top, width, height = region
    left = max(0, left)
    top = max(0, top)
    right = min(image.width, left + width)
    bottom = min(image.height, top + height)
    if right <= left or bottom <= top:
        raise RuntimeError("La ventana de Dragon City está fuera de la pantalla.")

    crop = image.crop((left, top, right, bottom))
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    return buffer.getvalue(), crop.width, crop.height, left, top


def _longest_active_run(counts, threshold):
    runs = []
    start = None
    for index, count in enumerate(counts):
        if count >= threshold:
            if start is None:
                start = index
        elif start is not None:
            runs.append((start, index - 1))
            start = None
    if start is not None:
        runs.append((start, len(counts) - 1))
    return max(runs, key=lambda run: run[1] - run[0]) if runs else None


def crop_game_viewport(image_bytes):
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    pixels = image.load()
    row_threshold = image.width * 0.3
    active_rows = [
        sum(1 for x in range(image.width) if max(pixels[x, y]) > 18)
        for y in range(image.height)
    ]
    row_run = _longest_active_run(active_rows, row_threshold)
    if row_run is None:
        raise RuntimeError("No se pudo identificar el área visible del juego.")

    top, bottom = row_run
    viewport_height = bottom - top + 1
    column_threshold = viewport_height * 0.2
    active_columns = [
        sum(1 for y in range(top, bottom + 1) if max(pixels[x, y]) > 18)
        for x in range(image.width)
    ]
    column_run = _longest_active_run(active_columns, column_threshold)
    if column_run is None:
        raise RuntimeError("No se pudo delimitar el área visible del juego.")

    left, right = column_run
    if right - left < 200 or bottom - top < 100:
        raise RuntimeError("El área detectada del juego es demasiado pequeña.")

    crop = image.crop((left, top, right + 1, bottom + 1))
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    return buffer.getvalue(), crop.width, crop.height, left, top


def _detect_blue_xp_badge(image_bytes, screen_width, screen_height):
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    pixels = image.load()
    left = int(screen_width * 0.44)
    right = int(screen_width * 0.56)
    top = int(screen_height * 0.22)
    bottom = int(screen_height * 0.38)
    blue_points = []
    for y in range(top, min(bottom, image.height)):
        for x in range(left, min(right, image.width)):
            red, green, blue = pixels[x, y]
            if blue >= 120 and blue > red * 1.35 and blue > green * 1.05:
                blue_points.append((x, y))

    if len(blue_points) < 100:
        return None
    center_x = round(sum(point[0] for point in blue_points) / len(blue_points))
    center_y = round(sum(point[1] for point in blue_points) / len(blue_points))
    return center_x, center_y


def recommend_local_action(lines, screen_width, screen_height, image_bytes=None):
    instruction = " ".join(
        _normalize_text(line.get("text", "")) for line in lines
    )
    if not all(
        phrase in instruction for phrase in ("haz clic", "habit", "conseguir")
    ) or "xp" not in instruction:
        return {
            "type": "wait",
            "reason": "No se reconoció la instrucción local conocida de XP.",
        }

    if image_bytes is None:
        return {
            "type": "wait",
            "reason": "No se pudo verificar visualmente el icono XP.",
        }

    target = _detect_blue_xp_badge(image_bytes, screen_width, screen_height)
    if target is None:
        x = round(screen_width * 0.504)
        y = round(screen_height * 0.317)
        target_method = "tutorial_layout"
    else:
        x, y = target
        target_method = "blue_badge"
    if not (0 <= x < screen_width and 0 <= y < screen_height):
        return {
            "type": "wait",
            "reason": "El objetivo XP quedó fuera del área detectada.",
        }

    return {
        "type": "click",
        "x": x,
        "y": y,
        "reason": (
            "El tutorial pide pulsar el icono XP del hábitat para ganar "
            f"experiencia (detección: {target_method})."
        ),
        "resource_cost": {
            "resource": "none",
            "amount": 0,
            "confidence": "high",
            "evidence": "La instrucción visible pide recoger XP; el icono XP está identificado.",
        },
    }


def _configure_tesseract(pytesseract):
    configured_path = os.environ.get("TESSERACT_CMD")
    if configured_path:
        pytesseract.pytesseract.tesseract_cmd = configured_path
        return

    executable = shutil.which("tesseract")
    if executable:
        pytesseract.pytesseract.tesseract_cmd = executable
        return

    common_paths = (
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    )
    for path in common_paths:
        if path.is_file():
            pytesseract.pytesseract.tesseract_cmd = str(path)
            return


def recognize_text(image_bytes):
    try:
        import pytesseract
    except ImportError as error:
        raise RuntimeError(
            "Falta pytesseract. Ejecuta iniciar_local.bat para instalar "
            "las dependencias de Python."
        ) from error

    _configure_tesseract(pytesseract)
    image = Image.open(io.BytesIO(image_bytes))
    try:
        languages = set(pytesseract.get_languages(config=""))
        missing_languages = {"eng", "spa"} - languages
        if missing_languages:
            missing = ", ".join(sorted(missing_languages))
            raise RuntimeError(
                "A Tesseract le faltan los datos de idioma: "
                f"{missing}. Instala esos idiomas junto con Tesseract."
            )
        data = pytesseract.image_to_data(
            image,
            lang="spa+eng",
            config="--psm 11",
            output_type=pytesseract.Output.DICT,
        )
    except pytesseract.TesseractNotFoundError as error:
        raise RuntimeError(
            "No se encontró Tesseract OCR. Instálalo desde "
            "https://github.com/UB-Mannheim/tesseract/wiki y selecciona "
            "los datos de idioma inglés y español."
        ) from error
    except pytesseract.TesseractError as error:
        raise RuntimeError(f"Tesseract no pudo leer la captura: {error}") from error

    return group_ocr_words(data)
