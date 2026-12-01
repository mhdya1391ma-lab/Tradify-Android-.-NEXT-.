[app]
title = Tradify
package.name = tradify
package.domain = org.tradify
source.dir = .
source.include_exts = py,kv,png,jpg,txt
version = 3.0.0
requirements = python3,kivy==2.3.1
orientation = portrait
fullscreen = 0
android.permissions = INTERNET
android.api = 35
android.minapi = 23
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
