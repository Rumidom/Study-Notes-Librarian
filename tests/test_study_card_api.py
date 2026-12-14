from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import app as app_module
import tools


class StudyCardApiTestCase(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.root = self.base / "study_cards"
        self.root.mkdir()

        self._original_cards_dir = tools.STUDY_CARDS_DIR
        tools.STUDY_CARDS_DIR = self.root
        self.addCleanup(self._restore_cards_dir)

    def _restore_cards_dir(self):
        tools.STUDY_CARDS_DIR = self._original_cards_dir

    def write_card(self, relative, content="# Card\n"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def delete(self, payload):
        return self.client.delete("/api/study-card", json=payload)


class ListAndDeleteTests(StudyCardApiTestCase):
    def test_lists_then_deletes_a_card(self):
        self.write_card("Note.md")

        listed = self.client.get("/api/study-cards").get_json()
        self.assertEqual([card["path"] for card in listed["cards"]], ["Note.md"])

        response = self.delete({"path": "Note.md"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        self.assertFalse((self.root / "Note.md").exists())
        self.assertEqual(self.client.get("/api/study-cards").get_json()["cards"], [])

    def test_deletes_a_card_in_a_nested_folder(self):
        self.write_card("sub/Deep Card.md")

        response = self.delete({"path": "sub/Deep Card.md"})

        self.assertEqual(response.status_code, 200)
        self.assertFalse((self.root / "sub" / "Deep Card.md").exists())

    def test_removes_empty_folder_after_last_card_deleted(self):
        self.write_card("Topic/Only.md")

        response = self.delete({"path": "Topic/Only.md"})

        self.assertEqual(response.status_code, 200)
        self.assertFalse((self.root / "Topic").exists())

    def test_keeps_folder_when_other_files_remain(self):
        self.write_card("Topic/One.md")
        self.write_card("Topic/Two.md")

        response = self.delete({"path": "Topic/One.md"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.root / "Topic").is_dir())
        self.assertTrue((self.root / "Topic" / "Two.md").exists())

    def test_keeps_folder_when_subfolder_remains(self):
        self.write_card("Topic/Only.md")
        (self.root / "Topic" / "images").mkdir(parents=True, exist_ok=True)

        response = self.delete({"path": "Topic/Only.md"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.root / "Topic").is_dir())


class DeleteValidationTests(StudyCardApiTestCase):
    def test_rejects_missing_path(self):
        self.assertEqual(self.delete({}).status_code, 400)
        self.assertEqual(self.delete({"path": "   "}).status_code, 400)
        self.assertEqual(self.delete({"path": 5}).status_code, 400)

    def test_rejects_path_traversal(self):
        outside = self.base / "escape.md"
        outside.write_text("# escape\n", encoding="utf-8")

        response = self.delete({"path": "../escape.md"})

        self.assertEqual(response.status_code, 400)
        self.assertTrue(outside.exists())

    def test_rejects_non_markdown_files(self):
        (self.root / "notes.txt").write_text("secret\n", encoding="utf-8")

        self.assertEqual(self.delete({"path": "notes.txt"}).status_code, 404)
        self.assertTrue((self.root / "notes.txt").exists())

    def test_reports_missing_card(self):
        self.assertEqual(self.delete({"path": "Missing.md"}).status_code, 404)


class UploadImageTests(StudyCardApiTestCase):
    def upload(self, name="photo.png", data=b"\x89PNG\r\n", folder=""):
        return self.client.post(
            "/api/study-card-image",
            data={"folder": folder, "file": (io.BytesIO(data), name)},
            content_type="multipart/form-data",
        )

    def test_uploads_to_root_images_folder(self):
        response = self.upload(name="photo.png", data=b"img", folder="")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(
            body["image"],
            {
                "name": "photo.png",
                "folder": "images",
                "path": "images/photo.png",
                "url": "/study_cards/images/photo.png",
            },
        )
        self.assertEqual((self.root / "images" / "photo.png").read_bytes(), b"img")

    def test_uploads_to_nested_card_folder_images(self):
        self.write_card("Topic/Card.md")

        response = self.upload(name="diagram.jpg", data=b"jpg", folder="Topic")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["image"]["folder"], "Topic/images")
        self.assertEqual(body["image"]["path"], "Topic/images/diagram.jpg")
        self.assertTrue((self.root / "Topic" / "images" / "diagram.jpg").is_file())

    def test_creates_images_directory(self):
        self.write_card("Topic/Card.md")
        self.assertFalse((self.root / "Topic" / "images").exists())

        response = self.upload(name="pic.webp", data=b"webp", folder="Topic")

        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.root / "Topic" / "images").is_dir())

    def test_deduplicates_names(self):
        (self.root / "images").mkdir(parents=True)
        (self.root / "images" / "photo.png").write_bytes(b"old")

        response = self.upload(name="photo.png", data=b"new", folder="")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["image"]["name"], "photo-2.png")
        self.assertEqual(body["image"]["path"], "images/photo-2.png")
        self.assertEqual((self.root / "images" / "photo.png").read_bytes(), b"old")
        self.assertEqual((self.root / "images" / "photo-2.png").read_bytes(), b"new")

    def test_sanitizes_filename(self):
        response = self.upload(name="../evil name$.png", data=b"img", folder="")

        self.assertEqual(response.status_code, 200)
        name = response.get_json()["image"]["name"]
        self.assertTrue(name.lower().endswith(".png"))
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        self.assertNotIn("..", name)
        self.assertTrue((self.root / "images" / name).is_file())

    def test_rejects_missing_folder(self):
        response = self.upload(name="photo.png", data=b"img", folder="Nope")

        self.assertEqual(response.status_code, 404)
        self.assertFalse((self.root / "Nope").exists())

    def test_rejects_path_traversal_folder(self):
        outside = self.base / "outside"
        outside.mkdir()
        response = self.upload(name="photo.png", data=b"img", folder="../outside")

        self.assertEqual(response.status_code, 400)
        self.assertFalse((outside / "images").exists())

    def test_rejects_absolute_folder(self):
        response = self.upload(name="photo.png", data=b"img", folder="/tmp")

        self.assertEqual(response.status_code, 400)

    def test_rejects_unsupported_type(self):
        response = self.upload(name="notes.txt", data=b"hello", folder="")

        self.assertEqual(response.status_code, 400)
        self.assertIn("Unsupported image type", response.get_json()["error"])

    def test_rejects_empty_image(self):
        response = self.upload(name="photo.png", data=b"", folder="")

        self.assertEqual(response.status_code, 400)
        self.assertIn("empty", response.get_json()["error"].lower())

    def test_rejects_missing_file(self):
        response = self.client.post(
            "/api/study-card-image",
            data={"folder": ""},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)

    def test_rejects_oversized_image(self):
        # Use the app's configured cap to avoid depending on the exact constant.
        too_big = b"x" * (app_module.MAX_IMAGE_BYTES + 1)
        response = self.upload(name="big.png", data=too_big, folder="")

        self.assertEqual(response.status_code, 413)
        self.assertFalse((self.root / "images" / "big.png").exists())


