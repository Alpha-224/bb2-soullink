"""Where the battle panel goes, and that it shows what it's given."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication

from bb2soullink import dock, matchup, panel, ui_kit
from tests.test_calc import Battle

SCREEN = (0, 0, 1920, 1040)


class Place(unittest.TestCase):
    def test_right_side_if_there_is_room(self):
        self.assertEqual(dock.place((100, 50, 700, 950), SCREEN, 320, 600), (704, 50, 320, 900))

    def test_left_side_if_not(self):
        self.assertEqual(dock.place((1300, 50, 1900, 950), SCREEN, 320, 600), (976, 50, 320, 900))

    def test_over_the_right_edge_when_it_fills_the_screen(self):
        self.assertEqual(dock.place((0, 0, 1920, 1040), SCREEN, 320, 600), (1600, 0, 320, 1040))

    def test_a_small_window_near_the_bottom(self):
        x, y, w, h = dock.place((100, 700, 400, 1030), SCREEN, 320, 600)
        self.assertEqual((h, y + h <= 1040), (600, True))

    def test_a_screen_to_the_left_of_the_main_one(self):
        self.assertEqual(dock.place((-1900, 0, -1300, 900), (-1920, 0, 0, 1040), 320, 600)[0], -1296)


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        ui_kit.load_fonts()

    def test_shows_a_battle(self):
        b = Battle(foes=2)
        p = panel.BattlePanel()
        for foe in (0, 0):
            foes = list(b.view.foe.party)
            m = matchup.build(b.view, b.est, b.rom, foes[foe], b.view.you.party[0])
            p.show_battle(b.view, foes, foe, "Reol", True, m)
            p.resize(panel.WIDTH, 800)
            self.assertFalse(p.grab().isNull())
        self.assertEqual(p.ability.text(), "???")
        self.assertEqual(p.used[0].line, None)
        self.assertEqual(p.mine[0].line.name, "Pound")
        self.assertLessEqual(p.minimumSizeHint().height(), 760)

    def test_the_dock_follows_a_battle(self):
        """Without a real window: what it picks to show, and what it says when something's wrong."""
        b, said = Battle(foes=2), []
        d = dock.BattleDock(lambda: Path("nothing.exe"), lambda: Path("no such rom.nds"), None)
        d._keep_in_place = lambda: None
        d.problem.connect(said.append)
        d._watcher = object()
        d._on_seen("battle", b.view)
        self.assertIn("wasn't found", said[-1])
        d._rom, d._late = b.rom, [b.view]
        d._rom_ready(b.rom)
        self.assertEqual(said[-1], "")
        d._show()
        self.assertEqual(d._panel.mine[0].line.name, "Pound")
        first = d._foe_at
        b.g.parties[1][0]["hp"] = 0
        b.g.parties[1][0], b.g.parties[1][1] = b.g.parties[1][1], b.g.parties[1][0]       # it's replaced
        d._on_seen("battle", b.g.see())
        d._show()
        self.assertNotEqual(d._foe_at, first)
        d._on_seen("unreadable", None)
        self.assertIn("can't read", said[-1])
        d._on_seen("idle", None)
        self.assertEqual((said[-1], d._view), ("", None))
        d._watcher = None


if __name__ == "__main__":
    unittest.main()
