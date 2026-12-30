package com.sajal.sukuna

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.BatteryManager
import android.provider.AlarmClock
import android.provider.ContactsContract
import android.provider.Settings
import android.view.KeyEvent
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Full native Android device-control toolset mirroring desktop SUKUNA capabilities.
 * Called directly by Gemini Live (`Algenib`) function calls and text commands.
 */
object AndroidTools {

    fun geminiToolDeclarations(): JSONArray {
        return JSONArray().put(
            JSONObject().put(
                "functionDeclarations",
                JSONArray()
                    .put(fn("open_app", "Open any installed Android app by name (WhatsApp, YouTube, Instagram, Chrome, Spotify, Camera, Settings, Maps, etc.).",
                        props("app_name" to prop("STRING", "App name to open")), listOf("app_name")))
                    .put(fn("call_contact", "Call a contact by name or phone number.",
                        props("target" to prop("STRING", "Contact name or phone number")), listOf("target")))
                    .put(fn("send_whatsapp", "Open WhatsApp chat with a contact/number and pre-fill message.",
                        props("target" to prop("STRING", "Contact name or phone number"), "message" to prop("STRING", "Message text")), listOf("target", "message")))
                    .put(fn("send_sms", "Open SMS app pre-filled to a contact/number.",
                        props("target" to prop("STRING", "Contact name or phone number"), "message" to prop("STRING", "Message text")), listOf("target", "message")))
                    .put(fn("set_volume", "Set Android media, ring, or alarm volume percentage (0-100).",
                        props("percent" to prop("INTEGER", "Volume 0 to 100"), "stream" to prop("STRING", "media | ring | alarm")), listOf("percent")))
                    .put(fn("set_flashlight", "Turn phone flashlight torch ON or OFF.",
                        props("enabled" to prop("BOOLEAN", "true for ON, false for OFF")), listOf("enabled")))
                    .put(fn("set_brightness", "Set screen brightness percentage (0-100) if Write Settings permission is granted.",
                        props("percent" to prop("INTEGER", "Brightness 0 to 100")), listOf("percent")))
                    .put(fn("open_settings", "Open Android system settings screen (wifi, bluetooth, sound, display, battery, accessibility, location, apps, airplane, main).",
                        props("section" to prop("STRING", "Settings section name")), listOf("section")))
                    .put(fn("play_media", "Play/search music or video on YouTube/Spotify, or control playback (pause, resume, next, previous).",
                        props("query" to prop("STRING", "Song/video query or control word"), "app" to prop("STRING", "youtube | spotify | any")), listOf("query")))
                    .put(fn("set_alarm", "Set an alarm on the phone.",
                        props("hour" to prop("INTEGER", "24-hour 0..23"), "minute" to prop("INTEGER", "0..59"), "label" to prop("STRING", "Optional alarm label")), listOf("hour", "minute")))
                    .put(fn("set_timer", "Start a countdown timer in seconds.",
                        props("seconds" to prop("INTEGER", "Duration in seconds"), "label" to prop("STRING", "Optional timer label")), listOf("seconds")))
                    .put(fn("open_url", "Open a website URL or search query in the Android browser.",
                        props("target" to prop("STRING", "Full URL or search query")), listOf("target")))
                    .put(fn("get_device_status", "Return real battery %, charging status, Wi-Fi state, volume, time, and accessibility status.",
                        JSONObject(), emptyList()))
                    .put(fn("screen_action", "Control the Android screen using Accessibility (home, back, recents, notifications, quick_settings, screenshot, read_screen, list_buttons, click_text, clear_text, press_enter, scroll_down, scroll_up).",
                        props("action" to prop("STRING", "Screen action name"), "text" to prop("STRING", "Button text for click_text")), listOf("action")))
                    .put(fn("type_text", "Type text into the currently focused or named Android input field (search bar, message box, etc.).",
                        props("text" to prop("STRING", "Text to type"), "field" to prop("STRING", "Optional field hint/label"), "press_enter" to prop("BOOLEAN", "Press Enter/Search after typing")), listOf("text")))
                    .put(fn("tap_screen", "Tap an exact position on the Android screen by percentage coordinates (0-100). Use list_buttons or see_screen first!",
                        props("x_percent" to prop("NUMBER", "Horizontal position 0..100"), "y_percent" to prop("NUMBER", "Vertical position 0..100")), listOf("x_percent", "y_percent")))
                    .put(fn("see_camera", "Capture a live photo from the phone camera and see what is in front of it.",
                        props("facing" to prop("STRING", "back | front"), "question" to prop("STRING", "What to look for or answer")), emptyList()))
                    .put(fn("see_screen", "Capture the current Android phone screen as an image so you can visually see it and answer or tap accurately.",
                        props("question" to prop("STRING", "What to look for on the screen")), emptyList()))
                    .put(fn("pc_command", "Forward a command to the paired Windows PC SUKUNA assistant.",
                        props("command" to prop("STRING", "Command to send to PC SUKUNA")), listOf("command")))
            )
        )
    }

