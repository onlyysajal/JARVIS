package com.sajal.sukuna

/**
 * Matches "wake up sukuna" (English + Roman Hinglish + Devanagari STT outputs)
 * with helper extraction for single-breath commands.
 */
object WakePhraseMatcher {
    private val WAKE_REGEXES = listOf(
        Regex("""\bwake\s*up\s*(?:s[ua]k[uo]+na|sakoona|sookuna|sukoon|sekuna|sukna)\b"""),
        Regex("""\b(?:s[ua]k[uo]+na|sakoona|sookuna|sukoon|sekuna|sukna)\s*wake\s*up\b"""),
        Regex("""\bhey\s*(?:s[ua]k[uo]+na|sakoona|sookuna|sekuna)\b"""),
        Regex("""\b(?:s[ua]k[uo]+na|sakoona)\s*(?:jaago|jago|utho|wake)\b"""),
        Regex("""\b(?:jaago|jago|utho)\s*(?:s[ua]k[uo]+na|sakoona)\b"""),
    )

    private val HINDI_SUBSTRINGS = listOf(
        "वेक अप सुकुना",
        "सुकुना वेक अप",
        "हे सुकुना",
        "सुकुना जागो",
        "उठो सुकुना",
        "जागो सुकुना",
        "वेकअप सुकुना",
    )

    private val SLEEP_REGEX = Regex(
        """\b(?:go\s*to\s*sleep|sleep\s*now|bye\s*sukuna|stop\s*listening|band\s*karo|so\s*jao|shut\s*up)\b"""
    )

    private val NON_ALNUM = Regex("""[^a-z0-9\s]""")
    private val MULTI_SPACE = Regex("""\s+""")

    fun normalize(raw: String): String =
        raw.lowercase()
            .replace(NON_ALNUM, " ")
            .replace(MULTI_SPACE, " ")
            .trim()

    fun matches(candidates: List<String>): String? {
        for (raw in candidates) {
            if (raw.isBlank()) continue
            if (HINDI_SUBSTRINGS.any { raw.contains(it) }) return raw.trim()
            val norm = normalize(raw)
            if (norm.isEmpty()) continue
            if (WAKE_REGEXES.any { it.containsMatchIn(norm) }) return raw.trim()
        }
        return null
    }

    fun isSleepCommand(raw: String): Boolean {
        val norm = normalize(raw)
        return norm.isNotEmpty() && SLEEP_REGEX.containsMatchIn(norm)
    }

    fun extractTrailingCommand(raw: String): String {
        val norm = normalize(raw)
        for (rx in WAKE_REGEXES) {
            val m = rx.find(norm)
            if (m != null) {
                val tail = norm.substring(m.range.last + 1).trim()
                if (tail.length >= 2) return tail
            }
        }
        return ""
    }
}
