import os

PKG = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PKG)
ICONS = os.path.join(ROOT, "Resources", "icons")


def icon(name):
    return os.path.join(ICONS, name)
