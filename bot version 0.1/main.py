import argparse
import base64
import io
import json
import math
import os
import random
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import config
from pygetwindow import PyGetWindowException

from local_vision import (
    crop_game_viewport,
    crop_screen_region,
    recommend_local_action,
    recognize_text,
)

API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = os.environ.get("DRAGON_CITY_MODEL", "gemini-helium")
RESOURCE_BUDGETS = {"gems": 5, "gold": 100, "food": 10}
RECOMMENDATION_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["wait", "click"]},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
            },
            "required": ["type"],
        },
        "reason": {"type": "string"},
        "resource_cost": {
            "type": "object",
            "properties": {
                "resource": {
                    "type": "string",
                    "enum": ["none", "gems", "gold", "food", "unknown"],
                },
                "amount": {"type": "integer"},
                "confidence": {
                    "type": "string",
                    "enum": ["high", "medium", "low"],
                },
                "evidence": {"type": "string"},
            },
            "required": ["resource", "amount", "confidence", "evidence"],
        },
    },
    "required": ["action", "reason", "resource_cost"],
}


def validate_recommendation(data, screen_width, screen_height):
    """Validate the API's proposed action without executing it."""
    if not isinstance(data, dict):
        raise ValueError("La respuesta de la API debe ser un objeto JSON.")

    action = data.get("action")
    if not isinstance(action, dict):
        raise ValueError("Falta el objeto 'action'.")

    action_type = action.get("type")
    if action_type == "wait":
        return {"type": "wait"}, {
            "valid_action": True,
            "coordinates_in_screen": True,
        }
    if action_type != "click":
        raise ValueError("La acción debe ser 'wait' o 'click'.")

    x, y = action.get("x"), action.get("y")
    if type(x) is not int or type(y) is not int:
        raise ValueError("Las coordenadas del clic deben ser números enteros.")

    in_screen = 0 <= x < screen_width and 0 <= y < screen_height
    checks = {
        "valid_action": True,
        "coordinates_in_screen": in_screen,
    }
    if not in_screen:
        raise ValueError("El clic recomendado está fuera de la pantalla.")
    return {"type": "click", "x": x, "y": y}, checks


