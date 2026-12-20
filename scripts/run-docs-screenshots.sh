#!/bin/bash
# Runs inside the emulator job: install the APK, tidy the status bar, walk every feature.
set -x
adb install -r Aurum-x86_64-test.apk
# Clean, consistent status bar for documentation screenshots.
adb shell settings put global sysui_demo_allowed 1
adb shell am broadcast -a com.android.systemui.demo -e command enter
adb shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm 0941
adb shell am broadcast -a com.android.systemui.demo -e command battery -e level 100 -e plugged false
adb shell am broadcast -a com.android.systemui.demo -e command network -e wifi show -e level 4
adb shell am broadcast -a com.android.systemui.demo -e command network -e mobile show -e level 4 -e datatype 4g
adb shell am broadcast -a com.android.systemui.demo -e command notifications -e visible false
adb logcat -c
python3 scripts/docs-screenshots.py shots
adb logcat -d -b crash > shots/crash.txt
adb logcat -d > shots/logcat.txt
exit 0
