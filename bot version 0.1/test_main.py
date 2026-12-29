import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy
import pyautogui
from PIL import Image, ImageDraw
from pygetwindow import PyGetWindowException

from main import (
    authorize_click,
    build_gemini_payload,
    capture_screen,
    capture_screen_bgr,
    exceeds_resource_budget,
    extract_gemini_text,
    focus_dragon_city_window,
    buscar_y_click,
    main,
    request_recommendation,
    run_template_cycle,
    run_template_bot,
    validate_recommendation,
)
import config
from local_vision import (
    crop_game_viewport,
    group_ocr_words,
    recommend_local_action,
)


def xp_badge_image():
    image = Image.new("RGB", (960, 540), (0, 0, 0))
    ImageDraw.Draw(image).rectangle(
        (457, 143, 493, 179), fill=(75, 205, 246)
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class ValidateRecommendationTests(unittest.TestCase):
    def test_wait_is_valid(self):
        action, checks = validate_recommendation(
            {"action": {"type": "wait"}}, 800, 600
        )
        self.assertEqual(action, {"type": "wait"})
        self.assertTrue(checks["valid_action"])
        self.assertTrue(checks["coordinates_in_screen"])

    def test_click_inside_screen_is_valid(self):
        action, checks = validate_recommendation(
            {"action": {"type": "click", "x": 799, "y": 599}}, 800, 600
        )
        self.assertEqual(action, {"type": "click", "x": 799, "y": 599})
        self.assertTrue(checks["coordinates_in_screen"])

    def test_click_outside_screen_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "fuera de la pantalla"):
            validate_recommendation(
                {"action": {"type": "click", "x": 800, "y": 300}}, 800, 600
            )

    def test_non_integer_coordinates_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "números enteros"):
            validate_recommendation(
                {"action": {"type": "click", "x": 10.5, "y": 20}}, 800, 600
            )