    private fun prop(type: String, desc: String): JSONObject =
        JSONObject().put("type", type).put("description", desc)

    private fun props(vararg pairs: Pair<String, JSONObject>): JSONObject {
        val o = JSONObject()
        for ((k, v) in pairs) o.put(k, v)
        return o
    }

    private fun fn(name: String, desc: String, properties: JSONObject, required: List<String>): JSONObject {
        val params = JSONObject().put("type", "OBJECT").put("properties", properties)
        if (required.isNotEmpty()) params.put("required", JSONArray(required))
        return JSONObject().put("name", name).put("description", desc).put("parameters", params)
    }

    fun execute(
        ctx: Context,
        name: String,
        args: JSONObject,
        onImageReady: ((ByteArray, String) -> Unit)? = null,
    ): JSONObject {
        return try {
            val result = when (name.trim().lowercase()) {
                "open_app" -> openApp(ctx, args.optString("app_name"))
                "call_contact" -> callContact(ctx, args.optString("target"))
                "send_whatsapp" -> sendWhatsApp(ctx, args.optString("target"), args.optString("message"))
                "send_sms" -> sendSms(ctx, args.optString("target"), args.optString("message"))
                "set_volume" -> setVolume(ctx, args.optInt("percent", 50), args.optString("stream", "media"))
                "set_flashlight" -> setFlashlight(ctx, args.optBoolean("enabled", true))
                "set_brightness" -> setBrightness(ctx, args.optInt("percent", 50))
                "open_settings" -> openSettings(ctx, args.optString("section", "main"))
                "play_media" -> playMedia(ctx, args.optString("query"), args.optString("app", "youtube"))
                "set_alarm" -> setAlarm(ctx, args.optInt("hour", 7), args.optInt("minute", 0), args.optString("label", "SUKUNA Alarm"))
                "set_timer" -> setTimer(ctx, args.optInt("seconds", 60), args.optString("label", "SUKUNA Timer"))
                "open_url" -> openUrl(ctx, args.optString("target"))
                "get_device_status" -> deviceStatus(ctx)
                "screen_action" -> screenAction(ctx, args.optString("action"), args.optString("text"))
                "type_text" -> typeTextAction(args.optString("text"), args.optString("field"), args.optBoolean("press_enter", false))
                "tap_screen" -> tapScreenAction(args.optDouble("x_percent", 50.0), args.optDouble("y_percent", 50.0))
                "see_camera" -> seeCameraAction(ctx, args.optString("facing", "back"), args.optString("question"), onImageReady)
                "see_screen" -> seeScreenAction(args.optString("question"), onImageReady)
                "pc_command" -> forwardToPc(ctx, args.optString("command"))
                else -> "Unknown Android tool: $name"
            }
            JSONObject().put("ok", true).put("result", result)
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", e.message ?: "Tool error")
        }
    }

    private fun openApp(ctx: Context, rawName: String): String {
        val q = rawName.trim().lowercase()
        if (q.isEmpty()) return "Provide an app name."
        val pm = ctx.packageManager
        val mainIntent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = pm.queryIntentActivities(mainIntent, 0)
        var bestPkg: String? = null
        var bestLabel = ""
        var bestScore = 0
        for (ri in apps) {
            val label = ri.loadLabel(pm).toString()
            val ll = label.lowercase()
            val pkg = ri.activityInfo.packageName
            val score = when {
                ll == q -> 100
                ll.startsWith(q) -> 80
                ll.contains(q) -> 60
                pkg.lowercase().contains(q.replace(" ", "")) -> 45
                else -> 0
            }
            if (score > bestScore) {
                bestScore = score
                bestPkg = pkg
                bestLabel = label
            }
        }
        if (bestPkg == null) return "App '$rawName' not found on this phone."
        val launch = pm.getLaunchIntentForPackage(bestPkg)
            ?: return "Could not launch '$bestLabel'."
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(launch)
        return "Opened $bestLabel."
    }

