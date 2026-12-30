#!/usr/bin/env python3
"""Configure generated Capacitor Android project with 柯罗量化 icons, splash, LAN cleartext, version, and native AppUpdaterPlugin."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from PIL import Image

MAIN_ACTIVITY_JAVA = """package com.keloquant.app;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(AppUpdaterPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
"""

APP_UPDATER_PLUGIN_JAVA = """package com.keloquant.app;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import androidx.core.content.FileProvider;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

@CapacitorPlugin(name = "AppUpdater")
public class AppUpdaterPlugin extends Plugin {
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final AtomicBoolean downloading = new AtomicBoolean(false);
    private volatile boolean cancelRequested = false;

    private File getApkFile() {
        File dir = new File(getContext().getCacheDir(), "updates");
        if (!dir.exists()) {
            dir.mkdirs();
        }
        return new File(dir, "kelo-quant-update.apk");
    }

    private boolean canInstallApk() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            return getContext().getPackageManager().canRequestPackageInstalls();
        }
        return true;
    }

    private boolean isValidApkFile(File f) {
        if (f == null || !f.exists() || f.length() < 500_000L) {
            return false;
        }
        byte[] header = new byte[4];
        try (FileInputStream fis = new FileInputStream(f)) {
            int n = fis.read(header);
            return n == 4
                    && header[0] == 0x50
                    && header[1] == 0x4B
                    && header[2] == 0x03
                    && header[3] == 0x04;
        } catch (Exception ignored) {
            return false;
        }
    }

    private void emitProgress(String phase, int percent, long downloadedBytes, long totalBytes, String message) {
        JSObject data = new JSObject();
        data.put("phase", phase);
        data.put("percent", percent);
        data.put("downloadedBytes", downloadedBytes);
        data.put("totalBytes", totalBytes);
        if (message != null) {
            data.put("message", message);
        }
        notifyListeners("downloadProgress", data);
    }

    private void launchInstaller(File apkFile) {
        Context ctx = getContext();
        Uri apkUri = FileProvider.getUriForFile(ctx, ctx.getPackageName() + ".fileprovider", apkFile);
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(apkUri, "application/vnd.android.package-archive");
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        ctx.startActivity(intent);
    }

    @SuppressWarnings("deprecation")
    @PluginMethod
    public void getAppInfo(PluginCall call) {
        try {
            Context ctx = getContext();
            PackageManager pm = ctx.getPackageManager();
            PackageInfo pInfo = pm.getPackageInfo(ctx.getPackageName(), 0);
            long versionCode = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                    ? pInfo.getLongVersionCode()
                    : (long) pInfo.versionCode;
            JSObject ret = new JSObject();
            ret.put("versionName", pInfo.versionName != null ? pInfo.versionName : "1.0.0");
            ret.put("versionCode", versionCode);
            ret.put("packageName", ctx.getPackageName());
            ret.put("canInstallPackages", canInstallApk());
            ret.put("downloadedApkReady", isValidApkFile(getApkFile()));
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("读取应用版本信息失败: " + e.getMessage(), e);
        }
    }

    @PluginMethod
    public void cancelDownload(PluginCall call) {
        cancelRequested = true;
        call.resolve();
    }

    @PluginMethod
    public void openUnknownSourcesSettings(PluginCall call) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                Intent intent = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getContext().getPackageName())
                );
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                getContext().startActivity(intent);
            }
            call.resolve();
        } catch (Exception e) {
            call.reject("无法打开安装权限设置页: " + e.getMessage(), e);
        }
    }

    @PluginMethod
    public void openExternalUrl(PluginCall call) {
        String url = call.getString("url", "");
        if (url == null || !(url.startsWith("https://") || url.startsWith("http://"))) {
            call.reject("无效的下载地址");
            return;
        }
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            getContext().startActivity(intent);
            call.resolve();
        } catch (Exception e) {
            call.reject("无法打开浏览器下载: " + e.getMessage(), e);
        }
    }

    @PluginMethod
    public void installDownloaded(PluginCall call) {
        File apkFile = getApkFile();
        if (!isValidApkFile(apkFile)) {
            call.reject("未找到已下载的安装包，请重新下载");
            return;
        }
        if (!canInstallApk()) {
            JSObject ret = new JSObject();
            ret.put("status", "need_permission");
            ret.put("apkReady", true);
            call.resolve(ret);
            return;
        }
        try {
            launchInstaller(apkFile);
            JSObject ret = new JSObject();
            ret.put("status", "installing");
            ret.put("apkReady", true);
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("调起系统安装器失败: " + e.getMessage(), e);
        }
    }

    private HttpURLConnection openWithRedirects(String rawUrl) throws Exception {
        String current = rawUrl;
        for (int hops = 0; hops < 8; hops++) {
            URL url = new URL(current);
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(15_000);
            conn.setReadTimeout(30_000);
            conn.setRequestProperty("User-Agent", "KeloQuant-Android-Updater/1.1");
            conn.setRequestProperty("Accept", "application/octet-stream,application/vnd.android.package-archive,*/*");
            int code = conn.getResponseCode();
            if (code == HttpURLConnection.HTTP_MOVED_PERM
                    || code == HttpURLConnection.HTTP_MOVED_TEMP
                    || code == HttpURLConnection.HTTP_SEE_OTHER
                    || code == 307
                    || code == 308) {
                String loc = conn.getHeaderField("Location");
                conn.disconnect();
                if (loc == null || loc.isEmpty()) {
                    throw new Exception("重定向响应缺少目标地址 (HTTP " + code + ")");
                }
                current = new URL(url, loc).toString();
                continue;
            }
            if (code != HttpURLConnection.HTTP_OK) {
                conn.disconnect();
                throw new Exception("下载服务器返回 HTTP " + code);
            }
            return conn;
        }
        throw new Exception("下载地址重定向次数过多");
    }

    @PluginMethod
    public void downloadAndInstall(PluginCall call) {
        final String urlStr = call.getString("url", "");
        final String expectedSha256 = call.getString("expectedSha256", "");
        if (urlStr == null || !urlStr.startsWith("https://")) {
            call.reject("仅支持 HTTPS 安装包下载地址");
            return;
        }
        if (!downloading.compareAndSet(false, true)) {
            call.reject("已有下载任务正在进行中");
            return;
        }
        cancelRequested = false;

        executor.execute(() -> {
            HttpURLConnection conn = null;
            File targetApk = getApkFile();
            File partFile = new File(targetApk.getParentFile(), "kelo-quant-update.apk.part");
            try {
                emitProgress("connecting", 0, 0, 0, "正在连接下载服务器...");
                conn = openWithRedirects(urlStr);
                long total = conn.getContentLengthLong();
                long downloaded = 0L;
                long lastEmitTs = 0L;
                int lastPct = -1;
                MessageDigest digest = MessageDigest.getInstance("SHA-256");

                if (partFile.exists()) {
                    partFile.delete();
                }

                try (InputStream in = new BufferedInputStream(conn.getInputStream(), 16_384);
                     FileOutputStream out = new FileOutputStream(partFile)) {
                    byte[] buf = new byte[16_384];
                    int read;
                    while ((read = in.read(buf)) != -1) {
                        if (cancelRequested) {
                            partFile.delete();
                            emitProgress("cancelled", 0, downloaded, total, "已取消下载");
                            JSObject ret = new JSObject();
                            ret.put("status", "cancelled");
                            call.resolve(ret);
                            return;
                        }
                        out.write(buf, 0, read);
                        digest.update(buf, 0, read);
                        downloaded += read;
                        long now = System.currentTimeMillis();
                        int pct = total > 0 ? (int) Math.min(99, (downloaded * 100L) / total) : 0;
                        if (now - lastEmitTs >= 180 || pct >= lastPct + 2) {
                            lastEmitTs = now;
                            lastPct = pct;
                            emitProgress("downloading", pct, downloaded, total, null);
                        }
                    }
                    out.flush();
                }

                if (!isValidApkFile(partFile)) {
                    partFile.delete();
                    throw new Exception("下载的文件不是有效的安卓安装包，请改用浏览器下载");
                }
                if (expectedSha256 != null && expectedSha256.trim().length() == 64) {
                    byte[] hashBytes = digest.digest();
                    StringBuilder hex = new StringBuilder(64);
                    for (byte b : hashBytes) {
                        hex.append(String.format("%02x", b & 0xff));
                    }
                    if (!hex.toString().equalsIgnoreCase(expectedSha256.trim())) {
                        partFile.delete();
                        throw new Exception("安装包校验失败（SHA-256 不一致），请重试或改用浏览器下载");
                    }
                }
                if (targetApk.exists()) {
                    targetApk.delete();
                }
                if (!partFile.renameTo(targetApk)) {
                    throw new Exception("保存安装包失败");
                }

                emitProgress("downloaded", 100, targetApk.length(), targetApk.length(), "下载完成，准备安装");

                if (!canInstallApk()) {
                    JSObject ret = new JSObject();
                    ret.put("status", "need_permission");
                    ret.put("apkReady", true);
                    ret.put("sizeBytes", targetApk.length());
                    call.resolve(ret);
                    return;
                }

                launchInstaller(targetApk);
                JSObject ret = new JSObject();
                ret.put("status", "installing");
                ret.put("apkReady", true);
                ret.put("sizeBytes", targetApk.length());
                call.resolve(ret);
            } catch (Exception e) {
                if (partFile.exists()) {
                    partFile.delete();
                }
                emitProgress("error", 0, 0, 0, e.getMessage());
                call.reject("下载安装失败: " + e.getMessage(), e);
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
                downloading.set(false);
            }
        });
    }
}
"""


def read_release_meta(repo_root: Path) -> tuple[str, int]:
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER") or "1")
    for candidate in (
        repo_root / "android-template" / "release-meta.json",
        repo_root / "version.json",
        repo_root / "app-version.json",
    ):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                ver = str(data.get("version") or "1.0.0").strip()
                bld = int(data.get("build") or 1)
                return ver, max(bld, run_num, 1)
            except Exception:
                pass
    return "1.0.0", max(1, run_num)


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("Usage: prepare_android.py <repo_root> <cap_project_dir>")

    repo_root = Path(sys.argv[1]).resolve()
    cap_dir = Path(sys.argv[2]).resolve()
    android_dir = cap_dir / "android"
    app_main = android_dir / "app" / "src" / "main"
    res_dir = app_main / "res"

    # 1. Copy network_security_config.xml & ensure file_paths.xml allows FileProvider on cache/updates/
    xml_dir = res_dir / "xml"
    xml_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        repo_root / "android-template" / "network_security_config.xml",
        xml_dir / "network_security_config.xml",
    )
    file_paths_xml = xml_dir / "file_paths.xml"
    file_paths_xml.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<paths xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <external-path name="my_images" path="." />\n'
        '    <cache-path name="apk_updates" path="updates/" />\n'
        '    <external-cache-path name="ext_apk_updates" path="updates/" />\n'
        "</paths>\n",
        encoding="utf-8",
    )

    # 2. Patch AndroidManifest.xml (cleartext + networkSecurityConfig + ACCESS_NETWORK_STATE + REQUEST_INSTALL_PACKAGES)
    manifest_path = app_main / "AndroidManifest.xml"
    manifest = manifest_path.read_text(encoding="utf-8")
    extra_perms = []
    if "ACCESS_NETWORK_STATE" not in manifest:
        extra_perms.append('    <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />')
    if "REQUEST_INSTALL_PACKAGES" not in manifest:
        extra_perms.append('    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />')
    if extra_perms:
        manifest = manifest.replace(
            '<uses-permission android:name="android.permission.INTERNET" />',
            '<uses-permission android:name="android.permission.INTERNET" />\n' + "\n".join(extra_perms),
        )
    if "android:usesCleartextTraffic" not in manifest:
        manifest = manifest.replace(
            "<application",
            '<application\n        android:usesCleartextTraffic="true"\n        android:networkSecurityConfig="@xml/network_security_config"',
            1,
        )
    manifest_path.write_text(manifest, encoding="utf-8")

    # 3. Inject native AppUpdaterPlugin.java and register it in MainActivity.java
    java_pkg_dir = app_main / "java" / "com" / "keloquant" / "app"
    java_pkg_dir.mkdir(parents=True, exist_ok=True)
    (java_pkg_dir / "MainActivity.java").write_text(MAIN_ACTIVITY_JAVA, encoding="utf-8")
    (java_pkg_dir / "AppUpdaterPlugin.java").write_text(APP_UPDATER_PLUGIN_JAVA, encoding="utf-8")

    # Keep plugin methods safe if R8/ProGuard is ever enabled
    proguard_path = android_dir / "app" / "proguard-rules.pro"
    if proguard_path.exists():
        ptxt = proguard_path.read_text(encoding="utf-8")
        if "AppUpdaterPlugin" not in ptxt:
            proguard_path.write_text(
                ptxt + "\n-keep class com.keloquant.app.AppUpdaterPlugin { *; }\n",
                encoding="utf-8",
            )

    # 4. Ensure strings.xml displays 柯罗量化
    strings_path = res_dir / "values" / "strings.xml"
    if strings_path.exists():
        stxt = strings_path.read_text(encoding="utf-8")
        stxt = re.sub(r"<string name=\"app_name\">.*?</string>", "<string name=\"app_name\">柯罗量化</string>", stxt)
        stxt = re.sub(r"<string name=\"title_activity_main\">.*?</string>", "<string name=\"title_activity_main\">柯罗量化</string>", stxt)
        strings_path.write_text(stxt, encoding="utf-8")

    # 5. Deep-blue brand colors & dark splash background in colors.xml / ic_launcher_background.xml
    values_dir = res_dir / "values"
    colors_path = values_dir / "colors.xml"
    colors_path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <color name="colorPrimary">#2246B5</color>\n'
        '    <color name="colorPrimaryDark">#162D7A</color>\n'
        '    <color name="colorAccent">#3AC79B</color>\n'
        "</resources>\n",
        encoding="utf-8",
    )
    bg_xml = values_dir / "ic_launcher_background.xml"
    bg_xml.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <color name="ic_launcher_background">#2246B5</color>\n'
        "</resources>\n",
        encoding="utf-8",
    )

    # 6. Generate crisp mipmap launcher icons & adaptive foregrounds from 1024px masters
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

    # 7. Sync versionName & strictly-increasing versionCode from release-meta.json
    ver_name, ver_code = read_release_meta(repo_root)
    gradle_path = android_dir / "app" / "build.gradle"
    if gradle_path.exists():
        gtxt = gradle_path.read_text(encoding="utf-8")
        gtxt = re.sub(r"versionCode\s+\d+", f"versionCode {ver_code}", gtxt, count=1)
        gtxt = re.sub(r'versionName\s+"[^"]+"', f'versionName "{ver_name}"', gtxt, count=1)
        gradle_path.write_text(gtxt, encoding="utf-8")

    print(f"ANDROID_PROJECT_PREPARED_OK version={ver_name} versionCode={ver_code}")


if __name__ == "__main__":
    main()
