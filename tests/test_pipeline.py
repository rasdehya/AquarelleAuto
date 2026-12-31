"""Tests étape par étape sur fichiers d'exemple (mode simulation, aucun envoi réel)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from aquarelle.pipeline import Controller  # noqa: E402


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aquarelle-test-"))
        for name in ("config.json", "config.defaults.json"):
            shutil.copy(ROOT / name, self.tmp / name)
        # forcer la simulation : déterministe, sans scanner ni Photoshop
        self.ctrl = Controller(self.tmp)
        self.ctrl.cfg_store.update_category("scan", {"mode": "simulation"})
        self.ctrl._reload_cfg()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_chain1_pause_then_validate(self):
        r = self.ctrl.start_chain()
        self.assertTrue(r["ok"], r)
        snap = self.ctrl.state.snapshot()
        self.assertEqual(snap["pipeline_status"], "paused_validation")
        self.assertEqual(len(snap["artifacts"]["images"]), 2)
        for img in snap["artifacts"]["images"]:
            self.assertTrue(Path(img["decoupe"]).exists())
            self.assertTrue(Path(img["retouchee"]).exists())
            # retouche par défaut : largeur 1600, bord 12px retiré sur 1050x1500
            self.assertEqual(img["retouchee_meta"]["width"], 1600 - 24)
        r = self.ctrl.validate_chain()
        self.assertTrue(r["ok"], r)
        snap = self.ctrl.state.snapshot()
        self.assertEqual(snap["pipeline_status"], "done")
        for img in snap["artifacts"]["images"]:
            self.assertTrue(Path(img["archive"]).exists())
            self.assertTrue(Path(img["social"]).exists())
            self.assertEqual(img["social_meta"]["format"], "jpeg")
            self.assertLessEqual(img["social_meta"]["width"], 1080)
        # préparation publication + brouillon mail, aucun envoi
        work = Path(snap["work_dir"])
        self.assertEqual(len(list((work / "publication").glob("*_publication.txt"))), 2)
        self.assertTrue(list((work / "mail").glob("*.eml")))

    def test_manual_blocks_without_change_then_unblocks(self):
        self.assertTrue(self.ctrl.start_chain()["ok"])
        self.assertIsNone(self.ctrl.manual_changed())  # pas en session manuelle
        self.assertTrue(self.ctrl.start_manual()["ok"])
        self.assertFalse(self.ctrl.manual_changed())  # rien d'enregistré dans Photoshop
        r = self.ctrl.validate_chain(from_manual=True)
        self.assertFalse(r["ok"])
        self.assertIn("modification", r["error"].lower())
        self.assertEqual(self.ctrl.state.snapshot()["pipeline_status"], "manual")
        # « sauvegarde Photoshop » : modification du fichier sur le disque
        snap = self.ctrl.state.snapshot()
        target = Path(snap["artifacts"]["images"][0]["retouchee"])
        with Image.open(target) as im:
            im.convert("RGB").resize((800, 600)).save(target)
        self.assertTrue(self.ctrl.manual_changed())
        r = self.ctrl.validate_chain(from_manual=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.ctrl.state.snapshot()["pipeline_status"], "done")

    def test_manual_reload_from_disk(self):
        self.assertTrue(self.ctrl.start_chain()["ok"])
        snap = self.ctrl.state.snapshot()
        target = Path(snap["artifacts"]["images"][0]["retouchee"])
        old_hash = snap["artifacts"]["images"][0]["retouchee_meta"]["sha256"]
        self.assertTrue(self.ctrl.start_manual()["ok"])
        self.assertEqual(self.ctrl.state.snapshot()["pipeline_status"], "manual")
        # « correction manuelle » : on modifie le fichier sur disque
        with Image.open(target) as im:
            im.convert("RGB").resize((800, 600)).save(target)
        r = self.ctrl.validate_chain(from_manual=True)
        self.assertTrue(r["ok"], r)
        snap = self.ctrl.state.snapshot()
        reloaded = snap["artifacts"]["images"][0]["retouchee_meta"]
        self.assertNotEqual(reloaded["sha256"], old_hash)
        self.assertEqual((reloaded["width"], reloaded["height"]), (800, 600))
        # l'export repart bien du fichier corrigé (800px, sous la limite sociale)
        self.assertEqual(snap["artifacts"]["images"][0]["social_meta"]["width"], 800)

    def test_state_survives_restart(self):
        self.assertTrue(self.ctrl.start_chain()["ok"])
        ctrl2 = Controller(self.tmp)
        snap = ctrl2.state.snapshot()
        self.assertEqual(snap["pipeline_status"], "paused_validation")
        self.assertEqual(len(snap["artifacts"]["images"]), 2)

    def test_settings_save_and_restore(self):
        self.ctrl.cfg_store.update_category("export", {"jpeg_quality": "80"})
        self.assertEqual(self.ctrl.cfg_store.data["export"]["jpeg_quality"], 80)
        with self.assertRaises(ValueError):
            self.ctrl.cfg_store.update_category("export", {"jpeg_quality": "101"})
        self.ctrl.cfg_store.restore_category("export")
        self.assertEqual(self.ctrl.cfg_store.data["export"]["jpeg_quality"], 90)

    def test_contour_detection_unequal_boxes(self):
        import logging
        from PIL import Image, ImageDraw

        from aquarelle.steps.crop import detect_contour_boxes

        logger = logging.getLogger("test-contours")

        def page_with(rects):
            im = Image.new("RGB", (2000, 2600), (232, 231, 228))
            d = ImageDraw.Draw(im)
            for (x, y, w, h) in rects:
                d.rectangle([x, y, x + w - 1, y + h - 1], fill=(190, 90, 70), outline="black", width=6)
            return im

        def close(box, exp, tol=60):
            return all(abs(a - b) <= tol for a, b in zip(box, exp))

        def to_box(item):
            # item box -> (x,y,w,h) ; quad -> boîte englobante des coins
            if item[0] == "box":
                return tuple(item[1:])
            pts = item[1:5]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return (min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)

        # empilés, tailles différentes
        rects = [(100, 80, 1500, 900), (300, 1300, 1100, 700)]
        boxes = [to_box(b) for b in detect_contour_boxes(page_with(rects), self.ctrl.cfg, logger)]
        self.assertIsNotNone(boxes)
        self.assertEqual(len(boxes), 2)
        for box, exp in zip(sorted(boxes, key=lambda b: b[1]), rects):
            self.assertTrue(close(box, exp), f"{box} != {exp}")

        # empilés avec un trou dans le bord du bas du carton 1 (ne doit pas mordre)
        im = page_with(rects)
        d = ImageDraw.Draw(im)
        d.rectangle([500, 970, 900, 990], fill=(232, 231, 228))  # efface un tronçon du bord bas
        boxes = [to_box(b) for b in detect_contour_boxes(im, self.ctrl.cfg, logger)]
        self.assertIsNotNone(boxes)
        box1 = sorted(boxes, key=lambda b: b[1])[0]
        self.assertTrue(close(box1, rects[0]), f"{box1} != {rects[0]}")

        # empilés adjacents (petit interstice) : le haut du 2e suit le palier
        # de luminosité entre les cartons, sans mordre le dessin du haut
        rects = [(100, 100, 1400, 800), (200, 940, 1100, 750)]
        boxes = [to_box(b) for b in detect_contour_boxes(page_with(rects), self.ctrl.cfg, logger)]
        self.assertIsNotNone(boxes)
        box2 = sorted(boxes, key=lambda b: b[1])[1]
        self.assertTrue(close(box2, rects[1], tol=40), f"{box2} != {rects[1]}")

        # Pose côte à côte non testée : physiquement impossible sur la page
        # avec les cartons réels (largeurs mesurées ~2450 et ~1720 px pour une
        # page de 2550 px) — la pose réelle est toujours empilée.

    def test_step_alone_on_sample(self):
        r = self.ctrl.test_step("export")
        self.assertTrue(r["ok"], r)
        r = self.ctrl.test_step("mail")  # test : jamais d'envoi réel
        self.assertTrue(r["ok"], r)
        self.assertIn(".eml", r["message"])

    def test_web_manual_done_blocked_until_save(self):
        self.assertTrue(self.ctrl.start_chain()["ok"])
        self.assertTrue(self.ctrl.start_manual()["ok"])
        from aquarelle.web import create_app
        client = create_app(self.tmp).test_client()
        r = client.post("/api/manual-done")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.get_json()["ok"])
        s = client.get("/api/status").get_json()
        self.assertFalse(s["manual_changed"])
        target = Path(self.ctrl.state.snapshot()["artifacts"]["images"][0]["retouchee"])
        with Image.open(target) as im:
            im.convert("RGB").resize((800, 600)).save(target)
        s = client.get("/api/status").get_json()
        self.assertTrue(s["manual_changed"])

    def test_web_pages_and_settings_api(self):
        from aquarelle.web import create_app
        client = create_app(self.tmp).test_client()
        for url in ("/", "/preview", "/parametres"):
            self.assertEqual(client.get(url).status_code, 200, url)
        self.assertIn("photoshop", client.get("/parametres").get_data(as_text=True))
        r = client.post("/api/settings/export/save", json={"jpeg_quality": 101})
        self.assertEqual(r.status_code, 400)
        r = client.post("/api/settings/export/save", json={"jpeg_quality": 85})
        self.assertTrue(r.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
