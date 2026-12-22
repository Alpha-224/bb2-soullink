"""Where the battle panel goes, and that it shows what it's given."""
import os
import sys
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication

from bb2soullink import dock, matchup, panel, ui_kit
from tests.test_calc import Battle

SCREEN = (0, 0, 1920, 1040)


class Beside(unittest.TestCase):
    def test_right_side_if_there_is_room(self):
        self.assertEqual(dock.beside((100, 50, 700, 950), SCREEN, 320, 600), (704, 50))

    def test_left_side_if_not(self):
        self.assertEqual(dock.beside((1300, 50, 1900, 950), SCREEN, 320, 600), (976, 50))

    def test_over_the_right_edge_when_it_fills_the_screen(self):
        self.assertEqual(dock.beside((0, 0, 1920, 1040), SCREEN, 320, 600), (1600, 0))

    def test_a_small_window_near_the_bottom(self):
        self.assertEqual(dock.beside((100, 700, 400, 1030), SCREEN, 320, 600)[1], 440)

    def test_a_screen_to_the_left_of_the_main_one(self):
        self.assertEqual(dock.beside((-1900, 0, -1300, 900), (-1920, 0, 0, 1040), 320, 600)[0], -1296)


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        ui_kit.load_fonts()

    def test_every_shape_draws(self):
        """At several scalings, with nothing known, everything known, and more moves than fit."""
        s = panel.example_scene()
        m = s.m
        none = replace(s, m=replace(m, used=(), could_have=(), yours=(), item="", order=""))
        full = replace(s, foes=("Lucario", "Fletchinder"), mine=("Staedtler", "WWWWWWWWWW"), m=replace(
            m, ability="Mold Breaker", could_have=m.could_have * 3, foe=replace(m.foe, stages=(6, -6, 1, 0, 0, -1, 2))))
        for scene in (s, none, full):
            for draw, w, h in ((panel.foe_block, 512, 192), (panel.foe_block, 262, 700), (panel.foe_strip, 1536, 96),
                               (panel.you_wide, 512, 192), (panel.you_tall, 262, 260), (panel.you_strip, 1536, 96)):
                for dpr in (1, 1.25, 2):
                    art, hits = panel.render(draw, 1.0, (round(w * dpr), round(h * dpr)), dpr, scene)
                    self.assertEqual((art.width(), art.height()), (round(w * dpr), round(h * dpr)))
                    for r, _, _, tip in hits:
                        self.assertTrue(tip)
                        self.assertTrue(-1 <= r.x() and r.right() <= w + 1 and -1 <= r.y() and r.bottom() <= h + 1,
                                        (draw.__name__, scene is full, r))

    def test_moves_that_do_not_fit_are_still_named(self):
        s = panel.example_scene()
        s = replace(s, m=replace(s.m, could_have=s.m.could_have * 3))
        _, hits = panel.render(panel.foe_block, 1.0, (512, 192), 1, s)
        self.assertIn("Foresight (status)", hits[-1][3])

    def test_boosts_and_what_the_arrow_means(self):
        s = panel.example_scene()
        _, hits = panel.render(panel.you_wide, 1.0, (512, 192), 1, s)
        tips = [h[3] for h in hits]
        self.assertTrue(any(t.startswith("Its Attack is about 118–131, above usual.") for t in tips))
        self.assertIn("Nothing has shown its Speed yet.", tips)

    def test_clicking_a_name(self):
        s = replace(panel.example_scene(), foes=("Lucario", "Boldore"))
        _, hits = panel.render(panel.foe_block, 1.0, (512, 192), 1, s)
        self.assertEqual([(who, i) for _, who, i, _ in hits if who], [("foe", 1)])
        _, hits = panel.render(panel.you_wide, 1.0, (512, 192), 1, s)
        self.assertEqual([(who, i) for _, who, i, _ in hits if who], [("mine", 0)])
        _, hits = panel.render(panel.you_wide, 1.0, (512, 192), 1, replace(s, can_step=False))
        self.assertEqual([h for h in hits if h[1]], [])


class Dock(unittest.TestCase):
    """Without a real window: what it picks to show, and what it says when something's wrong."""
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        ui_kit.load_fonts()

    def dock(self, b):
        d = dock.BattleDock(lambda: Path("nothing.exe"), lambda: Path("no such rom.nds"), None)
        d._keep_in_place = lambda: None
        d._watcher = object()
        self.addCleanup(setattr, d, "_watcher", None)
        return d

    def test_follows_a_battle(self):
        b, said = Battle(foes=2), []
        d = self.dock(b)
        d.problem.connect(said.append)
        d._on_seen("battle", b.view)
        self.assertIn("wasn't found", said[-1])
        d._rom, d._late = b.rom, [b.view]
        d._rom_ready(b.rom)
        self.assertEqual(said[-1], "")
        d._show()
        scene = d._panel.scene
        self.assertEqual((scene.m.yours[0].name, scene.m.ability, scene.m.used), ("Pound", "", ()))
        self.assertTrue(scene.moves)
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

    def test_stepping_through_your_party(self):
        b = Battle(foes=1)
        d = self.dock(b)
        you = b.view.you
        party = tuple(replace(you.party[0], slot=you.party[0].slot + i, name=f"Mon {i}", stages=(1,) * 7) for i in range(3))
        d._view, d._estimator, d._rom = replace(b.view, you=replace(you, party=party, out=(party[0].slot,))), b.est, b.rom
        d._show()
        seen = []
        for _ in range(4):
            s = d._panel.scene
            seen.append((s.mine, s.mine_at, s.m.mine.stages[0]))
            d._pick("mine", s.mine_at)
        self.assertEqual(seen, [(("Mon 0",), 0, 1), (("Mon 0", "Mon 1"), 1, 0), (("Mon 0", "Mon 2"), 1, 0), (("Mon 0",), 0, 1)])
        d._pick("mine", d._panel.scene.mine_at)
        d._pick("mine", 0)                       # straight back to the one that's out
        self.assertEqual(d._panel.scene.mine_at, 0)

    def test_a_search_that_fails_is_not_repeated_at_once(self):
        d = self.dock(None)
        d._looking = True
        d._on_found(None, 1)
        self.assertFalse(d._looking)
        self.assertEqual(d._misses, 1)
        d._look_for_screens(1)
        self.assertFalse(d._looking)


if __name__ == "__main__":
    unittest.main()
