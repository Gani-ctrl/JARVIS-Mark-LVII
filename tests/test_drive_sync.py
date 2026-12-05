"""Offline unit tests for core.drive_sync and plugins.google_drive."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core import drive_sync
from plugins import google_drive


class TestDriveSyncHelpers(unittest.TestCase):
    def test_parse_folder_ids_handles_urls_and_raw_ids(self):
        raw = (
            "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp\n"
            "  2XyZ_987-654  \n"
            "https://drive.google.com/drive/u/0/folders/3QwErTyUiOp?usp=sharing"
        )
        self.assertEqual(
            drive_sync.parse_folder_ids(raw),
            ["1AbCdEfGhIjKlMnOp", "2XyZ_987-654", "3QwErTyUiOp"],
        )

    def test_export_mime_mapping(self):
        self.assertEqual(
            drive_sync.GOOGLE_EXPORT_MIME["application/vnd.google-apps.document"],
            ("text/plain", ".txt"),
        )
        self.assertEqual(
            drive_sync.GOOGLE_EXPORT_MIME["application/vnd.google-apps.spreadsheet"],
            ("text/csv", ".csv"),
        )
        self.assertEqual(
            drive_sync.GOOGLE_EXPORT_MIME["application/vnd.google-apps.presentation"],
            ("text/plain", ".txt"),
        )

    def test_diff_changes_new_modified_unchanged_deleted(self):
        folder_ids = {"folder_1"}
        manifest = {
            "f_mod": {"name": "a.pdf", "modifiedTime": "t1", "md5Checksum": "m1"},
            "f_same": {"name": "b.pdf", "modifiedTime": "t1", "md5Checksum": "m1"},
            "f_del": {"name": "c.pdf", "modifiedTime": "t1", "md5Checksum": "m1"},
        }
        changes = [
            {
                "fileId": "f_new",
                "removed": False,
                "file": {
                    "id": "f_new",
                    "name": "new.txt",
                    "parents": ["folder_1"],
                    "modifiedTime": "t2",
                    "md5Checksum": "m2",
                },
            },
            {
                "fileId": "f_mod",
                "removed": False,
                "file": {
                    "id": "f_mod",
                    "name": "a.pdf",
                    "parents": ["folder_1"],
                    "modifiedTime": "t2",
                    "md5Checksum": "m2",
                },
            },
            {
                "fileId": "f_same",
                "removed": False,
                "file": {
                    "id": "f_same",
                    "name": "b.pdf",
                    "parents": ["folder_1"],
                    "modifiedTime": "t1",
                    "md5Checksum": "m1",
                },
            },
            {"fileId": "f_del", "removed": True, "file": {}},
            {
                "fileId": "f_out_of_scope",
                "removed": False,
                "file": {"id": "f_out_of_scope", "name": "x.txt", "parents": ["other"]},
            },
        ]
        todo = drive_sync._diff_changes(changes, manifest, folder_ids)
        self.assertEqual([f["id"] for f in todo["new"]], ["f_new"])
        self.assertEqual([f["id"] for f in todo["modified"]], ["f_mod"])
        self.assertEqual([f["id"] for f in todo["deleted"]], ["f_del"])

    def test_sync_saves_page_token_before_fetch_and_handles_410(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            call_order = []

            mock_svc = MagicMock()
            mock_svc.changes().list.side_effect = RuntimeError("HttpError 410: StartPageToken expired")
            mock_svc.changes().getStartPageToken().execute.return_value = {"startPageToken": "tok_new"}
            mock_svc.files().list().execute.return_value = {"files": [], "nextPageToken": None}

            with (
                patch.object(drive_sync, "_build_service", return_value=mock_svc),
                patch.object(drive_sync, "_load_page_token", return_value="tok_old"),
                patch.object(
                    drive_sync,
                    "_save_page_token",
                    side_effect=lambda t: call_order.append(("save_token", t)),
                ),
                patch.object(drive_sync, "get_cache_dir", return_value=tmp_path),
                patch.object(
                    drive_sync.config_manager,
                    "get_plugin_config",
                    return_value={"folder_ids": ["folder_1"], "max_file_mb": 20},
                ),
            ):
                res = drive_sync.sync()

            self.assertEqual(res["mode"], "full")
            self.assertEqual(call_order[0], ("save_token", "tok_new"))


class TestGoogleDrivePlugin(unittest.TestCase):
    def test_run_status_never_raises(self):
        with patch.object(
            drive_sync,
            "status",
            return_value={"connected": False, "folders": [], "cached_files": 0, "has_page_token": False},
        ):
            out = google_drive.run({"action": "status"}, player=None)
        self.assertIn("not connected", out)

    def test_run_unknown_action(self):
        out = google_drive.run({"action": "invalid_xyz"}, player=None)
        self.assertIn("Unknown", out)


if __name__ == "__main__":
    unittest.main()