def build_gemini_payload(image_bytes, width, height, remaining_budgets=None):
    image = base64.b64encode(image_bytes).decode("ascii")
    if remaining_budgets is None:
        remaining_budgets = RESOURCE_BUDGETS
    budget_text = ", ".join(
        f"{resource}: {amount}" for resource, amount in remaining_budgets.items()
    )
    prompt = (
        "Observa esta captura de Dragon City. Si el juego no se reconoce "
        "claramente, responde wait. Objetivo de esta prueba: avanzar "
        "el tutorial de Deus y conseguir los primeros 10 dragones básicos. "
        "Sigue este orden solo cuando la pantalla confirme el paso: reclama "
        "el huevo de Tierra en la Nidadera y colócalo; compra y coloca un "
        "Hábitat de Tierra; aloja allí al dragón; construye una Granja, elige "
        "Campanillas si aparece ese cultivo con su costo visible y cosecha "
        "cuando esté listo; alimenta al dragón hasta nivel 4 únicamente con "
        "el costo de comida visible; después consigue y aloja un Dragón de "
        "Fuego, súbelo a nivel 4 y usa la Montaña de Cría con Tierra y Fuego. "
        "No supongas el resultado del cruce ni que un huevo ya está listo: "
        "verifica cada estado en pantalla. "
        "Sigue las flechas del tutorial; si señalan un hábitat para obtener XP, pulsa ese "
        "hábitat. Recoge el oro visible de los hábitats aunque no estén llenos; "
        "el oro recogido es ingreso, no gasto, así que resource_cost debe ser "
        "none y amount 0. Si hay un huevo eclosionado, reclama o coloca el dragón "
        "en un hábitat disponible. Abre el nido para revisar dragones y huevos; "
        "alimenta un dragón solo si el costo exacto de comida está visible y "
        "dentro del presupuesto restante. Prioriza estas acciones y las de criar, "
        "incubar, eclosionar o reclamar recompensas. No afirmes que se obtuvo un "
        "dragón ni inventes botones, precios o coordenadas si no se ven claramente. "
        "Si aparece el modo de colocar un hábitat ya seleccionado, confirma con "
        "el botón verde solo cuando el hábitat esté visible en una casilla válida; "
        "ese clic completa la compra ya contabilizada y no debe volver a contar "
        "el mismo costo. Si no es claro, responde wait. "
        "No gastes gemas en aceleraciones opcionales, especialmente después "
        "del tutorial obligatorio. Tras el tutorial, prioriza hábitats y "
        "dragones básicos de Agua, Planta, Eléctrico, Hielo y Metal; despeja "
        "solo obstáculos pequeños si el costo exacto en oro es visible y está "
        "dentro del presupuesto. Reclama Televisión Dragón solo si la "
        "recompensa es gratuita y está disponible. "
        "Piensa con cuidado, pero no incluyas razonamiento interno; da una "
        "justificación breve basada en lo visible. Recomienda como máximo un "
        "clic o wait. Para cada clic indica el recurso y el costo exacto visible. "
        "Marca confianza alta solo cuando el botón, recurso y precio sean legibles. "
        "Si el costo es ilegible, incierto, usa dinero real o excede el presupuesto, "
        "recomienda wait. Usa gemas solo si el gasto visible es necesario y "
        "directamente útil para obtener un dragón básico, y no hay una alternativa "
        "gratuita claramente disponible. Presupuesto restante de esta ejecución: "
        f"{budget_text}. Devuelve JSON con action, reason y resource_cost "
        "(resource: none/gems/gold/food/unknown; amount: entero; confidence: "
        "high/medium/low; evidence: texto breve). Para un clic gratuito usa "
        "resource none y amount 0. La imagen mide "
        f"{width}x{height} píxeles. No uses teclado."
    )
    return {
        "model": MODEL,
        "input": [
            {"type": "text", "text": prompt},
            {
                "type": "image",
                "data": image,
                "mime_type": "image/png",
            },
        ],
        "generation_config": {
            "temperature": 0,
            "thinking_level": "medium",
            "max_output_tokens": 2048,
        },
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": RECOMMENDATION_SCHEMA,
        },
        "store": False,
    }


def extract_gemini_text(result):
    if isinstance(result, dict):
        interaction = result.get("interaction")
        if isinstance(interaction, dict):
            return extract_gemini_text(interaction)

        output_text = result.get("output_text")
        if isinstance(output_text, str) and output_text:
            return output_text

        steps = result.get("steps")
        if isinstance(steps, list):
            text_parts = []
            for step in steps:
                if not isinstance(step, dict) or step.get("type") != "model_output":
                    continue
                content = step.get("content")
                if not isinstance(content, list):
                    continue
                text_parts.extend(
                    part["text"]
                    for part in content
                    if isinstance(part, dict)
                    and part.get("type") == "text"
                    and isinstance(part.get("text"), str)
                )
            if text_parts:
                return "".join(text_parts)
        status = result.get("status")
        fields = ", ".join(sorted(result))
        raise RuntimeError(
            "La API de Gemini no devolvió texto de respuesta "
            f"(estado: {status or 'desconocido'}; campos: {fields or 'ninguno'})."
        )
    raise RuntimeError("La respuesta de Gemini tiene un formato inesperado.")


def authorize_click(resource_cost, spent):
    if not isinstance(resource_cost, dict):
        return False, "Gemini no indicó el costo del clic."

    resource = resource_cost.get("resource")
    amount = resource_cost.get("amount")
    confidence = resource_cost.get("confidence")
    evidence = resource_cost.get("evidence")
    if confidence != "high":
        return False, "El costo no se identificó con confianza alta."
    if not isinstance(evidence, str) or not evidence.strip():
        return False, "No hay evidencia visible que confirme el costo."
    if type(amount) is not int or amount < 0:
        return False, "El costo informado no es válido."
    if resource == "none":
        if amount != 0:
            return False, "El clic está marcado como gratuito, pero tiene costo."
        return True, ""
    if (
        not isinstance(resource, str)
        or resource not in RESOURCE_BUDGETS
        or amount == 0
    ):
        return False, "El recurso o el costo del clic no está claro."
    if spent[resource] + amount > RESOURCE_BUDGETS[resource]:
        return False, f"El clic excedería el límite de {resource}."
    return True, ""


