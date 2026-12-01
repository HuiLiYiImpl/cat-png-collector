import asyncio
import json
import os
import sqlite3
import unittest
from contextlib import closing
from importlib import import_module
from io import BytesIO
from pathlib import Path
from random import Random
from secrets import token_urlsafe
from shutil import rmtree
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import AsyncMock, patch
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw


def image_bytes(image, image_format="PNG", **options):
    with BytesIO() as output:
        image.save(output, format=image_format, **options)
        return output.getvalue()


def fixtures():
    with Image.new("RGBA", (320, 300)) as reference:
        draw = ImageDraw.Draw(reference)
        draw.ellipse((55, 65, 222, 260), fill=(233, 121, 41, 255))
        draw.polygon([(73, 110), (68, 24), (129, 90)], fill=(233, 121, 41, 255))
        draw.line([(70, 115), (26, 94)], fill=(238, 230, 212, 48), width=2)
        draw.rectangle((122, 120, 158, 140), fill=(31, 151, 125, 255))
        with reference.crop(reference.getbbox()) as subject, Image.new("RGBA", (1300, 1100)) as padded:
            with subject.resize((subject.width * 2, subject.height * 2), Image.Resampling.NEAREST) as large:
                padded.paste(large, (320, 200))
            return image_bytes(reference), image_bytes(padded)


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        root = Path(workspace.name).resolve()
        cls.data = root / "data"
        cls.storage = root / "storage"
        token = token_urlsafe(32)
        cls.integration_headers = {"Authorization": f"Bearer {token}"}
        environment = patch.dict(os.environ, {
            "CAT_DATA_DIR": str(cls.data), "CAT_STORAGE_DIR": str(cls.storage), "CAT_INTEGRATION_TOKEN": token,
        })
        environment.start()
        cls.addClassCleanup(environment.stop)
        cls.main = import_module("backend.main")
        if cls.main.DATA != cls.data or cls.main.STORAGE != cls.storage:
            raise RuntimeError("Run this suite in a fresh process so it can isolate the app in a temporary directory.")

    def setUp(self):
        for directory in (self.data, self.storage):
            self.addCleanup(rmtree, directory, ignore_errors=True)

    def import_images(self, client, files, **metadata):
        response = client.post("/api/import", files=[("files", item) for item in files],
                               data={"metadata": json.dumps(metadata)})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["imported"], len(files))
        return result["items"]

    def wait_task(self, client, task_id, expected_status):
        deadline = monotonic() + 8
        while monotonic() < deadline:
            current = client.get(f"/api/tasks/{task_id}").json()
            if current["status"] == expected_status:
                return current
            sleep(0.05)
        self.fail(f"Task did not reach {expected_status}: {current}")

    def export(self, client, licenses):
        response = client.post("/api/export", json={"licenses": licenses})
        self.assertEqual(response.status_code, 200, response.text if response.status_code != 200 else None)
        self.assertEqual(response.headers["content-type"], "application/zip")
        with ZipFile(BytesIO(response.content)) as archive:
            self.assertIsNone(archive.testzip())
            with Image.open(BytesIO(archive.read("selected-cats/contact-sheet.jpg"))) as sheet:
                sheet.load()
                self.assertEqual(sheet.format, "JPEG")
            cats = json.loads(archive.read("selected-cats/cats.json"))
            credits = json.loads(archive.read("selected-cats/credits.json"))
            for cat in cats:
                for output in (cat["image"], cat["webp"], cat["thumbnail"]):
                    self.assertIn(f"selected-cats/{output}", archive.namelist())
            return cats, credits

    def exercise_draw_api(self, client, reference, hires):
        base = "/integration/v1"
        headers = self.integration_headers
        reference_id, hires_id = reference["id"], hires["id"]
        thumbnail = f"{base}/assets/{reference_id}/thumbnail"
        unauthorized = client.get(f"{base}/pool")
        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(unauthorized.headers["www-authenticate"], "Bearer")
        self.assertEqual(client.get(f"{base}/pool", headers={"Authorization": "Bearer invalid"}).status_code, 401)
        self.assertEqual(client.post(f"{base}/draw", json={"slots": [None]}).status_code, 401)
        self.assertEqual(client.get(thumbnail).status_code, 401)

        def draw(slots, **filters):
            return client.post(f"{base}/draw", headers=headers, json={"slots": slots, **filters})

        def draw_items(slots, **filters):
            response = draw(slots, **filters)
            self.assertEqual(response.status_code, 200)
            return response.json()["items"]

        def assert_shortage(response, slot, requested, available):
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["detail"], {
                "code": "INSUFFICIENT_POOL", "shortages": [{**slot, "requested": requested, "available": available}],
            })

        pool = client.get(f"{base}/pool", headers=headers)
        self.assertEqual(pool.status_code, 200)
        self.assertEqual(pool.json(), {
            "total": 1, "stars": [{"stars": 5, "count": 1}], "rarities": [{"rarity": "UR", "count": 1}], "unassigned": 1,
        })
        self.assertEqual(client.get(f"{base}/assets/{hires_id}/thumbnail", headers=headers).status_code, 404)
        self.assertEqual(draw_items([None])[0]["id"], reference_id)
        assert_shortage(draw([None, None]), {"stars": None}, 2, 1)

        self.assertLess(reference["width"], hires["width"])
        self.assertEqual((reference["grade"], hires["grade"]), ("C", "A"))
        self.assertEqual(client.patch(f"/api/assets/{hires_id}", json={"rating": 1}).status_code, 200)
        pool = client.get(f"{base}/pool", headers=headers)
        self.assertEqual(pool.json(), {
            "total": 2, "stars": [{"stars": 1, "count": 1}, {"stars": 5, "count": 1}],
            "rarities": [{"rarity": "R", "count": 1}, {"rarity": "UR", "count": 1}], "unassigned": 0,
        })
        licensed_pool = client.get(f"{base}/pool", headers=headers, params=[("licenses", "CC BY 4.0"), ("licenses", "CC0")])
        self.assertEqual(licensed_pool.json(), {
            "total": 1, "stars": [{"stars": 5, "count": 1}], "rarities": [{"rarity": "UR", "count": 1}], "unassigned": 0,
        })
        for invalid in ([], [0], [6], ["5"], ["rare"], ["ur"], [True]):
            with self.subTest(invalid_slots=invalid):
                self.assertEqual(draw(invalid).status_code, 422)
        assert_shortage(draw([5], exclude_ids=[reference_id]), {"stars": 5}, 1, 0)
        assert_shortage(draw(["SR"]), {"rarity": "SR"}, 1, 0)
        assert_shortage(draw([None, None], licenses=["CC BY 4.0"]), {"stars": None}, 2, 1)

        unrestricted, five_star = draw_items([None, 5])
        self.assertEqual((unrestricted["id"], unrestricted["stars"], unrestricted["rarity"]), (hires_id, 1, "R"))
        self.assertEqual((five_star["id"], five_star["stars"], five_star["rarity"]), (reference_id, 5, "UR"))
        self.assertEqual((five_star["name"], five_star["breed"]), ("示例", "布偶"))
        self.assertEqual(draw_items(["UR"])[0]["id"], reference_id)

        for stars, alias in ((3, "SR"), (4, "SSR")):
            self.assertEqual(client.patch(f"/api/assets/{reference_id}", json={"rating": stars}).status_code, 200)
            (item,) = draw_items([alias])
            self.assertEqual((item["id"], item["stars"], item["rarity"]), (reference_id, stars, alias))
        self.assertEqual(client.patch(f"/api/assets/{reference_id}", json={"rating": 2}).status_code, 200)
        alias_match, exact_match = draw_items(["R", 1])
        self.assertEqual((alias_match["id"], alias_match["stars"]), (reference_id, 2))
        self.assertEqual((exact_match["id"], exact_match["stars"]), (hires_id, 1))
        assert_shortage(draw([1, 1]), {"stars": 1}, 2, 1)
        self.assertEqual(client.patch(f"/api/assets/{reference_id}", json={"rating": 5}).status_code, 200)

        (item,) = draw_items([None], licenses=["CC BY 4.0"])
        self.assertEqual(item["id"], reference_id)
        credit = next((src for src in item["sources"] if src["license"] == "CC BY 4.0"), None)
        self.assertIsNotNone(credit)
        self.assertEqual(credit["author"], "Fixture Author")
        self.assertEqual(credit["license_url"], "https://creativecommons.org/licenses/by/4.0/")
        for variant, expected_format in (("png", "PNG"), ("webp", "WEBP"), ("thumbnail", "WEBP")):
            metadata = item["images"][variant]
            self.assertEqual(metadata["path"], f"assets/{reference_id}/{variant}")
            self.assertEqual(metadata["mime_type"], f"image/{expected_format.lower()}")
            media = client.get(f"{base}/{metadata['path']}", headers=headers)
            self.assertEqual(media.status_code, 200)
            self.assertEqual(media.headers["content-type"], metadata["mime_type"])
            with Image.open(BytesIO(media.content)) as image:
                self.assertEqual(image.format, expected_format)
                self.assertEqual(image.mode, "RGBA")
                if variant == "png":
                    self.assertEqual(image.size, (item["width"], item["height"]))
                if variant == "thumbnail":
                    self.assertLessEqual(max(image.size), 420)

        rejected = client.patch(f"/api/assets/{reference_id}", json={"status": "rejected"})
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(client.get(thumbnail, headers=headers).status_code, 404)
        self.assertEqual(client.get(f"{base}/pool", headers=headers).json()["total"], 1)
        assert_shortage(draw([5]), {"stars": 5}, 1, 0)
        self.assertEqual(client.patch(f"/api/assets/{reference_id}", json={"status": "selected"}).status_code, 200)

    def test_review_collection_export_and_restart(self):
        from backend.crawlers.base import Candidate, Source
        from backend.services.downloader import DownloadError

        original, high_resolution = fixtures()
        discovery_started = Event()
        attempts = {}

        class FixtureSource(Source):
            id = "fixture"
            name = "Fixture source"
            site_url = "https://example.test/"
            terms_url = "https://example.test/terms"
            hosts = ("example.test",)

            async def discover(self, downloader, keywords, limit):
                if not discovery_started.is_set():
                    discovery_started.set()
                    await asyncio.sleep(10)
                yield Candidate(self.id, self.site_url + "license", self.site_url + "copy.png",
                                author="Fixture Author", license="CC BY 4.0",
                                license_url="https://creativecommons.org/licenses/by/4.0/")
                yield Candidate(self.id, self.site_url + "damaged", self.site_url + "damaged.png")

        class FixtureDownloader:
            def __init__(self, **settings):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                pass

            async def download(self, url, destination, **settings):
                attempts[url] = attempts.get(url, 0) + 1
                if url.endswith("damaged.png") and attempts[url] == 1:
                    raise DownloadError("temporary fixture error", retryable=True)
                destination.write_bytes(original if url.endswith("copy.png") else b"invalid PNG")

        with (
            patch.dict(self.main.SOURCES, {"fixture": FixtureSource()}, clear=True),
            patch("backend.services.tasks.Downloader", FixtureDownloader),
            TestClient(self.main.app) as client,
        ):
            self.assertEqual(client.get("/api/health").json(), {"status": "ok"})
            self.assertEqual(client.post("/api/export", json={}).status_code, 422)
            with Image.new("RGB", (30, 30), "white") as opaque:
                response = client.post("/api/import", files=[
                    ("files", ("reference.png", original, "image/png")),
                    ("files", ("duplicate.png", original, "image/png")),
                    ("files", ("hires.png", high_resolution, "image/png")),
                    ("files", ("html.png", b"<html>bad response</html>", "image/png")),
                    ("files", ("opaque.png", image_bytes(opaque), "image/png")),
                ])
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertEqual((result["imported"], result["merged"], len(result["errors"])), (2, 1, 2))
            reference, dup, hires = result["items"]
            self.assertEqual(reference["id"], dup["id"])
            self.assertEqual(reference["sources"], dup["sources"])
            self.assertEqual(hires["grade"], "A")
            group = hires["duplicate_group"]
            self.assertIsNotNone(group)
            gallery = client.get("/api/assets", params={"view": "duplicates", "group": group, "sort": "quality"}).json()
            self.assertEqual([item["id"] for item in gallery["items"]], [hires["id"], reference["id"]])
            self.assertTrue(gallery["items"][0]["recommended"])
            self.assertEqual(client.get(f"/media/{reference['original_path']}").content, original)
            self.assertEqual(client.get(f"/media/{reference['alpha_path']}").headers["content-type"], "image/png")
            self.assertEqual(client.get(f"/media/{reference['thumbnail_path']}").headers["content-type"], "image/webp")

            picked = client.patch(f"/api/assets/{reference['id']}", json={
                "status": "selected", "favorite": True, "rating": 5, "name": "示例",
                "breed": "布偶", "card_title": "布偶圣王", "card_desc": "蓬松温柔的示范小猫",
                "card_stats": {"cuteness": 95, "appetite": 80},
            }).json()
            self.assertEqual(picked["rating"], 5)
            for removed in ("color", "pose", "rarity", "tags", "notes"):
                self.assertNotIn(removed, picked)
            self.assertEqual(client.patch(f"/api/assets/{reference['id']}", json={"rating": 6}).status_code, 422)
            self.assertEqual(client.post("/api/assets/batch", json={
                "ids": [reference["id"], hires["id"]], "patch": {"favorite": True},
            }).json(), {"updated": 2})
            self.assertEqual(client.patch(f"/api/assets/{hires['id']}", json={"status": "rejected", "favorite": False}).status_code, 200)
            self.assertEqual(client.get("/api/assets", params={"view": "rejected"}).json()["total"], 1)
            self.assertEqual(client.get(f"/media/{hires['original_path']}").content, high_resolution)
            self.assertEqual(client.patch(f"/api/assets/{hires['id']}", json={"status": "selected"}).status_code, 200)
            visible = client.get("/api/assets", params={
                "view": "favorites", "source": "local", "breed": "布偶", "q": "示例 布偶圣王",
            }).json()
            self.assertEqual([item["id"] for item in visible["items"]], [reference["id"]])
            self.assertEqual(client.get("/api/assets", params={"view": "hd", "grade": "A"}).json()["total"], 1)

            response = client.post("/api/tasks", json={"sources": ["fixture"], "keywords": ["橘猫"], "limit": 2})
            self.assertEqual(response.status_code, 201)
            task_id = response.json()["id"]
            self.assertTrue(discovery_started.wait(5))
            self.assertEqual(client.post(f"/api/tasks/{task_id}/pause").status_code, 200)
            self.wait_task(client, task_id, "paused")
            self.assertEqual(client.post(f"/api/tasks/{task_id}/resume").status_code, 200)
            completed = self.wait_task(client, task_id, "completed")
            self.assertEqual((completed["merged"], completed["failed"], completed["retryable"]), (1, 1, 1))
            self.assertEqual(client.post(f"/api/tasks/{task_id}/retry").status_code, 200)
            retried = self.wait_task(client, task_id, "completed")
            self.assertEqual((retried["merged"], retried["skipped"], retried["failed"], retried["retryable"]), (1, 1, 0, 0))
            self.assertEqual(sum(attempts.values()), 3)
            with patch.object(self.main.Request, "is_disconnected", AsyncMock(side_effect=[False, True])):
                events = client.get(f"/api/tasks/{task_id}/events")
            self.assertEqual(events.status_code, 200)
            self.assertTrue(events.headers["content-type"].startswith("text/event-stream"))
            event, data = events.text.strip().splitlines()
            self.assertEqual(event, "event: snapshot")
            self.assertEqual(json.loads(data.removeprefix("data: "))["id"], task_id)

            counts = client.get("/api/overview").json()
            self.assertEqual((counts["total"], counts["selected"], counts["duplicates"], counts["downloaded"]), (2, 2, 2, 1))
            self.assertEqual(client.post("/api/export", json={"licenses": ["CC0"]}).status_code, 422)
            all_cats, all_sources = self.export(client, [])
            self.assertEqual({cat["id"] for cat in all_cats}, {reference["id"], hires["id"]})
            self.assertTrue(all(src["licenseStatus"] == "declared" for item in all_sources for src in item["sources"]))
            licensed, credits = self.export(client, ["CC BY 4.0"])
            self.assertEqual([cat["id"] for cat in licensed], [reference["id"]])
            self.assertEqual(licensed[0]["source"]["author"], "Fixture Author")
            self.assertEqual([src["license"] for src in credits[0]["sources"]], ["CC BY 4.0", "本地上传授权"])
            with self.subTest("draw integration"):
                self.exercise_draw_api(client, reference, hires)
            self.assertEqual(client.patch("/api/sources/fixture", json={"enabled": False}).status_code, 200)
            self.assertEqual(client.post("/api/tasks", json={"sources": ["fixture"]}).status_code, 422)

        with patch.dict(self.main.SOURCES, {"fixture": FixtureSource()}, clear=True), TestClient(self.main.app) as client:
            self.assertTrue((self.data / "cats.db").is_file())
            selected = client.get("/api/assets", params={"view": "selected", "sort": "rating"}).json()["items"]
            self.assertEqual([asset["id"] for asset in selected], [reference["id"], hires["id"]])
            self.assertEqual(selected[0]["card_title"], "布偶圣王")
            self.assertEqual(selected[0]["card_desc"], "蓬松温柔的示范小猫")
            self.assertEqual(selected[0]["card_stats"], {"cuteness": 95, "clinginess": None, "appetite": 80, "chaos": None})
            self.assertEqual(client.get(f"/api/tasks/{task_id}").json()["status"], "completed")
            self.assertFalse(client.get("/api/sources").json()[0]["enabled"])

    def test_full_art_jpeg_and_mixed_formats(self):
        size = (2600, 1800)
        with Image.frombytes("RGB", size, Random(71).randbytes(3 * size[0] * size[1])) as photo:
            draw = ImageDraw.Draw(photo)
            draw.rectangle((0, 0, 300, 300), fill="#cf3952")
            draw.rectangle((2300, 1500, 2599, 1799), fill="#244ec2")
            jpeg = image_bytes(photo, "JPEG", quality=98)
        self.assertGreater(len(jpeg), 3_000_000)
        with TestClient(self.main.app) as client:
            (ur,) = self.import_images(client, [("海报.jpeg", jpeg)], artStyle="full_art", stars=5, status="selected")
            self.assertEqual((ur["artStyle"], ur["hasAlpha"], ur["stars"], ur["original_format"]),
                             ("full_art", False, 5, "JPEG"))
            self.assertIsNone(ur["alpha_path"])
            self.assertEqual(client.get(f"/media/{ur['original_path']}").content, jpeg)

            for field, edge, byte_limit in (("webp_path", 1400, 350_000), ("thumbnail_path", 420, 24_000)):
                content = client.get(f"/media/{ur[field]}").content
                self.assertIn(b"VP8 ", content[:32])
                self.assertLessEqual(len(content), byte_limit)
                with Image.open(BytesIO(content)) as image:
                    self.assertEqual(("WEBP", "RGB"), (image.format, image.mode))
                    self.assertLessEqual(max(image.size), edge)
                    self.assertAlmostEqual(image.width / image.height, size[0] / size[1], delta=0.01)
                    self.assertGreater(image.getpixel((2, 2))[0], 160)
                    self.assertGreater(image.getpixel((image.width - 3, image.height - 3))[2], 150)
                    if field == "webp_path":
                        self.assertGreaterEqual(len(content), 150_000)
                        self.assertEqual(image.size, (ur["processed_width"], ur["processed_height"]))

            with Image.new("RGB", (70, 60), "teal") as solid:
                opaque = [("满版.png", image_bytes(solid)), ("满版.webp", image_bytes(solid, "WEBP"))]
                old_jpeg = image_bytes(solid, "JPEG")
            mixed = self.import_images(client, opaque, artStyle="full_art", rating=4, status="selected")
            self.assertEqual([item["original_format"] for item in mixed], ["PNG", "WEBP"])
            self.assertTrue(all(item["artStyle"] == "full_art" and item["hasAlpha"] is False for item in mixed))
            (legacy,) = self.import_images(client, [("旧调用.jpg", old_jpeg)])
            self.assertEqual(legacy["artStyle"], "full_art")
            self.assertEqual(client.patch(f"/api/assets/{legacy['id']}", json={"status": "selected", "rating": 3}).status_code, 200)

        # Old JPEG rows did not record the display mode explicitly.
        with closing(sqlite3.connect(self.data / "cats.db")) as conn, conn:
            conn.execute("UPDATE assets SET measurements=json_remove(measurements,'$.artStyle','$.hasAlpha') WHERE id=?",
                         (legacy["id"],))
        with TestClient(self.main.app) as client:
            results = client.get("/api/assets", params={"stars": 5, "artStyle": "full_art"}).json()
            self.assertEqual([asset["id"] for asset in results["items"]], [ur["id"]])
            pool = client.get("/integration/v1/pool", headers=self.integration_headers).json()
            self.assertEqual(pool["stars"], [{"stars": 3, "count": 1}, {"stars": 4, "count": 2}, {"stars": 5, "count": 1}])
            for slot in (5, "UR", None):
                response = client.post("/integration/v1/draw", headers=self.integration_headers,
                                       json={"slots": [slot], "exclude_ids": [legacy["id"], *(asset["id"] for asset in mixed)]})
                self.assertEqual(response.status_code, 200)
                (card,) = response.json()["items"]
                self.assertEqual((card["id"], card["stars"], card["artStyle"], card["hasAlpha"]),
                                 (ur["id"], 5, "full_art", False))
                webp = client.get(f"/integration/v1/{card['images']['webp']['path']}", headers=self.integration_headers)
                self.assertEqual(webp.status_code, 200)
                self.assertEqual(webp.headers["content-type"], "image/webp")
            legacy_cards = client.get("/api/assets", params={"stars": 3, "artStyle": "full_art"}).json()["items"]
            self.assertEqual([(item["id"], item["hasAlpha"]) for item in legacy_cards], [(legacy["id"], False)])
            cats, _ = self.export(client, [])
            self.assertTrue(all(cat["artStyle"] == "full_art" and cat["hasAlpha"] is False for cat in cats))

    def test_default_license_only_applies_to_local_sources(self):
        with TestClient(self.main.app) as client:
            (asset,) = self.import_images(client, [("抠图.png", fixtures()[0])], rating=5, status="selected")
            self.assertEqual(asset["sources"][0]["license"], "本地上传授权")

        with closing(sqlite3.connect(self.data / "cats.db")) as conn, conn:
            conn.execute(
                "INSERT INTO asset_sources(asset_id,website,page_url,image_url,author,license,license_url) "
                "VALUES(?,?,?,?,?,?,?)", (asset["id"], "fixture", "", "", "", "", ""),
            )
        with TestClient(self.main.app) as client:
            overview = client.get("/api/overview").json()
            filters = {item["value"]: item["count"] for item in overview["filters"]["licenses"]}
            self.assertEqual(filters, {"本地上传授权": 1, "授权未明确": 1})
            response = client.post("/integration/v1/draw", headers=self.integration_headers,
                                   json={"slots": [5], "licenses": ["本地上传授权"]})
            self.assertEqual(response.status_code, 200)
            sources = response.json()["items"][0]["sources"]
            self.assertEqual([(src["website"], src["license"], src["license_status"]) for src in sources],
                             [("local", "本地上传授权", "declared")])
            eligible = client.post("/integration/v1/availability", headers=self.integration_headers,
                                   json={"ids": [asset["id"]], "license_allowlist": ["本地上传授权"]})
            self.assertEqual(eligible.json(), {"ids": [asset["id"]]})

        with closing(sqlite3.connect(self.data / "cats.db")) as conn, conn:
            conn.execute("DELETE FROM asset_sources WHERE asset_id=? AND website='local'", (asset["id"],))
        with TestClient(self.main.app) as client:
            headers = self.integration_headers
            self.assertEqual(client.get("/integration/v1/pool", headers=headers).json()["total"], 0)
            self.assertEqual(client.post("/integration/v1/draw", headers=headers, json={"slots": [5]}).status_code, 409)
            self.assertEqual(client.post("/integration/v1/availability", headers=headers,
                                         json={"ids": [asset["id"]]}).json(), {"ids": []})
            self.assertEqual(client.get(f"/integration/v1/assets/{asset['id']}/webp", headers=headers).status_code, 404)

    def test_lossy_cutout_webp_preserves_alpha(self):
        size = (1800, 1500)
        with (
            Image.new("RGBA", size) as transparent,
            Image.new("L", size) as mask,
            Image.frombytes("RGB", size, Random(11).randbytes(3 * size[0] * size[1])) as texture,
        ):
            ImageDraw.Draw(mask).ellipse((100, 100, 1700, 1400), fill=245)
            transparent.paste(texture, mask=mask)
            cutout_webp = image_bytes(transparent, "WEBP", lossless=True)
        with TestClient(self.main.app) as client:
            (cutout,) = self.import_images(client, [("抠图.webp", cutout_webp)])
            self.assertEqual((cutout["original_format"], cutout["artStyle"], cutout["hasAlpha"]),
                             ("WEBP", "cutout", True))
            main_aspect = cutout["processed_width"] / cutout["processed_height"]
            for field, edge, byte_limit in (("webp_path", 1200, 350_000), ("thumbnail_path", 420, 24_000)):
                content = client.get(f"/media/{cutout[field]}").content
                self.assertLessEqual(len(content), byte_limit)
                self.assertIn(b"ALPH", content)
                with Image.open(BytesIO(content)) as image:
                    self.assertEqual(image.mode, "RGBA")
                    self.assertLessEqual(max(image.size), edge)
                    self.assertAlmostEqual(image.width / image.height, main_aspect, delta=0.01)
                    self.assertEqual(image.getextrema()[3][0], 0)
                    self.assertGreater(image.getextrema()[3][1], 200)

    def test_card_profile_fields_migration_and_availability_profiles(self):
        png_bytes = fixtures()[0]
        with TestClient(self.main.app) as client:
            (asset,) = self.import_images(
                client,
                [("niveous.png", png_bytes)],
                name="Niveous",
                breed="神",
                rating=5,
                status="selected",
                card_title="雪域猫神",
                card_desc="高冷的黑白猫神，专挑沙发顶俯瞰众生",
                card_stats={"cuteness": 99, "chaos": 18},
            )
            self.assertEqual(asset["card_title"], "雪域猫神")
            self.assertEqual(asset["card_desc"], "高冷的黑白猫神，专挑沙发顶俯瞰众生")
            self.assertEqual(asset["card_stats"], {"cuteness": 99, "clinginess": None, "appetite": None, "chaos": 18})

            # Validation rejects out-of-range or boolean stat values
            self.assertEqual(
                client.patch(f"/api/assets/{asset['id']}", json={"card_stats": {"cuteness": 101}}).status_code,
                422,
            )
            self.assertEqual(
                client.patch(f"/api/assets/{asset['id']}", json={"card_stats": {"cuteness": True}}).status_code,
                422,
            )

            # Partial stat update merges cleanly & supports clearing a single key to null
            patched = client.patch(
                f"/api/assets/{asset['id']}",
                json={"card_stats": {"clinginess": 88, "chaos": None}},
            ).json()
            self.assertEqual(patched["card_stats"], {"cuteness": 99, "clinginess": 88, "appetite": None, "chaos": None})

            # Search q matches card_title and card_desc
            found = client.get("/api/assets", params={"q": "雪域猫神"}).json()
            self.assertEqual([item["id"] for item in found["items"]], [asset["id"]])

            # /integration/v1/draw includes custom cardTitle, cardDesc, compact cardStats
            draw_res = client.post("/integration/v1/draw", headers=self.integration_headers, json={"slots": [5]})
            self.assertEqual(draw_res.status_code, 200)
            (item,) = draw_res.json()["items"]
            self.assertEqual(item["customName"], "Niveous")
            self.assertEqual(item["breed"], "神")
            self.assertEqual(item["cardTitle"], "雪域猫神")
            self.assertEqual(item["cardDesc"], "高冷的黑白猫神，专挑沙发顶俯瞰众生")
            self.assertEqual(item["cardStats"], {"cuteness": 99, "clinginess": 88})
            for removed in ("color", "pose", "tags", "notes"):
                self.assertNotIn(removed, item)

            # Verify legacy SQLite columns (color/pose/notes/rarity/tags) are dropped cleanly on startup migration
            with closing(sqlite3.connect(self.data / "cats.db")) as conn:
                cols = {row[1] for row in conn.execute("PRAGMA table_info(assets)")}
                for removed in ("color", "pose", "notes", "rarity", "tags"):
                    self.assertNotIn(removed, cols)
                for kept in ("card_title", "card_desc", "card_stats"):
                    self.assertIn(kept, cols)

            # /integration/v1/availability preserves exact legacy payload when include_profiles is omitted
            avail_plain = client.post(
                "/integration/v1/availability",
                headers=self.integration_headers,
                json={"ids": [asset["id"]], "license_allowlist": ["本地上传授权"]},
            ).json()
            self.assertEqual(avail_plain, {"ids": [asset["id"]]})

            # /integration/v1/availability with include_profiles=True returns live metadata profiles
            avail_full = client.post(
                "/integration/v1/availability",
                headers=self.integration_headers,
                json={"ids": [asset["id"]], "license_allowlist": ["本地上传授权"], "include_profiles": True},
            ).json()
            self.assertEqual(avail_full["ids"], [asset["id"]])
            prof = avail_full["profiles"][asset["id"]]
            self.assertEqual(prof["name"], "Niveous")
            self.assertEqual(prof["customName"], "Niveous")
            self.assertEqual(prof["breed"], "神")
            self.assertEqual(prof["cardTitle"], "雪域猫神")
            self.assertEqual(prof["cardDesc"], "高冷的黑白猫神，专挑沙发顶俯瞰众生")
            self.assertEqual(prof["cardStats"], {"cuteness": 99, "clinginess": 88})

            # Clearing card_title / card_desc / card_stats back to empty works cleanly
            cleared = client.patch(
                f"/api/assets/{asset['id']}",
                json={"card_title": "", "card_desc": "", "card_stats": None},
            ).json()
            self.assertEqual(cleared["card_title"], "")
            self.assertEqual(cleared["card_desc"], "")
            self.assertEqual(cleared["card_stats"], {"cuteness": None, "clinginess": None, "appetite": None, "chaos": None})

    def test_pixabay_full_art_and_cutout_collection(self):
        from backend.crawlers.base import SourceUnavailable
        from backend.crawlers.pixabay import PixabayCutout, PixabayPhoto
        from backend.services.downloader import redact_url

        self.assertEqual(
            redact_url("https://pixabay.com/api/?key=secret-123&q=cat"),
            "https://pixabay.com/api/?key=***&q=cat",
        )

        # Without API key configured, Pixabay defaults to disabled and fails cleanly.
        with patch.dict(os.environ, {"CAT_PIXABAY_API_KEY": ""}):
            photo_src = PixabayPhoto()
            self.assertFalse(photo_src.enabled_default)
            with self.assertRaises(SourceUnavailable):
                async def consume():
                    async for _ in photo_src.discover(None, ["cat"], 5):
                        pass
                asyncio.run(consume())

        cutout_png = fixtures()[0]
        with Image.new("RGB", (900, 1200), (240, 180, 150)) as rgb:
            ImageDraw.Draw(rgb).ellipse((150, 200, 750, 950), fill=(90, 65, 50))
            full_art_jpg = image_bytes(rgb, "JPEG", quality=90)

        seen_params = []

        class MockPixabayDownloader:
            def __init__(self, **settings):
                self.notices = []

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                pass

            async def get_json(self, url, *, source, concurrency=1, params=None):
                seen_params.append((source, dict(params or {})))
                if source == "pixabay":
                    return {
                        "totalHits": 2,
                        "hits": [
                            {
                                "id": 1001,
                                "pageURL": "https://pixabay.com/photos/dog-1001/",
                                "tags": "golden retriever, dog, park",
                                "largeImageURL": "https://pixabay.com/get/dog.jpg",
                                "imageWidth": 1200,
                                "imageHeight": 900,
                                "user": "DogFan",
                            },
                            {
                                "id": 2002,
                                "pageURL": "https://pixabay.com/photos/ragdoll-cat-2002/",
                                "tags": "ragdoll, cat, fluffy kitten",
                                "largeImageURL": "https://pixabay.com/get/ragdoll.jpg",
                                "imageWidth": 900,
                                "imageHeight": 1200,
                                "user": "CatLens",
                            },
                        ],
                    }
                return {
                    "totalHits": 1,
                    "hits": [
                        {
                            "id": 3003,
                            "pageURL": "https://pixabay.com/illustrations/cat-3003/",
                            "tags": "cute cat, kitten, isolated",
                            "largeImageURL": "https://cdn.pixabay.com/photo/cat-cutout.png",
                            "imageWidth": 800,
                            "imageHeight": 800,
                            "user": "CutoutArt",
                        },
                    ],
                }

            async def download(self, url, destination, **settings):
                destination.write_bytes(full_art_jpg if url.endswith(".jpg") else cutout_png)

        with (
            patch.dict(os.environ, {"CAT_PIXABAY_API_KEY": "test-pixabay-key"}),
            patch("backend.services.tasks.Downloader", MockPixabayDownloader),
            TestClient(self.main.app) as client,
        ):
            sources = {item["id"]: item for item in client.get("/api/sources").json()}
            self.assertTrue(sources["pixabay"]["enabled"])
            self.assertTrue(sources["pixabay_png"]["enabled"])

            task = client.post("/api/tasks", json={
                "sources": ["pixabay", "pixabay_png"],
                "keywords": ["布偶猫"],
                "limit": 4,
            })
            self.assertEqual(task.status_code, 201)
            finished = self.wait_task(client, task.json()["id"], "completed")
            self.assertEqual(finished["accepted"], 2)
            self.assertEqual(finished["failed"], 0)
            self.assertEqual(finished["skipped"], 0)

            items = client.get("/api/assets").json()["items"]
            by_source = {item["sources"][0]["website"]: item for item in items}
            jpg_asset = by_source["pixabay"]
            png_asset = by_source["pixabay_png"]
            self.assertEqual((jpg_asset["artStyle"], jpg_asset["hasAlpha"], jpg_asset["breed"]),
                             ("full_art", False, "ragdoll"))
            self.assertEqual(jpg_asset["sources"][0]["license"], "Pixabay License")
            self.assertEqual((png_asset["artStyle"], png_asset["hasAlpha"]), ("cutout", True))

            # Verify Pixabay License passes MEOWVERSE's PIXABAY allowlist!
            self.assertEqual(client.patch(f"/api/assets/{jpg_asset['id']}", json={"status": "selected", "rating": 5}).status_code, 200)
            draw = client.post("/integration/v1/draw", headers=self.integration_headers,
                               json={"slots": [5], "license_allowlist": ["PIXABAY"]})
            self.assertEqual(draw.status_code, 200)
            self.assertEqual(draw.json()["items"][0]["id"], jpg_asset["id"])
            self.assertEqual(draw.json()["items"][0]["artStyle"], "full_art")
            self.assertTrue(any(p.get("q") == "ragdoll cat" for src, p in seen_params if src == "pixabay"))

    def test_auto_rate_on_select_preserves_manual_stars(self):
        png_a, png_b = fixtures()
        with Image.new("RGB", (60, 60), "orange") as c_img:
            jpg_c = image_bytes(c_img, "JPEG")
        with Image.new("RGB", (60, 60), "navy") as d_img:
            jpg_d = image_bytes(d_img, "JPEG")
        with TestClient(self.main.app) as client:
            (a,) = self.import_images(client, [("a.png", png_a)])
            (b,) = self.import_images(client, [("b.png", png_b)], rating=5)
            # 1. Selecting an unrated asset with auto_rate assigns 1..4 stars
            res_a = client.patch(f"/api/assets/{a['id']}", json={"status": "selected", "auto_rate": True})
            self.assertEqual(res_a.status_code, 200)
            self.assertIn(res_a.json()["rating"], {1, 2, 3, 4})
            # 2. Selecting an already 5-star asset with auto_rate preserves 5 stars
            res_b = client.patch(f"/api/assets/{b['id']}", json={"status": "selected", "auto_rate": True})
            self.assertEqual(res_b.status_code, 200)
            self.assertEqual(res_b.json()["rating"], 5)
            # 3. Batch select auto-rates unrated items and preserves manually rated ones
            self.assertEqual(client.patch(f"/api/assets/{a['id']}", json={"status": "pending", "rating": 0}).status_code, 200)
            self.assertEqual(client.patch(f"/api/assets/{b['id']}", json={"status": "pending", "rating": 5}).status_code, 200)
            batch = client.post("/api/assets/batch", json={
                "ids": [a["id"], b["id"]], "patch": {"status": "selected", "auto_rate": True},
            })
            self.assertEqual(batch.status_code, 200)
            items = {item["id"]: item for item in client.get("/api/assets").json()["items"]}
            self.assertIn(items[a["id"]]["rating"], {1, 2, 3, 4})
            self.assertEqual(items[b["id"]]["rating"], 5)
            # 4. Upload direct-select auto-rates unrated files & respects manual 5-star choice
            (c,) = self.import_images(client, [("c.jpg", jpg_c)], artStyle="full_art", status="selected", rating=0, auto_rate=True)
            (d,) = self.import_images(client, [("d.jpg", jpg_d)], artStyle="full_art", status="selected", rating=5, auto_rate=True)
            self.assertIn(c["rating"], {1, 2, 3, 4})
            self.assertEqual(d["rating"], 5)

    def test_canonical_cat_naming_and_migration(self):
        png_a, png_b = fixtures()
        with TestClient(self.main.app) as client:
            (a,) = self.import_images(client, [("raw-file-01.png", png_a)], status="selected", rating=4)
            (b,) = self.import_images(client, [("custom.png", png_b)], name="米基哈", status="selected", rating=5)
            # Auto-assigned non-empty Chinese name and card_title for unnamed upload; custom values preserved verbatim
            self.assertTrue(a["name"].strip())
            self.assertTrue(a["card_title"].strip())
            self.assertNotEqual(a["name"], "raw-file-01")
            self.assertEqual(b["name"], "米基哈")
            self.assertTrue(b["card_title"].strip())
            self.assertNotEqual(a["name"], b["name"])

            # /api/names/random returns an unused name and a card_title
            rand = client.get("/api/names/random", params={"rating": 5})
            self.assertEqual(rand.status_code, 200)
            self.assertTrue(rand.json()["name"])
            self.assertTrue(rand.json()["card_title"])
            self.assertNotIn(rand.json()["name"], {a["name"], b["name"]})

            # /integration/v1/draw ALWAYS provides canonical customName and cardTitle
            draw = client.post("/integration/v1/draw", headers=self.integration_headers, json={"slots": [4]})
            self.assertEqual(draw.status_code, 200)
            self.assertEqual(draw.json()["items"][0]["customName"], a["name"])
            self.assertEqual(draw.json()["items"][0]["name"], a["name"])
            self.assertEqual(draw.json()["items"][0]["cardTitle"], a["card_title"])

            # Clearing name via PATCH auto-assigns a fresh non-empty name
            cleared = client.patch(f"/api/assets/{a['id']}", json={"name": ""}).json()
            self.assertTrue(cleared["name"].strip())

        # Startup migration backfills blank legacy name & card_title rows while keeping existing values untouched
        with closing(sqlite3.connect(self.data / "cats.db")) as conn, conn:
            conn.execute("UPDATE assets SET name='', card_title='' WHERE id=?", (a["id"],))
        with TestClient(self.main.app) as client:
            items = {item["id"]: item for item in client.get("/api/assets").json()["items"]}
            self.assertTrue(items[a["id"]]["name"].strip())
            self.assertTrue(items[a["id"]]["card_title"].strip())
            self.assertEqual(items[b["id"]]["name"], "米基哈")


if __name__ == "__main__":
    unittest.main()
