from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = PROJECT_DIR / "assets"

CONFIDENCE_THRESHOLD = 0.85
CLICK_OFFSET_PIXELS = 3
CLICK_DELAY_RANGE = (0.5, 1.2)
STARTUP_DELAY_SECONDS = 5
LOOP_DELAY_SECONDS = 0.7

ASSET_PATHS = {
    "popup_close": ASSETS_DIR / "btn_cerrar_x.png",
    "collect_gold": ASSETS_DIR / "recolectar_oro.png",
    "collect_food": ASSETS_DIR / "recolectar_comida.png",
    "regrow": ASSETS_DIR / "btn_recultivar.png",
}

PRIORITY_ORDER = (
    "popup_close",
    "collect_gold",
    "collect_food",
    "regrow",
)
