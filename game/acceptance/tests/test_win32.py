"""Win32 driver behavior without sending real input during unit tests."""

import unittest
from unittest.mock import Mock

from game.acceptance.errors import InputError
from game.acceptance.win32 import Win32Platform


class Win32Tests(unittest.TestCase):
    def test_no_foreground_window_is_represented_without_a_type_error(self):
        driver = Win32Platform.__new__(Win32Platform)
        driver.user32 = Mock()
        driver.user32.GetForegroundWindow.return_value = None
        self.assertIsNone(driver.foreground_hwnd())

    def test_undelivered_win32_input_raises(self):
        driver = Win32Platform.__new__(Win32Platform)
        driver.user32 = Mock()
        driver.user32.SendInput.return_value = 0
        driver.user32.MapVirtualKeyW.return_value = 0
        for send in (lambda: driver.send_key(0x57, True),
                     lambda: driver.send_mouse_button("left", False),
                     lambda: driver.send_mouse_move(10, 2)):
            with self.assertRaises(InputError):
                send()
