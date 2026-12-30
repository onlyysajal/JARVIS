package com.sajal.sukuna

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

/**
 * Dispatches user commands to either:
 *   1. Paired PC SUKUNA dashboard server (`/login` + `/api/command`), OR
 *   2. Direct Gemini REST API using the user's own stored API key (phone-standalone fallback).
 */
object SukunaApiClient {
    data class Reply(val ok: Boolean, val text: String, val source: String)

    @Volatile
    private var cachedToken: String = ""
    @Volatile
    private var cachedTokenUrl: String = ""

    fun sendCommand(ctx: Context, command: String): Reply {
        val clean = command.trim()
        if (clean.isEmpty()) return Reply(false, "Empty command.", "local")

        val serverUrl = SukunaPrefs.getServerUrl(ctx).trimEnd('/')
        val sessionKey = SukunaPrefs.getSessionKey(ctx)
        if (serverUrl.isNotEmpty() && sessionKey.length >= 6) {
            val pcRes = sendToPcServer(serverUrl, sessionKey, clean)
            if (pcRes.ok) return pcRes
        }

        val geminiKey = SukunaPrefs.getGeminiKey(ctx)
        if (geminiKey.isNotEmpty()) {
            return sendToGemini(geminiKey, clean)
        }

        return if (serverUrl.isNotEmpty()) {
            Reply(false, "Could not reach PC SUKUNA server. Check URL & session key in CONFIG.", "pc")
        } else {
            Reply(
                false,
                "Command received: \"$clean\". Add your PC Server URL + Session Key or a Gemini API key in CONFIG to get replies.",
                "local"
            )
        }
    }

    private fun sendToPcServer(baseUrl: String, sessionKey: String, command: String): Reply {
        return try {
            if (cachedToken.isEmpty() || cachedTokenUrl != baseUrl) {
                val loginJson = JSONObject().put("pin", sessionKey)
                val (code, body) = postJson("$baseUrl/login", loginJson, null)
                if (code !in 200..299) {
                    return Reply(false, "PC login failed (HTTP $code).", "pc")
                }
                val tok = JSONObject(body).optString("token", "")
                if (tok.isEmpty()) return Reply(false, "PC login returned no token.", "pc")
                cachedToken = tok
                cachedTokenUrl = baseUrl
            }
            val cmdJson = JSONObject().put("text", command)
            var (code, _) = postJson("$baseUrl/api/command", cmdJson, cachedToken)
            if (code == 401) {
                cachedToken = ""
                val (lc, lb) = postJson("$baseUrl/login", JSONObject().put("pin", sessionKey), null)
                if (lc in 200..299) {
                    cachedToken = JSONObject(lb).optString("token", "")
                    if (cachedToken.isNotEmpty()) {
                        code = postJson("$baseUrl/api/command", cmdJson, cachedToken).first
                    }
                }
            }
            if (code in 200..299) {
                Reply(true, "Sent to PC SUKUNA.", "pc")
            } else {
                Reply(false, "PC command failed (HTTP $code).", "pc")
            }
        } catch (e: Exception) {
            Reply(false, "PC connection error: ${e.message ?: "unreachable"}", "pc")
        }
    }

    private fun sendToGemini(apiKey: String, command: String): Reply {
        return try {
            val endpoint =
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=$apiKey"
            val sysPrompt =
                "You are SUKUNA, a deep, calm, sharp voice assistant for Sajal Srivastava (pronounce SAH-jul). " +
                    "Reply concisely in 1-2 natural sentences in the user's language (English or Roman Hinglish). " +
                    "Keep English technical words in English."
            val payload = JSONObject()
                .put(
                    "system_instruction",
                    JSONObject().put("parts", JSONArray().put(JSONObject().put("text", sysPrompt)))
                )
                .put(
                    "contents",
                    JSONArray().put(
                        JSONObject().put("parts", JSONArray().put(JSONObject().put("text", command)))
                    )
                )
            val (code, body) = postJson(endpoint, payload, null)
            if (code !in 200..299) {
                return Reply(false, "Gemini API error (HTTP $code).", "gemini")
            }
            val root = JSONObject(body)
            val text = root.optJSONArray("candidates")
                ?.optJSONObject(0)
                ?.optJSONObject("content")
                ?.optJSONArray("parts")
                ?.optJSONObject(0)
                ?.optString("text", "")
                ?.trim()
                .orEmpty()
            if (text.isEmpty()) Reply(false, "Empty Gemini reply.", "gemini")
            else Reply(true, text, "gemini")
        } catch (e: Exception) {
            Reply(false, "Gemini error: ${e.message ?: "network error"}", "gemini")
        }
    }

    private fun postJson(urlStr: String, json: JSONObject, bearer: String?): Pair<Int, String> {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 6000
            readTimeout = 10000
            doOutput = true
            setRequestProperty("Content-Type", "application/json; charset=UTF-8")
            if (!bearer.isNullOrEmpty()) {
                setRequestProperty("Authorization", "Bearer $bearer")
            }
        }
        try {
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use {
                it.write(json.toString())
                it.flush()
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.use { s ->
                BufferedReader(InputStreamReader(s, Charsets.UTF_8)).readText()
            }.orEmpty()
            return Pair(code, body)
        } finally {
            conn.disconnect()
        }
    }
}