class CaptureScreenTests(unittest.TestCase):
    def test_screenshot_failure_has_actionable_error(self):
        with patch(
            "pyautogui.screenshot",
            side_effect=pyautogui.PyAutoGUIException("Pillow unavailable"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "No se pudo capturar la pantalla"
            ):
                capture_screen()


class TemplateBotTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.template_path = Path(self.temporary_directory.name) / "button.png"
        self.template = numpy.random.default_rng(17).integers(
            0, 256, (12, 14, 3), dtype=numpy.uint8
        )
        self.screen = numpy.zeros((80, 100, 3), dtype=numpy.uint8)
        self.screen[25:37, 40:54] = self.template
        self.assertTrue(cv2.imwrite(str(self.template_path), self.template))

        self.pyautogui_mock = Mock()
        self.pyautogui_mock.getActiveWindow.return_value = Mock(
            title="Dragon City",
            left=0,
            top=0,
            width=100,
            height=80,
        )
        self.pyautogui_mock.size.return_value = (100, 80)

    def test_template_match_clicks_center_with_small_random_offset(self):
        with (
            patch("main.random.randint", side_effect=[2, -3]),
            patch("main.random.uniform", return_value=0.8),
            patch("main.time.sleep") as sleep,
        ):
            clicked = buscar_y_click(
                self.template_path,
                0.85,
                self.screen,
                self.pyautogui_mock,
                cv2,
            )

        self.assertTrue(clicked)
        self.pyautogui_mock.click.assert_called_once_with(49, 28)
        sleep.assert_called_once_with(0.8)

    def test_missing_template_does_not_click_or_raise(self):
        missing_path = Path(self.temporary_directory.name) / "missing.png"

        clicked = buscar_y_click(
            missing_path,
            0.85,
            self.screen,
            self.pyautogui_mock,
            cv2,
        )

        self.assertFalse(clicked)
        self.pyautogui_mock.click.assert_not_called()

    def test_below_threshold_does_not_click(self):
        blank_screen = numpy.zeros((80, 100, 3), dtype=numpy.uint8)

        clicked = buscar_y_click(
            self.template_path,
            0.85,
            blank_screen,
            self.pyautogui_mock,
            cv2,
        )

        self.assertFalse(clicked)
        self.pyautogui_mock.click.assert_not_called()

    def test_match_outside_active_game_window_is_not_clicked(self):
        screen = numpy.zeros((80, 100, 3), dtype=numpy.uint8)
        screen[2:14, 2:16] = self.template
        self.pyautogui_mock.getActiveWindow.return_value = Mock(
            title="Dragon City",
            left=20,
            top=20,
            width=60,
            height=40,
        )

        clicked = buscar_y_click(
            self.template_path,
            0.85,
            screen,
            self.pyautogui_mock,
            cv2,
        )

        self.assertFalse(clicked)
        self.pyautogui_mock.click.assert_not_called()

    def test_template_match_is_ignored_when_game_is_not_foreground(self):
        self.pyautogui_mock.getActiveWindow.return_value.title = "Firefox"

        clicked = buscar_y_click(
            self.template_path,
            0.85,
            self.screen,
            self.pyautogui_mock,
            cv2,
        )

        self.assertFalse(clicked)
        self.pyautogui_mock.click.assert_not_called()

    def test_capture_is_converted_from_rgb_to_bgr(self):
        screenshot = Image.new("RGB", (2, 1), (255, 0, 0))
        pyautogui_mock = Mock()
        pyautogui_mock.screenshot.return_value = screenshot

        result = capture_screen_bgr(pyautogui_mock, cv2, numpy)

        self.assertEqual(result[0, 0].tolist(), [0, 0, 255])

    def test_template_cycle_uses_priority_and_stops_after_first_click(self):
        self.assertEqual(
            config.PRIORITY_ORDER,
            ("popup_close", "collect_gold", "collect_food", "regrow"),
        )
        with (
            patch("main.capture_screen_bgr", return_value=self.screen),
            patch("main.buscar_y_click", side_effect=[False, True]) as click,
        ):
            action = run_template_cycle(self.pyautogui_mock, cv2, numpy)

        self.assertEqual(action, config.PRIORITY_ORDER[1])
        self.assertEqual(click.call_count, 2)
        self.assertEqual(
            click.call_args_list[0].args[0],
            config.ASSET_PATHS[config.PRIORITY_ORDER[0]],
        )
        self.assertEqual(
            click.call_args_list[1].args[0],
            config.ASSET_PATHS[config.PRIORITY_ORDER[1]],
        )

    def test_template_bot_stops_when_mouse_reaches_top_left(self):
        pyautogui_mock = Mock()
        pyautogui_mock.position.return_value = (0, 0)
        pyautogui_mock.FailSafeException = pyautogui.FailSafeException

        with (
            patch("main.load_pyautogui", return_value=pyautogui_mock),
            patch("main.load_template_dependencies", return_value=(cv2, numpy)),
            patch("main.time.sleep"),
        ):
            result = run_template_bot()

        self.assertEqual(result, 0)
        pyautogui_mock.getActiveWindow.assert_not_called()


class LocalOcrTests(unittest.TestCase):
    def test_groups_words_by_line_with_combined_bounds(self):
        lines = group_ocr_words(
            {
                "text": ["Haz", "clic", "", "Hábitat"],
                "conf": ["90", "80", "-1", "75"],
                "left": [10, 42, 0, 20],
                "top": [5, 5, 0, 40],
                "width": [25, 20, 0, 50],
                "height": [12, 12, 0, 15],
                "page_num": [1, 1, 1, 1],
                "block_num": [1, 1, 1, 1],
                "par_num": [1, 1, 1, 1],
                "line_num": [1, 1, 1, 2],
            }
        )

        self.assertEqual(
            lines,
            [
                {
                    "text": "Haz clic",
                    "confidence": 85.0,
                    "bounds": {"x": 10, "y": 5, "width": 52, "height": 12},
                },
                {
                    "text": "Hábitat",
                    "confidence": 75.0,
                    "bounds": {"x": 20, "y": 40, "width": 50, "height": 15},
                },
            ],
        )

    def test_recommends_click_only_for_tutorial_xp_target(self):
        image_bytes = xp_badge_image()
        action = recommend_local_action(
            [
                {
                    "text": "Haz clic en tu hábitat tierra para conseguir XP",
                    "confidence": 95.0,
                    "bounds": {"x": 300, "y": 400, "width": 400, "height": 20},
                },
                {
                    "text": "XP",
                    "confidence": 90.0,
                    "bounds": {"x": 470, "y": 140, "width": 20, "height": 20},
                },
            ],
            960,
            540,
            image_bytes,
        )

        self.assertEqual(action["type"], "click")
        self.assertEqual((action["x"], action["y"]), (475, 161))
        self.assertEqual(action["resource_cost"]["resource"], "none")

    def test_uses_calibrated_target_when_color_detection_misses(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (966, 499), "white").save(
            image_buffer, format="PNG"
        )
        action = recommend_local_action(
            [
                {
                    "text": "Haz clic en tu hábitat tierra para conseguir XP",
                    "confidence": 95.0,
                    "bounds": {"x": 300, "y": 400, "width": 400, "height": 20},
                }
            ],
            966,
            499,
            image_buffer.getvalue(),
        )

        self.assertEqual(action["type"], "click")
        self.assertEqual((action["x"], action["y"]), (487, 158))

    def test_waits_when_xp_instruction_is_missing(self):
        action = recommend_local_action(
            [{"text": "La tienda está abierta", "confidence": 95.0}],
            960,
            540,
            xp_badge_image(),
        )

        self.assertEqual(action["type"], "wait")

    def test_tolerates_ocr_typo_in_habitat_instruction(self):
        action = recommend_local_action(
            [
                {
                    "text": "Haz clic en tu habits para conseguir XP",
                    "confidence": 80.0,
                    "bounds": {"x": 300, "y": 400, "width": 400, "height": 20},
                }
            ],
            960,
            540,
            xp_badge_image(),
        )

        self.assertEqual(action["type"], "click")

    def test_crops_letterboxed_game_viewport(self):
        image = Image.new("RGB", (320, 240), "black")
        ImageDraw.Draw(image).rectangle((5, 60, 314, 179), fill=(20, 180, 90))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")

        cropped, width, height, left, top = crop_game_viewport(
            buffer.getvalue()
        )

        self.assertEqual((width, height, left, top), (310, 120, 5, 60))
        self.assertTrue(cropped)


class GeminiRequestTests(unittest.TestCase):
    def test_payload_contains_inline_image_and_disables_storage(self):
        payload = build_gemini_payload(b"test-image", 640, 480)

        self.assertEqual(payload["model"], "gemini-helium")
        self.assertEqual(payload["input"][1]["type"], "image")
        self.assertEqual(payload["input"][1]["mime_type"], "image/png")
        self.assertEqual(payload["input"][1]["data"], "dGVzdC1pbWFnZQ==")
        self.assertEqual(
            payload["generation_config"]["thinking_level"], "medium"
        )
        self.assertGreaterEqual(
            payload["generation_config"]["max_output_tokens"], 2048
        )
        self.assertFalse(payload["store"])
        self.assertEqual(
            payload["response_format"]["mime_type"], "application/json"
        )

    def test_extracts_text_from_interaction_output(self):
        text = '{"action":{"type":"wait"},"reason":"Seguro"}'
        result = {
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": text}],
                }
            ]
        }

        self.assertEqual(extract_gemini_text(result), text)
        self.assertEqual(
            extract_gemini_text({"interaction": result}),
            text,
        )

    def test_request_uses_gemini_endpoint_and_auth_header(self):
        text = '{"action":{"type":"wait"},"reason":"Seguro"}'

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def read(self):
                return json.dumps(
                    {
                        "interaction": {
                            "steps": [
                                {
                                    "type": "model_output",
                                    "content": [{"type": "text", "text": text}],
                                }
                            ]
                        }
                    }
                ).encode("utf-8")

        with patch(
            "main.urllib.request.urlopen", return_value=FakeResponse()
        ) as urlopen:
            recommendation = request_recommendation(
                b"test-image", 640, 480, "test-gemini-key"
            )

        sent_request = urlopen.call_args.args[0]
        self.assertEqual(
            sent_request.full_url,
            "https://generativelanguage.googleapis.com/v1beta/interactions",
        )
        self.assertEqual(
            sent_request.get_header("X-goog-api-key"), "test-gemini-key"
        )
        self.assertEqual(recommendation["action"]["type"], "wait")

    def test_request_timeout_is_reported_without_raw_traceback(self):
        with patch(
            "main.urllib.request.urlopen",
            side_effect=TimeoutError("read timed out"),
        ) as urlopen:
            with self.assertRaisesRegex(
                RuntimeError, "Gemini agotó el tiempo de espera tras un reintento"
            ):
                request_recommendation(
                    b"test-image", 640, 480, "test-gemini-key"
                )
        self.assertEqual(urlopen.call_count, 2)

    def test_request_retries_once_after_a_timeout(self):
        text = '{"action":{"type":"wait"},"reason":"Seguro"}'

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def read(self):
                return json.dumps(
                    {
                        "interaction": {
                            "steps": [
                                {
                                    "type": "model_output",
                                    "content": [{"type": "text", "text": text}],
                                }
                            ]
                        }
                    }
                ).encode("utf-8")

        with (
            patch(
                "main.urllib.request.urlopen",
                side_effect=[TimeoutError("read timed out"), FakeResponse()],
            ) as urlopen,
            patch("main.time.sleep"),
        ):
            recommendation = request_recommendation(
                b"test-image", 640, 480, "test-gemini-key"
            )

        self.assertEqual(urlopen.call_count, 2)
        self.assertEqual(recommendation["action"]["type"], "wait")