def exceeds_resource_budget(resource_cost, spent):
    if not isinstance(resource_cost, dict):
        return False
    resource = resource_cost.get("resource")
    amount = resource_cost.get("amount")
    return (
        isinstance(resource, str)
        and resource in RESOURCE_BUDGETS
        and resource_cost.get("confidence") == "high"
        and type(amount) is int
        and amount > 0
        and spent[resource] + amount > RESOURCE_BUDGETS[resource]
    )


def request_recommendation(
    image_bytes, width, height, api_key, remaining_budgets=None
):
    payload = build_gemini_payload(
        image_bytes, width, height, remaining_budgets
    )
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "x-goog-api-key": api_key,
            "Api-Revision": "2026-05-20",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"La API de Gemini respondió HTTP {error.code}: {details}"
            ) from error
        except (TimeoutError, socket.timeout) as error:
            if attempt == 0:
                time.sleep(2)
                continue
            raise RuntimeError(
                "Gemini agotó el tiempo de espera tras un reintento. "
                "No se repitió ningún clic; revisa el juego antes de reiniciar."
            ) from error
        except urllib.error.URLError as error:
            raise RuntimeError(
                f"No se pudo conectar con la API: {error.reason}"
            ) from error

    try:
        return json.loads(extract_gemini_text(result))
    except json.JSONDecodeError as error:
        raise RuntimeError("Gemini no devolvió el JSON esperado.") from error


def load_pyautogui():
    try:
        import pyautogui
    except ImportError as error:
        raise RuntimeError(
            "Falta pyautogui. Instálalo con: python -m pip install -r requirements.txt"
        ) from error
    return pyautogui


def load_template_dependencies():
    try:
        import cv2
        import numpy
    except ImportError as error:
        raise RuntimeError(
            "Faltan OpenCV o NumPy. Ejecuta iniciar_bot.bat para instalar "
            "las dependencias."
        ) from error
    return cv2, numpy


def capture_screen_bgr(pyautogui_module=None, cv2_module=None, numpy_module=None):
    if pyautogui_module is None:
        pyautogui_module = load_pyautogui()
    if cv2_module is None or numpy_module is None:
        loaded_cv2, loaded_numpy = load_template_dependencies()
        cv2_module = cv2_module or loaded_cv2
        numpy_module = numpy_module or loaded_numpy

    screenshot = pyautogui_module.screenshot()
    pixels = numpy_module.asarray(screenshot)
    if pixels.ndim != 3 or pixels.shape[2] not in (3, 4):
        raise RuntimeError("La captura no tiene un formato RGB compatible.")
    conversion = (
        cv2_module.COLOR_RGBA2BGR
        if pixels.shape[2] == 4
        else cv2_module.COLOR_RGB2BGR
    )
    return cv2_module.cvtColor(pixels, conversion)


_MISSING_TEMPLATE_WARNINGS = set()


