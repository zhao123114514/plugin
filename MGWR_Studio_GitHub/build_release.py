#!/usr/bin/env python3
"""Build a QGIS-ready plugin ZIP from the source tree.

The ZIP top level is always ``mgwr_studio/`` so it can be uploaded directly
to plugins.qgis.org or installed with QGIS' "Install from ZIP" action.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGIN = ROOT / "mgwr_studio"
DIST = ROOT / "dist"


def plugin_version() -> str:
    text = (PLUGIN / "metadata.txt").read_text(encoding="utf-8")
    match = re.search(r"^version\s*=\s*(\S+)\s*$", text, re.MULTILINE)
    if not match:
        raise SystemExit("metadata.txt 中没有找到 version 字段")
    return match.group(1)


def main() -> None:
    if not (PLUGIN / "metadata.txt").is_file():
        raise SystemExit(f"插件目录不完整：{PLUGIN}")
    version = plugin_version()
    DIST.mkdir(exist_ok=True)
    output = DIST / f"mgwr_studio_v{version}.zip"
    if output.exists():
        output.unlink()

    count = 0
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PLUGIN.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            relative = path.relative_to(PLUGIN)
            archive.write(path, (Path("mgwr_studio") / relative).as_posix())
            count += 1
    print(f"created {output} ({count} files, {output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
