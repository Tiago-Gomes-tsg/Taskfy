from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QApplication

from taskfy.core.security.secrets import SecretStore
from taskfy.link.identity import load_identity
from taskfy.ui.components.widgets import ElidedLabel, button
from taskfy.ui.utils import outside

windows = pytest.mark.skipif(sys.platform != "win32", reason="A proteção é do Windows.")


def _as_before(folder):
    """The two keys in an earlier format."""
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import serialization

    store = SecretStore(folder)
    identity = load_identity(folder, store)
    store.set_secret("conta", "segredo")
    key = store._key(Fernet.generate_key)
    (folder / "taskfy_secret.key").write_bytes(key)
    private = serialization.load_pem_private_key(identity.key_path.read_bytes(), identity.key_password.encode())
    identity.key_path.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    store.delete_secret("link.key_password")
    return key, identity


@windows
def test_the_keys_of_an_older_version_are_locked_and_nothing_is_lost(tmp_path):
    key, before = _as_before(tmp_path)
    store = SecretStore(tmp_path)
    assert store.get_secret("conta") == "segredo"
    after = load_identity(tmp_path, store)
    assert (after.device_id, after.fingerprint) == (before.device_id, before.fingerprint)
    kept = (tmp_path / "taskfy_secret.key").read_bytes()
    assert key not in kept and kept.startswith(b"dpapi:")
    assert b"ENCRYPTED" in after.key_path.read_bytes()
    assert load_identity(tmp_path, SecretStore(tmp_path)) == after


@windows
def test_a_copy_of_the_folder_opens_nothing_for_another_user(tmp_path):
    store = SecretStore(tmp_path)
    store.set_secret("conta", "segredo")
    path = tmp_path / "taskfy_secret.key"
    kept = path.read_text()
    path.write_text(kept[:-12] + "AAAAAAAAAAA=")  # Windows refuses it, as it does with the key of another user.
    copied = SecretStore(tmp_path)
    assert copied.get_secret("conta") is None
    copied.set_secret("outra", "nova")
    assert SecretStore(tmp_path).get_secret("outra") == "nova"
    assert len(list(tmp_path.glob("taskfy_secret.key.outro-usuario*"))) == 1


def test_tags_from_outside_are_shown_and_not_obeyed():
    app = QApplication.instance() or QApplication([])
    text = "<img src='file://servidor/pasta/x.png'>\nOi & tchau"
    shown = outside.plain_tip(text)
    assert shown.startswith("<span>&lt;img") and "&amp; tchau" in shown
    assert outside.plain_tip("Volume") == "Volume"
    line = ElidedLabel(text)
    line.resize(20, 20)
    line.show()
    app.processEvents()
    assert line.toolTip() and "<img" not in line.toolTip()
    assert "<img" not in button("", lambda: None, "close", tooltip=f"Abrir {text}").toolTip()
    line.close()


def test_only_pages_are_opened(monkeypatch):
    opened = []
    monkeypatch.setattr(outside.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    for address in ("file:///C:/x.exe", r"\\servidor\x", "ms-settings:", "javascript:1", "", "https://a.test/", "http://b.test/"):
        outside.open_site(address)
    assert opened == ["https://a.test/", "http://b.test/"]
