"""Юнит-тесты модулей без GUI: python3 -m unittest discover -s tests."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_TMP = tempfile.mkdtemp(prefix="astral-test-")
os.environ["ASTRAL_HOME"] = _TMP

from astral_linux import autostart, converter, rules, runtime_config, util  # noqa: E402
from astral_linux.profiles import ProfileStore  # noqa: E402
from astral_linux.settings import Settings  # noqa: E402


SAMPLE_SUB = """vless://11111111-2222-3333-4444-555555555555@example.com:443?security=reality&sni=example.com&pbk=abc&sid=01&type=tcp&flow=xtls-rprx-vision#VLESS-Reality
trojan://secret@example.com:443?sni=example.com&type=ws&path=%2Fws#Trojan
hysteria2://pass@example.com:443?sni=example.com&obfs=salamander&obfs-password=x#HY2
tuic://uuid:pass@example.com:443?sni=example.com&alpn=h3#TUIC
ss://YWVzLTI1Ni1nY206cGFzcw==@example.com:8388#SS
"""


class RulesTest(unittest.TestCase):
    def test_wildcards(self):
        result = rules.build("*.ru, 192.168.*.*, *ozon*, 10.0.0.0/8, *netcraze.net, *keenetic.pro")
        self.assertIn("DOMAIN-SUFFIX,ru,DIRECT", result)
        self.assertIn("IP-CIDR,192.168.0.0/16,DIRECT,no-resolve", result)
        self.assertIn("DOMAIN-KEYWORD,ozon,DIRECT", result)
        self.assertIn("IP-CIDR,10.0.0.0/8,DIRECT,no-resolve", result)
        self.assertIn("DOMAIN-SUFFIX,netcraze.net,DIRECT", result)
        self.assertIn("DOMAIN-SUFFIX,keenetic.pro,DIRECT", result)

    def test_ignores_urls(self):
        self.assertEqual(rules.build("https://example.com/a, ; "), [])


class ConverterTest(unittest.TestCase):
    def test_links(self):
        res = converter.convert_text(SAMPLE_SUB)
        self.assertEqual(res.proxies, 5)
        self.assertEqual(res.types, ["vless", "trojan", "hysteria2", "tuic", "ss"])
        self.assertIn("proxies:", res.yaml)
        self.assertIn("GEOIP,RU,DIRECT", res.yaml)
        self.assertIn("MATCH,ASTRAL", res.yaml)

    def test_base64_subscription(self):
        import base64

        payload = base64.b64encode(SAMPLE_SUB.encode()).decode()
        res = converter.convert_text(payload)
        self.assertEqual(res.proxies, 5)

    def test_clash_passthrough(self):
        yaml_text = "proxies:\n  - name: a\n    type: ss\n    server: 1.1.1.1\n    port: 1\nrules:\n  - MATCH,DIRECT\n"
        res = converter.convert_text(yaml_text)
        self.assertEqual(res.yaml, yaml_text.strip())
        self.assertEqual(res.types, ["ss"])

    def test_vmess(self):
        import base64
        import json

        payload = {"add": "example.com", "port": "443", "id": "u", "ps": "VM", "net": "ws", "tls": "tls"}
        link = "vmess://" + base64.b64encode(json.dumps(payload).encode()).decode()
        res = converter.convert_text(link)
        self.assertEqual(res.proxies, 1)
        self.assertEqual(res.types, ["vmess"])


class RuntimeConfigTest(unittest.TestCase):
    def _settings(self) -> Settings:
        return Settings(Path(_TMP) / "settings.json")

    def test_local_only(self):
        settings = self._settings()
        profile_yaml = converter.convert_text(SAMPLE_SUB).yaml
        data, info = runtime_config.build_runtime_config(profile_yaml, "file", settings)
        self.assertEqual(data["mixed-port"], settings.get("mixed_port"))
        self.assertFalse(data["allow-lan"])
        self.assertEqual(data["bind-address"], "127.0.0.1")
        self.assertEqual(data["external-controller"], "127.0.0.1:{}".format(settings.get("controller_port")))
        self.assertTrue(data["secret"])
        for removed in ("port", "socks-port", "http-port", "redir-port", "tproxy-port"):
            self.assertNotIn(removed, data)
        self.assertEqual(info.main_group, "ASTRAL")
        rules_list = data["rules"]
        match_index = rules_list.index("MATCH,ASTRAL")
        geoip_index = rules_list.index("GEOIP,RU,DIRECT")
        self.assertLess(geoip_index, match_index)
        # RU-правило не дублируется
        self.assertEqual(rules_list.count("GEOIP,RU,DIRECT"), 1)

    def test_allow_lan(self):
        settings = self._settings()
        settings.set("allow_lan", True)
        profile_yaml = converter.convert_text(SAMPLE_SUB).yaml
        data, _ = runtime_config.build_runtime_config(profile_yaml, "file", settings)
        self.assertTrue(data["allow-lan"])
        self.assertEqual(data["bind-address"], "*")
        self.assertEqual(
            data["external-controller"],
            "127.0.0.1:{}".format(settings.get("controller_port")),
        )
        self.assertEqual(data["mixed-port"], settings.get("mixed_port"))

    def test_vk_profile(self):
        settings = self._settings()
        yaml_text = runtime_config.build_vk_profile(settings, "https://vk.ru/call/join/abc")
        self.assertIn("name: WLB", yaml_text)
        self.assertIn("port: 10808", yaml_text)
        data, info = runtime_config.build_runtime_config(yaml_text, "vk", settings)
        self.assertEqual(info.main_group, "ASTRAL")
        self.assertIn("WLB", info.proxy_names())
        self.assertEqual(data["proxies"][0]["type"], "socks5")


class StoreTest(unittest.TestCase):
    def test_add_text_and_update(self):
        store = ProfileStore(Path(_TMP) / "profiles")
        profile = store.add_text(SAMPLE_SUB, "Тест")
        self.assertEqual(profile.proxies_count, 5)
        self.assertTrue(Path(profile.path).exists())
        vk = store.ensure_vk_profile()
        self.assertEqual(vk.kind, "vk")
        self.assertEqual(store.ensure_vk_profile().id, vk.id)
        store.delete(profile.id)
        self.assertIsNone(store.get(profile.id))
        self.assertFalse(Path(profile.path).exists())


class AutostartTest(unittest.TestCase):
    def test_enable_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            appimage = (Path(tmp) / "Astral-0.2.0-x86_64.AppImage").as_posix()
            Path(appimage).write_text("x", encoding="utf-8")
            env = {"ASTRAL_AUTOSTART_DIR": tmp, "APPIMAGE": appimage}
            with mock.patch.dict(os.environ, env, clear=False):
                self.assertFalse(autostart.is_enabled())
                path = autostart.enable()
                self.assertTrue(path.exists())
                text = path.read_text(encoding="utf-8")
                self.assertIn("[Desktop Entry]", text)
                self.assertIn(f"Exec={appimage} --minimized", text)
                self.assertTrue(autostart.is_enabled())
                autostart.sync(False)
                self.assertFalse(autostart.is_enabled())

    def test_exec_quotes_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            appimage = (Path(tmp) / "My Astral.AppImage").as_posix()
            Path(appimage).write_text("x", encoding="utf-8")
            env = {"ASTRAL_AUTOSTART_DIR": tmp, "APPIMAGE": appimage}
            with mock.patch.dict(os.environ, env, clear=False):
                self.assertIn(f'Exec="{appimage}" --minimized', autostart.desktop_entry())


class UtilTest(unittest.TestCase):
    def test_paths_under_home(self):
        self.assertEqual(util.config_dir(), Path(_TMP) / "config")
        self.assertEqual(util.data_dir(), Path(_TMP) / "data")


if __name__ == "__main__":
    unittest.main()
