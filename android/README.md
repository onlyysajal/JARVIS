# SUKUNA Android — Wake Word App

Native Android app (`com.sajal.sukuna`) that keeps listening in the background via a persistent microphone foreground service and wakes up immediately when you say **"Wake up SUKUNA"** (also matches `"SUKUNA wake up"`, `"Hey SUKUNA"`, and common Indian-English/Hinglish STT variants).

## What It Does
- **Always-on Wake Listener (`WakeWordService.kt`):** Runs with `foregroundServiceType="microphone"` and ongoing notification controls (`Pause` / `Resume` / `Stop`).
- **Wake Action:** Plays `res/raw/sukuna_wake.wav`, pulses the screen on over lockscreen, brings `MainActivity` to the front, and speaks `"Kya hukum hai Sajal Sir?"` (deep pitch `0.78`, `en-IN` TTS).
- **Two Reply Modes (configured inside `CONFIG`):**
  1. **PC SUKUNA Server** — connects to your desktop `dashboard/server.py` (`http://<pc-ip>:8000` + 6-char session key).
  2. **Phone-Standalone Gemini Mode** — optional Gemini API key stored privately on device (`MODE_PRIVATE`, `allowBackup="false"`).
- **Boot Resume (`BootReceiver.kt`):** Automatically restarts after reboot when enabled.

## Prerequisites on This PC
- **Already present:** `D:\Android\Sdk` (`platforms`: `android-34`–`37.0`, `build-tools`: `35.0.0`, `36.0.0`, `adb.exe`), Gradle caches (`9.5.0`, `9.8.2`), `debug.keystore`.
- **Missing to compile the APK:** **JDK 17** (`java`/`javac`). Install once via:
  ```powershell
  winget install EclipseAdoptium.Temurin.17.JDK
  ```
- **Env note:** Your Windows User `ANDROID_HOME` currently contains stray text (`D:\Android\Sdk\n Copy SDK path`). `android\local.properties` already uses clean `sdk.dir=D:\\Android\\Sdk`.

## Build & Install APK
Once JDK 17 is installed, run from `d:\Developer\Mark-LIV-main\android`:
```powershell
$env:JAVA_HOME = (Get-ChildItem "C:\Program Files\Eclipse Adoptium\jdk-17*" | Select-Object -First 1).FullName
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
gradle assembleDebug
adb install -r app\build\outputs\apk\debug\app-debug.apk
```
*(Or open `d:\Developer\Mark-LIV-main\android` directly in Android Studio and press Run.)*

## First Launch Setup on Phone
1. Open **SUKUNA**, tap **START LISTENER**, and grant **Microphone** + **Notification** permissions.
2. Tap **ALLOW UNRESTRICTED BACKGROUND (BATTERY)** so Android doesn't kill the listener when idle.
3. Optional: tap **CONFIG** to pair with your PC SUKUNA dashboard URL + 6-char key or enter a Gemini API key.
4. Say **"Wake up SUKUNA"** — SUKUNA wakes up, greets you, and listens for your command.
