"""Build the allowlisted Linux release from a clean checkout."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from updates import GUI_FILES, LINUX


def build(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name in GUI_FILES + ("requirements.txt", "install.sh", "install-gui.sh",
                                 "cxs.fish", "README.md", "README.ru.md", "SECURITY.md",
                                 "CHANGELOG.md", "docs/preview.png", "docs/preview-en.png"):
            archive.write(Path(__file__).parent / name, name)


if __name__ == "__main__":
    build(Path("dist") / LINUX)
