[app]
title = Crosspoints
package.name = smaanalyzer
package.domain = org.thewongphoto
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,json,txt
source.exclude_patterns = *.json,*.txt
source.include_patterns = sma_analyzer/assets/logos/CREDITS.txt,sma_analyzer/assets/fonts/OFL.txt,sma_analyzer/assets/chart-style.json
source.exclude_dirs = tests,scripts,experiments,docs,artifacts,web,web_worker,.venv,.venv-android,.venv-ios,.build-ios,.local,.git,.github,android,ios,bin
version = 0.22.0
icon.filename = sma_analyzer/assets/app-icon.png
icon.adaptive_foreground.filename = sma_analyzer/assets/app-icon-adaptive.png
icon.adaptive_background.filename = sma_analyzer/assets/app-icon-background.png
presplash.filename = android/crosspoints-presplash.png
android.presplash_color = #0d1a2e
# p4a installs generic modules with --no-deps; list the HTTPS dependency closure.
requirements = python3,kivy==2.3.1,pyjnius,openssl,sqlite3,certifi,requests==2.34.2,urllib3==2.8.0,idna==3.20,charset_normalizer==3.5.2,tzdata
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,POST_NOTIFICATIONS,WAKE_LOCK,RECEIVE_BOOT_COMPLETED
# The Android runner overrides these keys. Local builds keep Buildozer's defaults.
android.ant_path =
android.sdk_path =
android.skip_update = False
android.api = 35
android.minapi = 26
android.ndk = 28c
android.archs = arm64-v8a
android.accept_sdk_license = True
android.enable_androidx = True
android.gradle_dependencies = androidx.work:work-runtime:2.10.1
android.add_src = android/src
android.add_resources = android/res
services = Smaalerts:service/alerts.py
p4a.hook = android/p4a_hook.py
android.debug_artifact = apk
android.release_artifact = apk
p4a.branch = v2026.05.09

[buildozer]
log_level = 2
warn_on_root = 1