class ExportTests(StudyCardApiTestCase):
    def test_exports_cards_as_zip(self):
        self.write_card("Note.md")
        self.write_card("sub/Deep Card.md", "# Deep\n")
        (self.root / "sub" / "diagram.bin").write_bytes(b"\x00\x01\x02")
        self.write_card(".hidden/Secret.md")

        response = self.client.get("/api/study-cards/export")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/zip")
        self.assertIn("attachment", response.headers["Content-Disposition"])

        with zipfile.ZipFile(io.BytesIO(response.data)) as bundle:
            names = set(bundle.namelist())
            content = bundle.read("study_cards/sub/Deep Card.md")

        self.assertEqual(
            names,
            {
                "study_cards/Note.md",
                "study_cards/sub/Deep Card.md",
                "study_cards/sub/diagram.bin",
            },
        )
        self.assertEqual(content, b"# Deep\n")

    def test_export_reports_missing_folder(self):
        self.root.rmdir()

        response = self.client.get("/api/study-cards/export")

        self.assertEqual(response.status_code, 404)
        self.assertIn("error", response.get_json())


class ImportTests(StudyCardApiTestCase):
    def make_zip(self, entries):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, content in entries.items():
                if isinstance(content, str):
                    content = content.encode("utf-8")
                bundle.writestr(name, content)
        return buffer.getvalue()

    def post_zip(self, entries, name="cards.zip", **form):
        payload = {"archive": (io.BytesIO(self.make_zip(entries)), name)}
        payload.update(form)
        return self.client.post(
            "/api/study-cards/import", data=payload, content_type="multipart/form-data"
        )

    def test_imports_export_style_archive(self):
        response = self.post_zip(
            {
                "study_cards/Note.md": "# Note\n",
                "study_cards/images/pic.png": b"\x89PNG",
            }
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual((body["cards"], body["images"]), (1, 1))
        self.assertEqual((self.root / "Note.md").read_text(encoding="utf-8"), "# Note\n")
        self.assertEqual((self.root / "images" / "pic.png").read_bytes(), b"\x89PNG")

    def test_imports_plain_archive_with_folders(self):
        response = self.post_zip(
            {
                "Topic/Card.md": "# Card\n",
                "Topic/images/diagram.webp": b"webp",
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.root / "Topic" / "Card.md").is_file())
        self.assertTrue((self.root / "Topic" / "images" / "diagram.webp").is_file())

    def test_skips_hidden_and_macos_entries(self):
        response = self.post_zip(
            {
                ".DS_Store": b"junk",
                "__MACOSX/._Note.md": b"junk",
                "Note.md": "# Note\n",
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["cards"], 1)
        self.assertFalse((self.root / ".DS_Store").exists())
        self.assertFalse((self.root / "__MACOSX").exists())

    def test_rejects_other_file_types_without_writing(self):
        response = self.post_zip({"Note.md": "# Note\n", "notes.txt": "secret\n"})

        self.assertEqual(response.status_code, 400)
        self.assertIn("notes.txt", response.get_json()["error"])
        self.assertFalse((self.root / "Note.md").exists())

    def test_rejects_path_traversal(self):
        outside = self.base / "escape.md"
        response = self.post_zip({"study_cards/../../escape.md": "# escape\n"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(outside.exists())

    def test_rejects_symbolic_links(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as bundle:
            info = zipfile.ZipInfo("link.md")
            info.external_attr = (0o120777 << 16)
            bundle.writestr(info, "Note.md")

        response = self.client.post(
            "/api/study-cards/import",
            data={"archive": (io.BytesIO(buffer.getvalue()), "cards.zip")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("symbolic link", response.get_json()["error"].lower())

    def test_rejects_invalid_zip(self):
        response = self.client.post(
            "/api/study-cards/import",
            data={"archive": (io.BytesIO(b"not a zip"), "cards.zip")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse((self.root / "not a zip").exists())

    def test_rejects_archive_without_cards_or_images(self):
        response = self.post_zip({"folder/": b""})

        self.assertEqual(response.status_code, 400)

    def test_reports_conflicts_and_overwrites_when_asked(self):
        self.write_card("Note.md", "# Old\n")

        response = self.post_zip({"study_cards/Note.md": "# New\n"})

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["conflicts"], ["Note.md"])
        self.assertEqual((self.root / "Note.md").read_text(encoding="utf-8"), "# Old\n")

        retry = self.post_zip({"study_cards/Note.md": "# New\n"}, overwrite="1")

        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.get_json()["replaced"], 1)
        self.assertEqual((self.root / "Note.md").read_text(encoding="utf-8"), "# New\n")

    def test_rejects_non_zip_upload(self):
        response = self.client.post(
            "/api/study-cards/import",
            data={"archive": (io.BytesIO(b"hello"), "cards.tar")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("zip", response.get_json()["error"].lower())


class ImageListTests(StudyCardApiTestCase):
    def test_lists_images_recursively_and_skips_other_files(self):
        (self.root / "Topic" / "images").mkdir(parents=True)
        (self.root / "Topic" / "images" / "a.PNG").write_bytes(b"png")
        (self.root / "Topic" / "photo.jpg").write_bytes(b"jpg")
        self.write_card("Topic/Card.md")
        (self.root / "Topic" / "notes.txt").write_text("nope\n", encoding="utf-8")
        (self.root / ".hidden").mkdir()
        (self.root / ".hidden" / "secret.png").write_bytes(b"png")

        response = self.client.get("/api/study-cards/images")

        self.assertEqual(response.status_code, 200)
        images = response.get_json()["images"]
        self.assertEqual(
            [image["path"] for image in images],
            ["Topic/images/a.PNG", "Topic/photo.jpg"],
        )
        self.assertEqual(images[0]["folder"], "Topic/images")
        self.assertEqual(images[0]["url"], "/study_cards/Topic/images/a.PNG")

    def test_lists_no_images_when_folder_missing(self):
        self.root.rmdir()

        response = self.client.get("/api/study-cards/images")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["images"], [])


class SaveCardTests(StudyCardApiTestCase):
    def save(self, content="# Card\n", name="Note.md", folder=""):
        return self.client.post(
            "/api/study-card",
            json={"content": content, "name": name, "folder": folder},
        )

    def test_creates_missing_folder_when_saving(self):
        response = self.save(content="# Hi\n", name="Note.md", folder="New Folder")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["name"], "Note.md")
        self.assertTrue((self.root / "New Folder" / "Note.md").is_file())
        self.assertEqual(
            (self.root / "New Folder" / "Note.md").read_text(encoding="utf-8"),
            "# Hi\n",
        )

    def test_creates_nested_missing_folder_when_saving(self):
        response = self.save(content="# Nested\n", name="Deep.md", folder="A/B")

        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.root / "A" / "B" / "Deep.md").is_file())

    def test_rejects_invalid_folder(self):
        response = self.save(content="# Hi\n", name="Note.md", folder="../outside")
        self.assertEqual(response.status_code, 400)
        self.assertFalse((self.root.parent / "outside").exists())


class DeleteImageTests(StudyCardApiTestCase):
    def delete_image(self, payload):
        return self.client.delete("/api/study-card-image", json=payload)

    def test_deletes_an_image(self):
        path = self.root / "Topic" / "images" / "a.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"png")

        response = self.delete_image({"path": "Topic/images/a.png"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        self.assertFalse(path.exists())

    def test_removes_empty_images_and_parent_folder_when_no_cards_remain(self):
        path = self.root / "Topic" / "images" / "a.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"png")

        response = self.delete_image({"path": "Topic/images/a.png"})

        self.assertEqual(response.status_code, 200)
        self.assertFalse((self.root / "Topic" / "images").exists())
        self.assertFalse((self.root / "Topic").exists())

    def test_removes_empty_images_folder_but_keeps_parent_with_cards(self):
        path = self.root / "Topic" / "images" / "a.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"png")
        self.write_card("Topic/Card.md")

        response = self.delete_image({"path": "Topic/images/a.png"})

        self.assertEqual(response.status_code, 200)
        self.assertFalse((self.root / "Topic" / "images").exists())
        self.assertTrue((self.root / "Topic").is_dir())
        self.assertTrue((self.root / "Topic" / "Card.md").is_file())

    def test_removes_empty_root_images_folder(self):
        path = self.root / "images" / "a.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"png")

        response = self.delete_image({"path": "images/a.png"})

        self.assertEqual(response.status_code, 200)
        self.assertFalse((self.root / "images").exists())
        self.assertTrue(self.root.is_dir())

    def test_rejects_missing_path(self):
        self.assertEqual(self.delete_image({}).status_code, 400)
        self.assertEqual(self.delete_image({"path": "   "}).status_code, 400)
        self.assertEqual(self.delete_image({"path": 5}).status_code, 400)

    def test_rejects_path_traversal(self):
        outside = self.base / "escape.png"
        outside.write_bytes(b"png")

        response = self.delete_image({"path": "../escape.png"})

        self.assertEqual(response.status_code, 400)
        self.assertTrue(outside.exists())

    def test_rejects_non_image_files(self):
        self.write_card("Note.md")

        response = self.delete_image({"path": "Note.md"})

        self.assertEqual(response.status_code, 404)
        self.assertTrue((self.root / "Note.md").exists())

    def test_reports_missing_image(self):
        self.assertEqual(self.delete_image({"path": "missing.png"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