class ResourceBudgetTests(unittest.TestCase):
    def setUp(self):
        self.spent = {"gems": 0, "gold": 0, "food": 0}

    def test_allows_a_certain_click_within_budget(self):
        allowed, reason = authorize_click(
            {
                "resource": "gems",
                "amount": 5,
                "confidence": "high",
                "evidence": "El botón muestra 5 gemas.",
            },
            self.spent,
        )

        self.assertTrue(allowed)
        self.assertEqual(reason, "")

    def test_blocks_click_when_cost_is_unclear_or_over_budget(self):
        unclear, _ = authorize_click(
            {
                "resource": "unknown",
                "amount": 0,
                "confidence": "low",
                "evidence": "El precio no se distingue.",
            },
            self.spent,
        )
        over_budget, reason = authorize_click(
            {
                "resource": "gems",
                "amount": 6,
                "confidence": "high",
                "evidence": "El botón muestra 6 gemas.",
            },
            self.spent,
        )

        self.assertFalse(unclear)
        self.assertFalse(over_budget)
        self.assertIn("excedería", reason)

    def test_detects_a_visible_cost_over_the_remaining_budget(self):
        self.assertTrue(
            exceeds_resource_budget(
                {
                    "resource": "gold",
                    "amount": 101,
                    "confidence": "high",
                },
                self.spent,
            )
        )
        self.assertFalse(
            exceeds_resource_budget(
                {
                    "resource": "gold",
                    "amount": 100,
                    "confidence": "low",
                },
                self.spent,
            )
        )