    private fun resolvePhone(ctx: Context, target: String): String? {
        val trimmed = target.trim()
        val digits = trimmed.replace(Regex("""[^\d+]"""), "")
        if (digits.length >= 7 && digits.all { it.isDigit() || it == '+' }) return digits
        if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            return null
        }
        val cursor = ctx.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            arrayOf(
                ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                ContactsContract.CommonDataKinds.Phone.NUMBER
            ),
            "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ?",
            arrayOf("%$trimmed%"),
            null
        )
        cursor?.use {
            if (it.moveToFirst()) {
                return it.getString(1)?.replace(Regex("""[^\d+]"""), "")
            }
        }
        return null
    }

    private fun callContact(ctx: Context, target: String): String {
        val phone = resolvePhone(ctx, target)
            ?: return "Number for '$target' not found (grant Contacts permission or give the phone number)."
        val hasCallPerm = ContextCompat.checkSelfPermission(ctx, Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED
        val intent = Intent(if (hasCallPerm) Intent.ACTION_CALL else Intent.ACTION_DIAL, Uri.parse("tel:$phone"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(intent)
        return if (hasCallPerm) "Calling $target." else "Opened dialer for $target (tap call or grant Phone permission)."
    }

    private fun sendWhatsApp(ctx: Context, target: String, message: String): String {
        val phone = resolvePhone(ctx, target)?.replace("+", "")
        val encoded = URLEncoder.encode(message, "UTF-8")
        val url = if (!phone.isNullOrEmpty()) {
            "https://api.whatsapp.com/send?phone=$phone&text=$encoded"
        } else {
            "https://api.whatsapp.com/send?text=$encoded"
        }
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(intent)
        return "Opened WhatsApp message composer for $target."
    }

    private fun sendSms(ctx: Context, target: String, message: String): String {
        val phone = resolvePhone(ctx, target).orEmpty()
        val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$phone"))
            .putExtra("sms_body", message)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(intent)
        return "Opened SMS composer for $target."
    }

    private fun setVolume(ctx: Context, percent: Int, streamName: String): String {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val stream = when (streamName.lowercase()) {
            "ring", "ringer" -> AudioManager.STREAM_RING
            "alarm" -> AudioManager.STREAM_ALARM
            else -> AudioManager.STREAM_MUSIC
        }
        val max = am.getStreamMaxVolume(stream)
        val clamped = percent.coerceIn(0, 100)
        val idx = Math.round((clamped / 100.0) * max).toInt().coerceIn(0, max)
        am.setStreamVolume(stream, idx, 0)
        return "Set $streamName volume to $clamped%."
    }

    private fun setFlashlight(ctx: Context, enabled: Boolean): String {
        val cm = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        for (id in cm.cameraIdList) {
            val chars = cm.getCameraCharacteristics(id)
            val hasFlash = chars.get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
            val backFacing = chars.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK
            if (hasFlash && backFacing) {
                cm.setTorchMode(id, enabled)
                return if (enabled) "Flashlight turned ON." else "Flashlight turned OFF."
            }
        }
        return "Flashlight not available on this device."
    }

    private fun setBrightness(ctx: Context, percent: Int): String {
        if (!Settings.System.canWrite(ctx)) {
            val i = Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:${ctx.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            ctx.startActivity(i)
            return "Opened Modify System Settings — allow it so SUKUNA can adjust brightness."
        }
        val val255 = Math.round((percent.coerceIn(5, 100) / 100.0) * 255).toInt()
        Settings.System.putInt(ctx.contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
        Settings.System.putInt(ctx.contentResolver, Settings.System.SCREEN_BRIGHTNESS, val255)
        return "Screen brightness set to ${percent.coerceIn(5, 100)}%."
    }

    private fun openSettings(ctx: Context, section: String): String {
        val action = when (section.trim().lowercase()) {
            "wifi", "wi-fi" -> Settings.ACTION_WIFI_SETTINGS
            "bluetooth", "bt" -> Settings.ACTION_BLUETOOTH_SETTINGS
            "sound", "volume" -> Settings.ACTION_SOUND_SETTINGS
            "display", "brightness" -> Settings.ACTION_DISPLAY_SETTINGS
            "battery" -> Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS
            "accessibility" -> Settings.ACTION_ACCESSIBILITY_SETTINGS
            "location", "gps" -> Settings.ACTION_LOCATION_SOURCE_SETTINGS
            "apps", "applications" -> Settings.ACTION_APPLICATION_SETTINGS
            "airplane", "flight" -> Settings.ACTION_AIRPLANE_MODE_SETTINGS
            else -> Settings.ACTION_SETTINGS
        }
        ctx.startActivity(Intent(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return "Opened $section settings."
    }

    private fun sendMediaKey(ctx: Context, keyCode: Int) {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, keyCode))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, keyCode))
    }

    private fun playMedia(ctx: Context, query: String, app: String): String {
        val q = query.trim().lowercase()
        when (q) {
            "pause", "stop", "rok do" -> { sendMediaKey(ctx, KeyEvent.KEYCODE_MEDIA_PAUSE); return "Paused media." }
            "resume", "play", "continue" -> { sendMediaKey(ctx, KeyEvent.KEYCODE_MEDIA_PLAY); return "Resumed media." }
            "next", "skip", "agla" -> { sendMediaKey(ctx, KeyEvent.KEYCODE_MEDIA_NEXT); return "Skipped to next track." }
            "previous", "prev", "back", "pichhla" -> { sendMediaKey(ctx, KeyEvent.KEYCODE_MEDIA_PREVIOUS); return "Previous track." }
        }
        val enc = URLEncoder.encode(query, "UTF-8")
        val uri = if (app.lowercase().contains("spotify")) {
            "https://open.spotify.com/search/$enc"
        } else {
            "https://www.youtube.com/results?search_query=$enc"
        }
        ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return "Opened $app search for '$query'."
    }

    private fun setAlarm(ctx: Context, hour: Int, minute: Int, label: String): String {
        val i = Intent(AlarmClock.ACTION_SET_ALARM)
            .putExtra(AlarmClock.EXTRA_HOUR, hour.coerceIn(0, 23))
            .putExtra(AlarmClock.EXTRA_MINUTES, minute.coerceIn(0, 59))
            .putExtra(AlarmClock.EXTRA_MESSAGE, label)
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(i)
        return String.format(Locale.US, "Alarm set for %02d:%02d (%s).", hour.coerceIn(0, 23), minute.coerceIn(0, 59), label)
    }

    private fun setTimer(ctx: Context, seconds: Int, label: String): String {
        val i = Intent(AlarmClock.ACTION_SET_TIMER)
            .putExtra(AlarmClock.EXTRA_LENGTH, seconds.coerceAtLeast(1))
            .putExtra(AlarmClock.EXTRA_MESSAGE, label)
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(i)
        return "Timer started for ${seconds.coerceAtLeast(1)} seconds."
    }

    private fun openUrl(ctx: Context, target: String): String {
        val t = target.trim()
        val uri = if (t.startsWith("http://") || t.startsWith("https://")) t
        else if (t.contains(".") && !t.contains(" ")) "https://$t"
        else "https://www.google.com/search?q=${URLEncoder.encode(t, "UTF-8")}"
        ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return "Opened $t in browser."
    }

    private fun deviceStatus(ctx: Context): String {
        val bat = ctx.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = bat?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = bat?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val pct = if (level >= 0 && scale > 0) (level * 100 / scale) else -1
        val status = bat?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val volMax = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
        val volPct = am.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / volMax
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val net = cm.getNetworkCapabilities(cm.activeNetwork)
        val wifi = net?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
        val now = SimpleDateFormat("EEE dd MMM, hh:mm a", Locale.US).format(Date())
        val acc = if (SukunaAccessibilityService.isEnabled) "enabled" else "disabled"
        return "Time: $now | Battery: $pct%${if (charging) " (charging)" else ""} | Wi-Fi: ${if (wifi) "ON" else "OFF"} | Media volume: $volPct% | Accessibility: $acc"
    }

    private fun screenAction(ctx: Context, action: String, text: String): String {
        val svc = SukunaAccessibilityService.instance
            ?: return "Enable 'SUKUNA Device Control' in Android Accessibility Settings first."
        return when (action.trim().lowercase()) {
            "home" -> if (svc.goHome()) "Went to home screen." else "Home action failed."
            "back" -> if (svc.goBack()) "Went back." else "Back action failed."
            "recents" -> if (svc.openRecents()) "Opened recents." else "Recents failed."
            "notifications" -> if (svc.openNotifications()) "Opened notifications." else "Failed."
            "quick_settings" -> if (svc.openQuickSettings()) "Opened quick settings." else "Failed."
            "screenshot" -> if (svc.captureScreenshot()) "Screenshot captured." else "Screenshot failed."
            "read_screen" -> svc.readScreenText()
            "list_buttons" -> svc.listInteractiveElements()
            "click_text" -> if (svc.clickText(text)) "Clicked '$text'." else "Could not find '$text' on screen — try list_buttons or see_screen."
            "clear_text" -> if (svc.clearFocusedText()) "Cleared text." else "No editable field focused."
            "press_enter" -> if (svc.pressEnterAction()) "Pressed Enter." else "No active input field."
            "scroll_down" -> if (svc.scroll(down = true)) "Scrolled down." else "Scroll failed."
            "scroll_up" -> if (svc.scroll(down = false)) "Scrolled up." else "Scroll failed."
            else -> "Unknown screen action '$action'."
        }
    }

    private fun typeTextAction(text: String, field: String, pressEnter: Boolean): String {
        val svc = SukunaAccessibilityService.instance
            ?: return "Enable 'SUKUNA Device Control' in Accessibility Settings first."
        if (text.isEmpty()) return "No text provided to type."
        val ok = svc.typeText(text, fieldHint = field, pressEnter = pressEnter)
        return if (ok) "Typed '$text'${if (field.isNotBlank()) " into '$field'" else ""}${if (pressEnter) " and pressed Enter" else ""}."
        else "Could not find an editable field to type into. Click the input box first or check screen with see_screen."
    }

    private fun tapScreenAction(xPct: Double, yPct: Double): String {
        val svc = SukunaAccessibilityService.instance
            ?: return "Enable 'SUKUNA Device Control' in Accessibility Settings first."
        return if (svc.tapPercent(xPct, yPct)) "Tapped screen at (${xPct.toInt()}%, ${yPct.toInt()}%)."
        else "Tap gesture failed."
    }

    private fun seeCameraAction(
        ctx: Context,
        facing: String,
        question: String,
        onImageReady: ((ByteArray, String) -> Unit)?,
    ): String {
        if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            return "Camera permission not granted."
        }
        if (onImageReady == null) return "Camera vision requires an active Gemini Live voice session."
        var capturedBytes: ByteArray? = null
        var errMsg: String? = null
        val latch = java.util.concurrent.CountDownLatch(1)
        CameraCaptureHelper.captureSingleFrame(ctx, facing) { bytes, err ->
            capturedBytes = bytes
            errMsg = err
            latch.countDown()
        }
        latch.await(7, java.util.concurrent.TimeUnit.SECONDS)
        val b = capturedBytes ?: return (errMsg ?: "Camera capture failed.")
        val prompt = if (question.isNotBlank()) question else "Briefly describe clearly what you see in this $facing camera photo."
        onImageReady(b, "[CAMERA FRAME - $facing] $prompt")
        return "Camera photo captured and sent to your vision. Describe it now."
    }

    private fun seeScreenAction(
        question: String,
        onImageReady: ((ByteArray, String) -> Unit)?,
    ): String {
        val svc = SukunaAccessibilityService.instance
            ?: return "Enable 'SUKUNA Device Control' in Accessibility Settings first."
        if (onImageReady == null) return "Screen vision requires an active Gemini Live voice session."
        var shotBytes: ByteArray? = null
        var errMsg: String? = null
        val latch = java.util.concurrent.CountDownLatch(1)
        svc.captureScreenshotJpeg { bytes, err ->
            shotBytes = bytes
            errMsg = err
            latch.countDown()
        }
        latch.await(5, java.util.concurrent.TimeUnit.SECONDS)
        val b = shotBytes ?: return (errMsg ?: "Screen capture failed.")
        val prompt = if (question.isNotBlank()) question else "Describe clearly what is on this Android phone screen right now."
        onImageReady(b, "[PHONE SCREEN CAPTURE] $prompt")
        return "Screen captured and sent to your vision. Answer based on it now."
    }

    private fun forwardToPc(ctx: Context, command: String): String {
        val reply = SukunaApiClient.sendCommand(ctx, command)
        return reply.text
    }
}
