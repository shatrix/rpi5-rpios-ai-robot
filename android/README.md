# Shatrox Android Companion App

Native Android app for monitoring, controlling, diagnosing, pairing, and
live-view teleoperation of the Shatrox robot over a certificate-pinned HTTPS
local API.

- Package: `dev.shatrox.robot`
- Stack: Kotlin, Jetpack Compose, Material 3, Retrofit/OkHttp,
  kotlinx.serialization, DataStore, Android Keystore, CameraX + ZXing.
- SDK levels: minSdk 26, compileSdk 36, targetSdk 36.
- Theme: dark and light Shatrox brand themes with System/Light/Dark
  preference.
- Documentation: [../docs/ANDROID_APP.md](../docs/ANDROID_APP.md) and
  [../docs/plans/ANDROID_APP_PLAN.md](../docs/plans/ANDROID_APP_PLAN.md).

## Build and test

```bash
export ANDROID_HOME=/path/to/Android/Sdk
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export JAVA_HOME=/path/to/jdk-21

./gradlew --no-daemon :app:testDebugUnitTest
./gradlew --no-daemon :app:lintDebug
./gradlew --no-daemon :app:assembleDebug :app:assembleDebugAndroidTest

adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am instrument -w -e class dev.shatrox.robot.UiScreensTest \
  dev.shatrox.robot.test/androidx.test.runner.AndroidJUnitRunner
```

The robot API is installed by repo setup step 08 as `shatrox-api.service`.
