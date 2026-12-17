"""scripts/renew-cert.sh (Q282): ตรวจค่าที่รับเข้า และ token ไม่หลุดไปอยู่ในบรรทัดคำสั่ง docker ใช้ docker ปลอม"""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "renew-cert.sh"
TOKEN = "0123abcd-0123-4567-89ab-0123456789ab"
DOMAIN = "viper-test.duckdns.org"
# docker ปลอม: จดอาร์กิวเมนต์ จดว่าได้ token ทาง env ไหม แล้ววางใบรับรองที่ lego จะสร้าง
FAKE_DOCKER = """#!/bin/sh
echo "$*" >>"$DOCKER_LOG"
[ "$DUCKDNS_TOKEN" = "$EXPECT_TOKEN" ] && echo token-env-ok >>"$DOCKER_LOG"
mkdir -p "$VIPER_CERT_HOME/lego/certificates"
cp "$TEST_CERT" "$VIPER_CERT_HOME/lego/certificates/$VIPER_DOMAIN.crt"
"""


@pytest.fixture
def env(tmp_path):
    docker = tmp_path / "bin" / "docker"
    docker.parent.mkdir()
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    cert = tmp_path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={DOMAIN}",
         "-keyout", str(tmp_path / "key.pem"), "-out", str(cert)],
        check=True, capture_output=True,
    )
    home = tmp_path / "cert-home"
    home.mkdir()
    (home / "duckdns-token").write_text(TOKEN)
    e = dict(os.environ, PATH=f"{docker.parent}{os.pathsep}{os.environ['PATH']}", VIPER_CERT_HOME=str(home),
             DOCKER_LOG=str(tmp_path / "docker.log"), EXPECT_TOKEN=TOKEN, TEST_CERT=str(cert))
    e.pop("VIPER_DOMAIN", None)
    e.pop("VIPER_VM", None)
    return e


def run(env, *args, **extra):
    return subprocess.run([str(SCRIPT), *args], env={**env, **extra}, capture_output=True, text=True)


def test_usage_without_command(env):
    r = run(env)
    assert r.returncode == 1 and "token|get|push|status" in r.stderr


@pytest.mark.parametrize("domain", [None, "viper.example.com", "a.duckdns.org;rm -rf /", "Viper.duckdns.org"])
def test_get_rejects_missing_or_bad_domain(env, domain):
    extra = {} if domain is None else {"VIPER_DOMAIN": domain}
    r = run(env, "get", **extra)
    assert r.returncode == 1 and "VIPER_DOMAIN" in r.stderr
    assert not Path(env["DOCKER_LOG"]).exists()


def test_push_needs_vm(env):
    r = run(env, "push", VIPER_DOMAIN=DOMAIN)
    assert r.returncode == 1 and "VIPER_VM" in r.stderr


def test_get_passes_token_by_env_not_argument(env):
    r = run(env, "get", VIPER_DOMAIN=DOMAIN)
    assert r.returncode == 0, r.stderr
    log = Path(env["DOCKER_LOG"]).read_text()
    assert "token-env-ok" in log
    assert TOKEN not in log
    assert f"--domains {DOMAIN}" in log and "--dns duckdns" in log
    assert TOKEN not in r.stdout + r.stderr


def test_get_without_token_stops(env):
    os.remove(Path(env["VIPER_CERT_HOME"]) / "duckdns-token")
    r = run(env, "get", VIPER_DOMAIN=DOMAIN)
    assert r.returncode == 1 and "token" in r.stderr
