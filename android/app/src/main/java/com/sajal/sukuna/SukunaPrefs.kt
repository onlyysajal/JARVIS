package com.sajal.sukuna

import android.content.Context
import android.content.SharedPreferences

object SukunaPrefs {
    private const val PREF_NAME = "sukuna_android_prefs"
    private const val KEY_WAKE_ENABLED = "wake_enabled"
    private const val KEY_AUTO_BOOT = "auto_boot"
    private const val KEY_SPEAK_GREETING = "speak_greeting"
    private const val KEY_LIVE_VOICE = "live_voice_enabled"
    private const val KEY_VOICE_NAME = "voice_name"
    private const val KEY_SERVER_URL = "server_url"
    private const val KEY_SESSION_KEY = "session_key"
    private const val KEY_GEMINI_KEY = "gemini_api_key"

    private fun prefs(ctx: Context): SharedPreferences =
        ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)

    fun isWakeEnabled(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_WAKE_ENABLED, true)
    fun setWakeEnabled(ctx: Context, v: Boolean) { prefs(ctx).edit().putBoolean(KEY_WAKE_ENABLED, v).apply() }

    fun isAutoBoot(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_AUTO_BOOT, true)
    fun setAutoBoot(ctx: Context, v: Boolean) { prefs(ctx).edit().putBoolean(KEY_AUTO_BOOT, v).apply() }

    fun isSpeakGreeting(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_SPEAK_GREETING, true)
    fun setSpeakGreeting(ctx: Context, v: Boolean) { prefs(ctx).edit().putBoolean(KEY_SPEAK_GREETING, v).apply() }

    fun isLiveVoiceEnabled(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_LIVE_VOICE, true)
    fun setLiveVoiceEnabled(ctx: Context, v: Boolean) { prefs(ctx).edit().putBoolean(KEY_LIVE_VOICE, v).apply() }

    fun getVoiceName(ctx: Context): String = prefs(ctx).getString(KEY_VOICE_NAME, "Algenib")?.trim().orEmpty().ifEmpty { "Algenib" }
    fun setVoiceName(ctx: Context, v: String) { prefs(ctx).edit().putString(KEY_VOICE_NAME, v.trim().ifEmpty { "Algenib" }).apply() }

    fun getServerUrl(ctx: Context): String = prefs(ctx).getString(KEY_SERVER_URL, "")?.trim().orEmpty()
    fun setServerUrl(ctx: Context, v: String) { prefs(ctx).edit().putString(KEY_SERVER_URL, v.trim()).apply() }

    fun getSessionKey(ctx: Context): String = prefs(ctx).getString(KEY_SESSION_KEY, "")?.trim()?.uppercase().orEmpty()
    fun setSessionKey(ctx: Context, v: String) { prefs(ctx).edit().putString(KEY_SESSION_KEY, v.trim().uppercase()).apply() }

    fun getGeminiKey(ctx: Context): String = prefs(ctx).getString(KEY_GEMINI_KEY, "")?.trim().orEmpty()
    fun setGeminiKey(ctx: Context, v: String) { prefs(ctx).edit().putString(KEY_GEMINI_KEY, v.trim()).apply() }

    fun hasLiveGemini(ctx: Context): Boolean = isLiveVoiceEnabled(ctx) && getGeminiKey(ctx).isNotEmpty()
}
