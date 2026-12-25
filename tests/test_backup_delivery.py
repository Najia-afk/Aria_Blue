import subprocess
import tempfile
import unittest
from pathlib import Path


class BackupDeliveryTest(unittest.TestCase):
    def test_retention_requires_verified_delivery_and_unmount(self):
        script = Path(__file__).resolve().parents[1] / "scripts/aria_backup.sh"
        # Run a relocated copy so neither the production .env nor SMB mounts are used.
        source = script.read_text().replace("/tmp/aria_nas_backup.", "$HOME/aria_nas_backup.")
        for mode in ("mount_failure", "copy_failure", "corrupt", "busy", "hold", "keep_all", "success"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "scripts").mkdir()
                (root / "aria_memories").mkdir()
                (root / "aria_memories/test.txt").write_text("memory fixture")
                target = root / "scripts/aria_backup.sh"
                target.write_text(source)
                old = root / "aria_vault/backups/postgres_daily/20260101_031500"
                old.mkdir(parents=True)
                partial = old.parent / "20260102_031500"
                partial.mkdir()
                (partial / "aria_warehouse.sql.gz").write_bytes(b"partial")
                if mode != "hold":
                    (old.parent / ".restore-approved").touch()
                for name in ("postgres_globals", "postgres_all_databases", "aria_warehouse",
                             "aria_data_schema", "aria_engine_schema", "litellm_schema"):
                    (old / f"{name}.sql.gz").write_bytes(b"fixture")
                (old / "aria_export.json").write_text("{}")
                subprocess.run(["touch", "-t", "202601010315", old], check=True)
                result = subprocess.run(
                    ["bash", "-c", """
                    docker() { echo fixture; }
                    mount_smbfs() { test "$mode" != mount_failure; }
                    umount() { test "$mode" != busy; }
                    rsync() {
                        [ "$mode" != copy_failure ] || return 1
                        command rsync "$@" || return 1
                        if [ "$mode" = corrupt ]; then
                            echo changed > "${4}/aria_export.json"
                        fi
                    }
                    set -e
                    (source scripts/aria_backup.sh)
                    docker() { echo "Unexpected DB access from NAS job" >&2; return 1; }
                    source scripts/aria_backup.sh --nas-only
                    """],
                    cwd=root, capture_output=True, text=True,
                    env={"HOME": tmp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "mode": mode,
                         "NAS_BACKUP_ENABLED": "true", "NAS_BACKUP_PASSWORD": "fixture",
                         "ARIA_BACKUP_RETAIN_ALL": "true" if mode in ("keep_all", "corrupt") else "false",
                         "NAS_BACKUP_HOST": "fixture.invalid", "NAS_BACKUP_SHARE": "fixture",
                         "NAS_BACKUP_USER": "fixture"},
                )
                failed = mode not in ("success", "hold", "keep_all")
                self.assertEqual(result.returncode, int(failed), result.stderr)
                if mode != "mount_failure":
                    self.assertIn("incomplete run 20260102_031500", result.stderr)
                self.assertTrue((partial / "aria_warehouse.sql.gz").exists())
                self.assertEqual(old.exists(), mode != "success")
                self.assertTrue((old.parent / "latest/aria_warehouse.sql.gz").is_file())
                self.assertTrue((old.parent / "latest/aria_memories.tar.gz").is_file())
                if failed:
                    self.assertIn("retaining local runs", result.stderr)
                    # A hash-verified copy keeps its marker even if the unmount then fails.
                    self.assertEqual((old / ".nas-verified").exists(), mode == "busy")
                    self.assertEqual(len(list(old.glob("[!.]*"))), 7)
                if mode in ("hold", "keep_all"):
                    self.assertTrue((old / ".nas-verified").is_file())
                if mode == "keep_all":
                    self.assertTrue((old.parent / ".restore-approved").is_file())
                    self.assertEqual(len(list(old.glob("[!.]*"))), 7)

    def test_with_a_public_key_only_its_owner_opens_the_settings(self):
        script = Path(__file__).resolve().parents[1] / "scripts/aria_backup.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("scripts", "aria_memories", "stacks/brain", "aria_vault"):
                (root / folder).mkdir(parents=True)
            (root / "scripts/aria_backup.sh").write_text(script.read_text())
            (root / "stacks/brain/.env").write_text("SOME_TOKEN=fixture-value\n")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=test", "-days", "2",
                            "-keyout", "private.pem", "-out", "aria_vault/backup_public.pem"],
                           cwd=root, check=True, capture_output=True)
            subprocess.run(["bash", "-c", "docker() { echo fixture; }; set -e; source scripts/aria_backup.sh"], cwd=root, check=True,
                           capture_output=True, env={"HOME": tmp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"})

            latest = root / "aria_vault/backups/postgres_daily/latest"
            self.assertFalse((latest / "private_config.tar.gz").exists())
            self.assertNotIn(b"fixture-value", (latest / "private_config.tar.gz.enc").read_bytes())
            opened = subprocess.run(
                "openssl smime -decrypt -inform DER -inkey private.pem -in "
                "aria_vault/backups/postgres_daily/latest/private_config.tar.gz.enc | tar -xzO stacks/brain/.env",
                shell=True, cwd=root, check=True, capture_output=True)
            self.assertEqual(opened.stdout, b"SOME_TOKEN=fixture-value\n")
