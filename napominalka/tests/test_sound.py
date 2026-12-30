# -*- coding: utf-8 -*-
"""Тесты звука уведомлений."""
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import sound


class TestSound(unittest.TestCase):

    def test_first_option_is_silence(self):
        options = sound.available_sounds()
        self.assertEqual(options[0], ("", "Без звука"))

    def test_curated_present(self):
        options = sound.available_sounds()
        names = {name for name, _label in options}
        self.assertIn("Windows Exclamation.wav", names)
        self.assertIn("tada.wav", names)

    def test_display_labels(self):
        self.assertEqual(sound.display_label("chimes.wav"), "Колокольчики")
        self.assertEqual(sound.display_label("unknown-file.wav"), "unknown-file")
        self.assertEqual(sound.display_label(""), "Без звука")

    def test_default_sound_name(self):
        self.assertTrue(sound.default_sound_name())

    def test_play_never_raises(self):
        # вне Windows звук просто не играет
        self.assertFalse(sound.play(""))
        self.assertFalse(sound.play("Windows Exclamation.wav"))
        self.assertFalse(sound.play("несуществующий.wav"))


if __name__ == "__main__":
    unittest.main()
