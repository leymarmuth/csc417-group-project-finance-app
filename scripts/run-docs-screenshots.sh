#!/bin/bash
# Boots a Pixel 6 emulator WITH a hardware keyboard (so the soft keyboard never covers
# the UI), installs the APK, tidies the status bar and walks through every feature.
set -x
export PATH=$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH
IMG="system-images;android-34;google_apis;x86_64"
yes | sdkmanager --licenses > /dev/null
sdkmanager "$IMG" "emulator" "platform-tools" > /dev/null
echo no | avdmanager create avd -n docs -k "$IMG" -d pixel_6 --force
CFG=~/.android/avd/docs.avd/config.ini
sed -i '/^hw.keyboard/d;/^hw.ramSize/d;/^disk.dataPartition.size/d' $CFG
printf 'hw.keyboard=yes\nhw.ramSize=4096\ndisk.dataPartition.size=6G\n' >> $CFG
nohup emulator -avd docs -no-window -gpu swiftshader_indirect -noaudio -no-boot-anim -camera-back none -no-snapshot > emulator.log 2>&1 &
adb wait-for-device
for i in $(seq 1 90); do [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = "1" ] && break; sleep 5; done
sleep 15
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb shell settings put secure show_ime_with_hard_keyboard 0
adb shell input keyevent 82
adb install -r Aurum-x86_64-test.apk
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
cp emulator.log shots/ 2>/dev/null
exit 0