def buscar_y_click(
    ruta_imagen,
    confianza,
    pantalla_bgr=None,
    pyautogui_module=None,
    cv2_module=None,
):
    if not 0 <= confianza <= 1:
        raise ValueError("La confianza debe estar entre 0 y 1.")

    template_path = Path(ruta_imagen)
    if not template_path.is_file():
        if template_path not in _MISSING_TEMPLATE_WARNINGS:
            print(f"[AVISO] No existe la plantilla: {template_path}")
            _MISSING_TEMPLATE_WARNINGS.add(template_path)
        return False
    _MISSING_TEMPLATE_WARNINGS.discard(template_path)

    if pyautogui_module is None:
        pyautogui_module = load_pyautogui()
    active_window = pyautogui_module.getActiveWindow()
    if (
        active_window is None
        or active_window.title.strip().casefold() != "dragon city"
    ):
        return False

    if cv2_module is None:
        cv2_module, _ = load_template_dependencies()
    if pantalla_bgr is None:
        pantalla_bgr = capture_screen_bgr(
            pyautogui_module, cv2_module=cv2_module
        )

    template = cv2_module.imread(str(template_path), cv2_module.IMREAD_COLOR)
    if template is None:
        print(f"[AVISO] No se pudo leer la plantilla: {template_path}")
        return False
    if template.std() < 2:
        print(f"[AVISO] La plantilla no tiene suficientes detalles: {template_path}")
        return False
    if pantalla_bgr.ndim != 3 or pantalla_bgr.shape[2] != 3:
        print("[AVISO] La captura BGR no tiene tres canales.")
        return False

    screen_height, screen_width = pantalla_bgr.shape[:2]
    window_left = max(0, int(active_window.left))
    window_top = max(0, int(active_window.top))
    window_right = min(
        screen_width, int(active_window.left + active_window.width)
    )
    window_bottom = min(
        screen_height, int(active_window.top + active_window.height)
    )
    if window_right <= window_left or window_bottom <= window_top:
        print("[AVISO] La ventana Dragon City está fuera de la captura.")
        return False

    game_region = pantalla_bgr[
        window_top:window_bottom, window_left:window_right
    ]
    template_height, template_width = template.shape[:2]
    if (
        template_height > game_region.shape[0]
        or template_width > game_region.shape[1]
    ):
        print(f"[AVISO] La plantilla es mayor que la pantalla: {template_path}")
        return False

    try:
        matches = cv2_module.matchTemplate(
            game_region, template, cv2_module.TM_CCOEFF_NORMED
        )
    except cv2_module.error as error:
        print(f"[ERROR] No se pudo comparar {template_path}: {error}")
        return False

    _, score, _, top_left = cv2_module.minMaxLoc(matches)
    if not math.isfinite(score) or score < confianza:
        return False

    offset_x = random.randint(
        -config.CLICK_OFFSET_PIXELS, config.CLICK_OFFSET_PIXELS
    )
    offset_y = random.randint(
        -config.CLICK_OFFSET_PIXELS, config.CLICK_OFFSET_PIXELS
    )
    x = window_left + top_left[0] + template_width // 2 + offset_x
    y = window_top + top_left[1] + template_height // 2 + offset_y
    x = max(0, min(screen_width - 1, x))
    y = max(0, min(screen_height - 1, y))

    print(
        f"[ACCION] {template_path.name}: coincidencia {score:.3f}; "
        f"clic en ({x}, {y})."
    )
    pyautogui_module.click(x, y)
    time.sleep(random.uniform(*config.CLICK_DELAY_RANGE))
    return True


def run_template_cycle(pyautogui_module, cv2_module, numpy_module):
    screenshot_bgr = capture_screen_bgr(
        pyautogui_module, cv2_module, numpy_module
    )
    for action_name in config.PRIORITY_ORDER:
        template_path = config.ASSET_PATHS[action_name]
        if buscar_y_click(
            template_path,
            config.CONFIDENCE_THRESHOLD,
            screenshot_bgr,
            pyautogui_module,
            cv2_module,
        ):
            return action_name
    return None


def run_template_bot():
    pyautogui = load_pyautogui()
    cv2_module, numpy_module = load_template_dependencies()
    pyautogui.FAILSAFE = True
    print(
        "Bot local por plantillas: sin IA, OCR ni lectura de memoria. "
        "Dragon City debe estar al frente."
    )
    print(
        "Mueve el mouse a la esquina superior izquierda o presiona Ctrl+C "
        "para detener."
    )
    time.sleep(config.STARTUP_DELAY_SECONDS)

    warned_inactive = False
    try:
        while True:
            cursor_x, cursor_y = pyautogui.position()
            if cursor_x <= 0 and cursor_y <= 0:
                print("[PARADA] Mouse en la esquina superior izquierda.")
                return 0

            active_window = pyautogui.getActiveWindow()
            if (
                active_window is None
                or active_window.title.strip().casefold() != "dragon city"
            ):
                if not warned_inactive:
                    print(
                        "[ESPERA] Dragon City no está al frente; no se harán "
                        "clics. Usa Alt+Tab para volver al juego."
                    )
                    warned_inactive = True
                time.sleep(config.LOOP_DELAY_SECONDS)
                continue
            warned_inactive = False

            action = run_template_cycle(pyautogui, cv2_module, numpy_module)
            if action is None:
                time.sleep(config.LOOP_DELAY_SECONDS)
    except pyautogui.FailSafeException:
        print("[PARADA] PyAutoGUI activó su parada de emergencia.")
        return 0
    except KeyboardInterrupt:
        print("\n[PARADA] Bot detenido con Ctrl+C.")
        return 0


