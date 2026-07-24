"""Test de fumée : vérifie que le package s'importe (remplacé en PR 2)."""

import controller


def test_package_importable():
    assert controller is not None
