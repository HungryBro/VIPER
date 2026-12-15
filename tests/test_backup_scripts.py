"""scripts/backup.sh และ restore.sh กับโฟลเดอร์ uploads (Q249) และ backup-cron.sh (Q259) ใช้ docker ปลอม ไม่แตะฐานจริง"""
import io
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FAKE_DOCKER = """#!/bin/sh
echo "$*" >>"$DOCKER_LOG"
case "$*" in
*pg_dump*) echo "-- dump" ;;
*pg_database*) echo 0 ;;
*) cat >/dev/null ;;
esac
"""


@pytest.fixture
def box(tmp_path):
    docker = tmp_path / "bin" / "docker"
    docker.parent.mkdir()
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    env = dict(
        os.environ,
        PATH=f"{docker.parent}{os.pathsep}{os.environ['PATH']}",
        VIPER_PYTHON=sys.executable,
        DATABASE_URL="postgresql://u:p@localhost/viper_fake",
        VIPER_STORAGE_DIR=str(tmp_path / "storage"),
        N2N_OUT=str(tmp_path / "out"),
        DOCKER_LOG=str(tmp_path / "docker.log"),
    )
    for name in ("storage/a.pdf", "out/uploads/b.png", "out/uploads/c.pt", "out/uploads/d.part",
                 "out/private/e.bin", "out/f.png"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(name)

    def run(script, *args, **extra_env):
        return subprocess.run(["bash", str(ROOT / "scripts" / script), *map(str, args)],
                              cwd=tmp_path, env={**env, **extra_env}, capture_output=True, text=True, stdin=subprocess.DEVNULL)

    return tmp_path, run


def restore(run, archive, *extra):
    return run("restore.sh", archive, "--target-db", "viper_fake", *extra)


def files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def test_uploads_round_trip_without_the_rest_of_outputs(box):
    tmp, run = box
    done = run("backup.sh", tmp / "full.tar.gz")
    assert done.returncode == 0, done.stderr
    assert "uploads_files: 2" in done.stdout
    with tarfile.open(tmp / "full.tar.gz") as tar:
        names = sorted(m.name for m in tar.getmembers() if m.isfile())
    assert names == ["db.sql", "manifest.txt", "storage/a.pdf", "uploads/b.png", "uploads/c.pt"]
    # uploads ใต้ outputs/ ได้ (N2N_OUT ของ test คือ out/)
    (tmp / "out" / "uploads").rename(tmp / "moved")
    done = restore(run, "full.tar.gz", "--target-storage", "new-storage", "--target-uploads", "out/uploads")
    assert done.returncode == 0, done.stderr
    assert files(tmp / "new-storage") == ["a.pdf"]
    assert files(tmp / "out" / "uploads") == ["b.png", "c.pt"]


def test_archive_without_uploads_still_restores(box):
    tmp, run = box
    (tmp / "out" / "uploads").rename(tmp / "moved")
    done = run("backup.sh", tmp / "old.tar.gz")
    assert done.returncode == 0 and "คำเตือน" in done.stdout and "uploads_files: 0" in done.stdout
    done = restore(run, "old.tar.gz", "--target-storage", "new-storage")
    assert done.returncode == 0, done.stderr
    assert "ไม่มี uploads/" in done.stdout


@pytest.mark.parametrize("targets", [
    ["--target-storage", "s"],
    ["--target-storage", "s", "--target-uploads", "moved-in"],
    ["--target-storage", "s", "--target-uploads", "s"],
    ["--target-storage", "s", "--target-uploads", "S/uploads"],
    ["--target-storage", "u/storage", "--target-uploads", "u"],
    ["--target-storage", "out/s", "--target-uploads", "u"],
])
def test_restore_refuses_bad_targets_before_writing(box, targets):
    tmp, run = box
    assert run("backup.sh", tmp / "full.tar.gz").returncode == 0
    (tmp / "moved-in").mkdir()
    (tmp / "moved-in" / "keep").write_text("x")
    (tmp / "docker.log").unlink()
    done = restore(run, "full.tar.gz", *targets)
    assert done.returncode != 0
    assert not (tmp / "docker.log").exists()
    assert not any((tmp / name).exists() for name in ("s", "u", "out/s"))


@pytest.mark.parametrize("name", ["uploads/../x", "/uploads/x", "outputs/x", "uploads"])
def test_restore_refuses_odd_tar_entries(box, name):
    tmp, run = box
    with tarfile.open(tmp / "bad.tar.gz", "w:gz") as tar:
        for member in ("manifest.txt", "db.sql", name):
            info = tarfile.TarInfo(member)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
    done = restore(run, "bad.tar.gz", "--target-storage", "s", "--target-uploads", "u")
    assert done.returncode != 0 and "ไม่รับ" in done.stderr
    assert not (tmp / "docker.log").exists()


def test_backup_refuses_symlink_in_uploads(box):
    tmp, run = box
    (tmp / "out" / "uploads" / "link").symlink_to(tmp / "storage" / "a.pdf")
    done = run("backup.sh", tmp / "full.tar.gz")
    assert done.returncode != 0 and "symlink" in done.stderr
    assert not (tmp / "full.tar.gz").exists()


@pytest.mark.parametrize("extra, container", [
    ({"VIPER_DB_CONTAINER": ""}, "viper_postgres"),
    ({"VIPER_DB_CONTAINER": "viper_prod_postgres"}, "viper_prod_postgres"),
])
def test_both_scripts_use_the_chosen_db_container(box, extra, container):
    tmp, run = box
    assert run("backup.sh", tmp / "full.tar.gz", **extra).returncode == 0
    done = run("restore.sh", "full.tar.gz", "--target-db", "viper_fake", "--target-storage", "s",
               "--target-uploads", "u", **extra)
    assert done.returncode == 0, done.stderr
    calls = (tmp / "docker.log").read_text().splitlines()
    execs = [line.split() for line in calls if line.startswith("exec ")]
    assert execs and all(container in words for words in execs)


def test_cron_backup_keeps_14_days_and_only_its_own_files(box):
    tmp, run = box
    keep = tmp / "backups"
    keep.mkdir()

    def old(name, days):
        (keep / name).write_text("x")
        stamp = time.time() - days * 86400
        os.utime(keep / name, (stamp, stamp))

    old("viper-auto-2000-01-01.tar.gz", 14)
    old("viper-auto-2000-01-02.tar.gz", 13)
    old("viper-before-main-merge.tar.gz", 90)
    old("viper-auto-2000-01-01.tar.gz.bak", 90)
    old("viper-auto-manual.tar.gz", 90)
    done = run("backup-cron.sh", keep)
    assert done.returncode == 0, done.stderr
    today = f"viper-auto-{time.strftime('%Y-%m-%d')}.tar.gz"
    assert sorted(p.name for p in keep.iterdir()) == sorted([
        today, "viper-auto-2000-01-02.tar.gz", "viper-auto-2000-01-01.tar.gz.bak",
        "viper-auto-manual.tar.gz", "viper-before-main-merge.tar.gz",
    ])


def test_cron_backup_deletes_nothing_when_backup_fails(box):
    tmp, run = box
    keep = tmp / "backups"
    keep.mkdir()
    (keep / "viper-auto-2000-01-01.tar.gz").write_text("x")
    os.utime(keep / "viper-auto-2000-01-01.tar.gz", (0, 0))
    (tmp / "out" / "uploads" / "link").symlink_to(tmp / "storage" / "a.pdf")  # backup.sh refuses
    assert run("backup-cron.sh", keep).returncode != 0
    assert (keep / "viper-auto-2000-01-01.tar.gz").exists()