def focus_dragon_city_window(pyautogui):
    game_windows = [
        window
        for window in pyautogui.getAllWindows()
        if window.title.strip().casefold() == "dragon city"
    ]
    if not game_windows:
        return (
            "",
            None,
            "No se encontró una ventana titulada exactamente Dragon City.",
        )

    game_window = game_windows[0]
    active_window = pyautogui.getActiveWindow()
    if (
        active_window is not None
        and active_window.title.strip().casefold() == "dragon city"
    ):
        return active_window.title, game_window, ""

    if game_window.isMinimized:
        game_window.restore()
    try:
        game_window.activate()
    except PyGetWindowException:
        return (
            game_window.title,
            game_window,
            "Windows no permitió enfocar el juego. Usa Alt+Tab para poner "
            "Dragon City al frente durante la cuenta regresiva.",
        )
    time.sleep(0.5)

    active_window = pyautogui.getActiveWindow()
    if (
        active_window is None
        or active_window.title.strip().casefold() != "dragon city"
    ):
        return (
            game_window.title,
            game_window,
            "No se pudo poner la ventana Dragon City al frente. Usa Alt+Tab "
            "durante la cuenta regresiva.",
        )
    return active_window.title, game_window, ""


def capture_screen(pyautogui=None):
    if pyautogui is None:
        pyautogui = load_pyautogui()
    try:
        screenshot = pyautogui.screenshot()
    except pyautogui.PyAutoGUIException as error:
        raise RuntimeError(
            "No se pudo capturar la pantalla. Ejecuta iniciar_bot.bat para "
            f"reinstalar las dependencias. Detalle: {error}"
        ) from error
    buffer = io.BytesIO()
    screenshot.save(buffer, format="PNG")
    return buffer.getvalue(), screenshot.width, screenshot.height, pyautogui


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Automatiza Dragon City con plantillas locales o solicita una "
            "recomendación visual."
        )
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="permite hacer los clics recomendados; sin esto solo informa",
    )
    parser.add_argument(
        "--local-ocr",
        action="store_true",
        help="lee texto de la pantalla localmente sin usar Gemini ni hacer clics",
    )
    parser.add_argument(
        "--local-play",
        action="store_true",
        help="ejecuta solo acciones locales conocidas y verificadas por OCR",
    )
    parser.add_argument(
        "--template-bot",
        action="store_true",
        help="automatiza acciones con plantillas OpenCV, sin IA ni OCR",
    )
    parser.add_argument(
        "--steps", type=int, default=1, help="máximo de capturas/recomendaciones"
    )
    parser.add_argument(
        "--interval", type=float, default=3, help="segundos entre pasos"
    )
    args = parser.parse_args()
    if args.steps < 1:
        parser.error("--steps debe ser al menos 1.")
    if args.interval < 0:
        parser.error("--interval no puede ser negativo.")
    if args.local_ocr and args.local_play:
        parser.error("--local-ocr y --local-play no se pueden usar juntos.")
    if args.template_bot and (args.local_ocr or args.local_play or args.execute):
        parser.error("--template-bot no se combina con los otros modos.")
    if (args.local_ocr or args.local_play) and args.execute:
        parser.error("--local-ocr no admite --execute; este modo nunca hace clics.")

    if args.template_bot:
        return run_template_bot()

    if args.local_ocr or args.local_play:
        if args.local_play:
            print(
                "Modo local: solo hará clic en acciones conocidas y verificadas.",
                flush=True,
            )
        else:
            print(
                "Modo local OCR: no se enviarán capturas a internet ni se harán clics.",
                flush=True,
            )
        print(
            (
                "Buscaré Dragon City; si no queda al frente, usa Alt+Tab. "
                "Restaura el juego y déjalo visible; captura en 5 segundos."
                if args.local_play
                else "Cambia a Dragon City; la captura comenzará en 5 segundos."
            ),
            flush=True,
        )
        time.sleep(5)
        for step in range(args.steps):
            pyautogui = load_pyautogui()
            if args.local_play:
                window_title, game_window, focus_error = (
                    focus_dragon_city_window(pyautogui)
                )
            else:
                window_title, game_window, focus_error = "", None, ""
            image, width, height, _ = capture_screen(pyautogui)
            screen_offset_x = 0
            screen_offset_y = 0
            if args.local_play and game_window is not None and not focus_error:
                (
                    image,
                    width,
                    height,
                    window_offset_x,
                    window_offset_y,
                ) = crop_screen_region(
                    image,
                    (
                        game_window.left,
                        game_window.top,
                        game_window.width,
                        game_window.height,
                    ),
                )
                (
                    image,
                    width,
                    height,
                    viewport_offset_x,
                    viewport_offset_y,
                ) = crop_game_viewport(image)
                screen_offset_x = window_offset_x + viewport_offset_x
                screen_offset_y = window_offset_y + viewport_offset_y
            lines = recognize_text(image)
            if args.local_ocr:
                report = {
                    "step": step + 1,
                    "mode": "local_ocr",
                    "screen": {"width": width, "height": height},
                    "clicks_enabled": False,
                    "recognized_text": lines,
                }
            else:
                if focus_error:
                    action = {
                        "type": "wait",
                        "reason": focus_error,
                    }
                else:
                    action = recommend_local_action(
                        lines, width, height, image
                    )

                click_executed = False
                if action["type"] == "click":
                    click_x = action["x"] + screen_offset_x
                    click_y = action["y"] + screen_offset_y
                    pyautogui.click(click_x, click_y)
                    click_executed = True
                else:
                    click_x = None
                    click_y = None
                report = {
                    "step": step + 1,
                    "mode": "local_play",
                    "window_title": window_title,
                    "game_viewport": {
                        "width": width,
                        "height": height,
                        "origin": {
                            "x": screen_offset_x,
                            "y": screen_offset_y,
                        },
                    },
                    "action": action,
                    "click_executed": click_executed,
                    "click_coordinates_screen": (
                        {"x": click_x, "y": click_y}
                        if click_executed
                        else None
                    ),
                    "recognized_text": lines,
                }
                print(json.dumps(report, ensure_ascii=False))
                break

            print(json.dumps(report, ensure_ascii=False))
            if step + 1 < args.steps:
                time.sleep(args.interval)
        return 0

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Configura GEMINI_API_KEY antes de iniciar.", file=sys.stderr)
        return 2

    print(
        "Cambia a Dragon City; la captura comenzará en 5 segundos.",
        flush=True,
    )
    time.sleep(5)

    spent = {resource: 0 for resource in RESOURCE_BUDGETS}
    for step in range(args.steps):
        image, width, height, pyautogui = capture_screen()
        remaining_budgets = {
            resource: limit - spent[resource]
            for resource, limit in RESOURCE_BUDGETS.items()
        }
        recommendation = request_recommendation(
            image, width, height, api_key, remaining_budgets
        )
        action, checks = validate_recommendation(recommendation, width, height)
        checks["execution_enabled"] = args.execute
        checks["click_executed"] = False
        report = {
            "step": step + 1,
            "action": action,
            "reason": recommendation.get("reason", ""),
            "resource_cost": recommendation.get("resource_cost"),
            "resource_spent": dict(spent),
            "checks": checks,
        }
        stop_automatic_run = False

        if args.execute and action["type"] == "click":
            allowed, blocked_reason = authorize_click(
                recommendation.get("resource_cost"), spent
            )
            if allowed:
                pyautogui.click(action["x"], action["y"])
                checks["click_executed"] = True
                cost = recommendation["resource_cost"]
                if cost["resource"] != "none":
                    spent[cost["resource"]] += cost["amount"]
            else:
                report["execution_note"] = (
                    f"No se hizo clic: {blocked_reason}"
                )
                stop_automatic_run = True
        elif (
            args.execute
            and action["type"] == "wait"
            and exceeds_resource_budget(
                recommendation.get("resource_cost"), spent
            )
        ):
            report["execution_note"] = (
                "La prueba se detiene porque el siguiente paso excede el "
                "presupuesto configurado."
            )
            stop_automatic_run = True
        report["resource_spent"] = dict(spent)
        print(json.dumps(report, ensure_ascii=False))
        if stop_automatic_run:
            break
        if step + 1 < args.steps:
            time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1)