class AutomatedClickTests(unittest.TestCase):
    def run_with_recommendation(self, resource_cost):
        pyautogui_mock = Mock()
        recommendation = {
            "action": {"type": "click", "x": 20, "y": 30},
            "reason": "Reclamar la recompensa visible",
            "resource_cost": resource_cost,
        }
        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}, clear=True),
            patch("sys.argv", ["main.py", "--execute", "--steps", "1"]),
            patch(
                "main.capture_screen",
                return_value=(b"image", 100, 100, pyautogui_mock),
            ),
            patch("main.request_recommendation", return_value=recommendation),
            patch("main.time.sleep"),
        ):
            result = main()
        return result, pyautogui_mock

    def test_executes_click_when_cost_is_clear_and_free(self):
        result, pyautogui_mock = self.run_with_recommendation(
            {
                "resource": "none",
                "amount": 0,
                "confidence": "high",
                "evidence": "El botón dice reclamar.",
            }
        )

        self.assertEqual(result, 0)
        pyautogui_mock.click.assert_called_once_with(20, 30)

    def test_skips_click_when_cost_is_unclear(self):
        result, pyautogui_mock = self.run_with_recommendation(
            {
                "resource": "unknown",
                "amount": 0,
                "confidence": "low",
                "evidence": "El precio no se puede leer.",
            }
        )

        self.assertEqual(result, 0)
        pyautogui_mock.click.assert_not_called()

    def test_local_ocr_runs_without_api_key_and_never_clicks(self):
        pyautogui_mock = Mock()
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["main.py", "--local-ocr"]),
            patch("main.load_pyautogui", return_value=pyautogui_mock),
            patch(
                "main.capture_screen",
                return_value=(b"image", 100, 100, pyautogui_mock),
            ),
            patch("main.recognize_text", return_value=[]),
            patch("main.time.sleep"),
        ):
            result = main()

        self.assertEqual(result, 0)
        pyautogui_mock.click.assert_not_called()

    def test_local_play_clicks_only_after_game_window_and_xp_are_confirmed(self):
        pyautogui_mock = Mock()
        game_window = Mock(
            title="Dragon City",
            isMinimized=False,
            left=952,
            top=0,
            width=976,
            height=1038,
        )
        pyautogui_mock.getAllWindows.return_value = [game_window]
        pyautogui_mock.getActiveWindow.return_value.title = "Dragon City"
        recognized_lines = [
            {
                "text": "Haz clic en tu hábitat tierra para conseguir XP",
                "confidence": 95.0,
                "bounds": {"x": 300, "y": 400, "width": 400, "height": 20},
            },
        ]
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["main.py", "--local-play"]),
            patch("main.load_pyautogui", return_value=pyautogui_mock),
            patch(
                "main.capture_screen",
                return_value=(b"desktop", 1920, 1080, pyautogui_mock),
            ),
            patch(
                "main.crop_screen_region",
                return_value=(b"window", 968, 1038, 952, 0),
            ),
            patch(
                "main.crop_game_viewport",
                return_value=(xp_badge_image(), 960, 540, 8, 285),
            ),
            patch("main.recognize_text", return_value=recognized_lines),
            patch("main.time.sleep"),
        ):
            result = main()

        self.assertEqual(result, 0)
        game_window.activate.assert_not_called()
        pyautogui_mock.click.assert_called_once_with(1435, 446)

    def test_local_play_does_not_click_outside_dragon_city_window(self):
        pyautogui_mock = Mock()
        pyautogui_mock.getAllWindows.return_value = [
            Mock(title="Visual Studio Code", isMinimized=False)
        ]
        pyautogui_mock.getActiveWindow.return_value.title = "Visual Studio Code"
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["main.py", "--local-play"]),
            patch("main.load_pyautogui", return_value=pyautogui_mock),
            patch(
                "main.capture_screen",
                return_value=(b"image", 960, 540, pyautogui_mock),
            ),
            patch(
                "main.recognize_text",
                return_value=[
                    {
                        "text": "Haz clic en tu hábitat tierra para conseguir XP",
                        "confidence": 95.0,
                        "bounds": {
                            "x": 300,
                            "y": 400,
                            "width": 400,
                            "height": 20,
                        },
                    },
                    {
                        "text": "XP",
                        "confidence": 90.0,
                        "bounds": {
                            "x": 470,
                            "y": 140,
                            "width": 20,
                            "height": 20,
                        },
                    },
                ],
            ),
            patch("main.time.sleep"),
        ):
            result = main()

        self.assertEqual(result, 0)
        pyautogui_mock.click.assert_not_called()

    def test_focuses_exact_game_window_and_refuses_unrelated_titles(self):
        pyautogui_mock = Mock()
        game_window = Mock(title="Dragon City", isMinimized=False)
        pyautogui_mock.getAllWindows.return_value = [
            Mock(title="Guía Dragon City - Firefox", isMinimized=False),
            game_window,
        ]
        pyautogui_mock.getActiveWindow.side_effect = [
            Mock(title="Visual Studio Code"),
            Mock(title="Dragon City"),
        ]

        with patch("main.time.sleep"):
            title, focused_window, error = focus_dragon_city_window(
                pyautogui_mock
            )

        self.assertEqual(title, "Dragon City")
        self.assertIs(focused_window, game_window)
        self.assertEqual(error, "")
        game_window.activate.assert_called_once_with()

    def test_reports_alt_tab_when_windows_blocks_game_focus(self):
        pyautogui_mock = Mock()
        game_window = Mock(title="Dragon City", isMinimized=False)
        game_window.activate.side_effect = PyGetWindowException(
            "Windows blocked focus"
        )
        pyautogui_mock.getAllWindows.return_value = [game_window]
        pyautogui_mock.getActiveWindow.return_value.title = "Visual Studio Code"

        title, focused_window, error = focus_dragon_city_window(pyautogui_mock)

        self.assertEqual(title, "Dragon City")
        self.assertIs(focused_window, game_window)
        self.assertIn("Alt+Tab", error)

    def test_stops_after_waiting_on_an_over_budget_action(self):
        pyautogui_mock = Mock()
        recommendation = {
            "action": {"type": "wait"},
            "reason": "La acción cuesta más oro que el límite restante.",
            "resource_cost": {
                "resource": "gold",
                "amount": 101,
                "confidence": "high",
                "evidence": "El precio visible es 101 de oro.",
            },
        }
        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}, clear=True),
            patch("sys.argv", ["main.py", "--execute", "--steps", "10"]),
            patch(
                "main.capture_screen",
                return_value=(b"image", 100, 100, pyautogui_mock),
            ),
            patch("main.request_recommendation", return_value=recommendation) as api,
            patch("main.time.sleep"),
        ):
            result = main()

        self.assertEqual(result, 0)
        api.assert_called_once()
        pyautogui_mock.click.assert_not_called()


if __name__ == "__main__":
    unittest.main()
