import os
import tempfile
import tomllib
import unittest
from pathlib import Path

from codex_provider_switch.core import (
    Provider,
    Registry,
    apply_provider,
    current_provider,
    doctor,
)


def make_provider(name="gemini"):
    return Provider(
        name=name,
        base_url="http://127.0.0.1:4000/v1",
        model="gemini-3.8-flash",
        env_key="LITELLM_MASTER_KEY",
    )


class RegistryTest(unittest.TestCase):
    def test_add_get_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Registry(Path(tmp))
            reg.add(make_provider())
            self.assertEqual(reg.get("gemini").model, "gemini-3.8-flash")
            with self.assertRaises(ValueError):
                reg.add(make_provider())
            reg.add(make_provider(), overwrite=True)
            reg.remove("gemini")
            with self.assertRaises(ValueError):
                reg.get("gemini")

    def test_validation(self):
        with self.assertRaises(ValueError):
            Provider(name="bad name!", base_url="https://x", model="m").validate()
        with self.assertRaises(ValueError):
            Provider(name="ok", base_url="ftp://x", model="m").validate()
        with self.assertRaises(ValueError):
            Provider(name="ok", base_url="https://x", model="m", env_key="1BAD").validate()


class ApplyTest(unittest.TestCase):
    def test_switch_preserves_user_config_and_backs_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.toml"
            config.write_text('approval_policy = "on-request"\n\n[mcp_servers.demo]\ncommand = "demo"\n')
            backup = apply_provider(make_provider(), config)
            self.assertIsNotNone(backup)
            self.assertTrue(backup.exists())
            data = tomllib.loads(config.read_text())
            self.assertEqual(data["model_provider"], "gemini")
            self.assertEqual(data["approval_policy"], "on-request")
            self.assertEqual(data["mcp_servers"]["demo"]["command"], "demo")
            self.assertEqual(
                data["model_providers"]["gemini"]["env_key"], "LITELLM_MASTER_KEY"
            )
            self.assertEqual(current_provider(config), "gemini")

    def test_switching_twice_replaces_managed_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.toml"
            apply_provider(make_provider("gemini"), config)
            other = Provider(name="jarvis", base_url="https://example.com/v1", model="gpt-5")
            apply_provider(other, config)
            text = config.read_text()
            self.assertEqual(text.count("model_provider ="), 1)
            self.assertNotIn("gemini", text)
            self.assertEqual(current_provider(config), "jarvis")
            tomllib.loads(text)  # still valid TOML

    def test_doctor_never_prints_secret(self):
        os.environ["LITELLM_MASTER_KEY"] = "sk-super-secret"
        try:
            output = "\n".join(doctor(make_provider()))
        finally:
            del os.environ["LITELLM_MASTER_KEY"]
        self.assertNotIn("sk-super-secret", output)
        self.assertIn("set", output)


if __name__ == "__main__":
    unittest.main()
