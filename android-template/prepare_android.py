#!/usr/bin/env python3
"""Configure generated Capacitor Android project with 柯罗量化 icons, splash, theme, and LAN cleartext support."""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path
from PIL import Image


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("Usage: prepare_android.py <repo_root> <cap_project_dir>")

    repo_root = Path(sys.argv[1]).resolve()
    cap_dir = Path(sys.argv[2]).resolve()
    android_dir = cap_dir / "android"
    app_main = android_dir / "app" / "src" / "main"
    res_dir = app_main / "res"

    # 1. Copy network_security_config.xml
    xml_dir = res_dir / "xml"
    xml_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        repo_root / "android-template" / "network_security_config.xml",
        xml_dir / "network_security_config.xml",
    )

    # 2. Patch AndroidManifest.xml (cleartext + networkSecurityConfig + ACCESS_NETWORK_STATE)
    manifest_path = app_main / "AndroidManifest.xml"
    manifest = manifest_path.read_text(encoding="utf-8")
    if "ACCESS_NETWORK_STATE" not in manifest:
        manifest = manifest.replace(
            "<uses-permission android:name=\"android.permission.INTERNET\" />",
            "<uses-permission android:name=\"android.permission.INTERNET\" />\n"
            "    <uses-permission android:name=\"android.permission.ACCESS_NETWORK_STATE\" />",
        )
    if "android:usesCleartextTraffic" not in manifest:
        manifest = manifest.replace(
            "<application",
            "<application\n        android:usesCleartextTraffic=\"true\"\n        android:networkSecurityConfig=\"@xml/network_security_config\"",
            1,
        )
    manifest_path.write_text(manifest, encoding="utf-8")

    # 3. Ensure strings.xml displays 柯罗量化
    strings_path = res_dir / "values" / "strings.xml"
    if strings_path.exists():
        stxt = strings_path.read_text(encoding="utf-8")
        stxt = re.sub(r"<string name=\"app_name\">.*?</string>", "<string name=\"app_name\">柯罗量化</string>", stxt)
        stxt = re.sub(r"<string name=\"title_activity_main\">.*?</string>", "<string name=\"title_activity_main\">柯罗量化</string>", stxt)
        strings_path.write_text(stxt, encoding="utf-8")

    # 4. Deep-blue brand colors & dark splash background in colors.xml / ic_launcher_background.xml
    values_dir = res_dir / "values"
    colors_path = values_dir / "colors.xml"
    colors_path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <color name="colorPrimary">#2246B5</color>\n'
        '    <color name="colorPrimaryDark">#162D7A</color>\n'
        '    <color name="colorAccent">#3AC79B</color>\n'
        '    <color name="ic_launcher_background">#2246B5</color>\n'
        "</resources>\n",
        encoding="utf-8",
    )
    bg_xml = values_dir / "ic_launcher_background.xml"
    if bg_xml.exists():
        bg_xml.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<resources>\n"
            '    <color name="ic_launcher_background">#2246B5</color>\n'
            "</resources>\n",
            encoding="utf-8",
        )

    # 5. Generate crisp mipmap launcher icons & adaptive foregrounds from 1024px masters
    icon_src = repo_root / "icons" / "icon-1024.png"
    fg_src = repo_root / "icons" / "icon-foreground-1024.png"
    splash_src = repo_root / "icons" / "splash-1080x1920.png"

    if icon_src.exists():
        master = Image.open(icon_src).convert("RGBA")
        fg_master = Image.open(fg_src).convert("RGBA") if fg_src.exists() else master
        densities = {
            "mipmap-mdpi": (48, 108),
            "mipmap-hdpi": (72, 162),
            "mipmap-xhdpi": (96, 216),
            "mipmap-xxhdpi": (144, 324),
            "mipmap-xxxhdpi": (192, 432),
        }
        for folder, (sz_ic, sz_fg) in densities.items():
            d = res_dir / folder
            d.mkdir(parents=True, exist_ok=True)
            resized = master.resize((sz_ic, sz_ic), Image.Resampling.LANCZOS)
            resized.save(d / "ic_launcher.png", "PNG", optimize=True)
            resized.save(d / "ic_launcher_round.png", "PNG", optimize=True)
            fg_resized = fg_master.resize((sz_fg, sz_fg), Image.Resampling.LANCZOS)
            fg_resized.save(d / "ic_launcher_foreground.png", "PNG", optimize=True)

    # Replace Capacitor default splash drawables with deep-blue 柯罗量化 splash
    if splash_src.exists():
        sp_img = Image.open(splash_src).convert("RGB")
        for existing in res_dir.rglob("splash.png"):
            with Image.open(existing) as ex_im:
                target_sz = ex_im.size
            sp_img.resize(target_sz, Image.Resampling.LANCZOS).save(existing, "PNG", optimize=True)
        draw_dir = res_dir / "drawable"
        draw_dir.mkdir(parents=True, exist_ok=True)
        sp_img.resize((720, 1280), Image.Resampling.LANCZOS).save(draw_dir / "splash.png", "PNG", optimize=True)

    # 6. Bump versionCode using GITHUB_RUN_NUMBER for clean upgrades
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER") or "1")
    gradle_path = android_dir / "app" / "build.gradle"
    if gradle_path.exists():
        gtxt = gradle_path.read_text(encoding="utf-8")
        gtxt = re.sub(r"versionCode\s+\d+", f"versionCode {max(1, run_num)}", gtxt, count=1)
        gtxt = re.sub(r'versionName\s+"[^"]+"', 'versionName "1.0.0"', gtxt, count=1)
        gradle_path.write_text(gtxt, encoding="utf-8")

    print("ANDROID_PROJECT_PREPARED_OK")


if __name__ == "__main__":
    main()
