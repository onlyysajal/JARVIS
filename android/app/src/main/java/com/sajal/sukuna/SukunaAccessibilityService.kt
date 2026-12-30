package com.sajal.sukuna

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.view.Display
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors

/**
 * Full semantic + gesture UI control for Android apps (screen reading, clicking with
 * bounding-box gesture fallback, typing into focused/named fields, coordinate tapping,
 * scrolling, and screenshot capture for Gemini Live vision).
 */
class SukunaAccessibilityService : AccessibilityService() {

    companion object {
        @Volatile
        var instance: SukunaAccessibilityService? = null
            private set

        val isEnabled: Boolean
            get() = instance != null
    }

    private val shotExec = Executors.newSingleThreadExecutor()

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}

    override fun onInterrupt() {}

    override fun onDestroy() {
        if (instance === this) instance = null
        shotExec.shutdownNow()
        super.onDestroy()
    }

    fun goHome(): Boolean = performGlobalAction(GLOBAL_ACTION_HOME)
    fun goBack(): Boolean = performGlobalAction(GLOBAL_ACTION_BACK)
    fun openRecents(): Boolean = performGlobalAction(GLOBAL_ACTION_RECENTS)
    fun openNotifications(): Boolean = performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS)
    fun openQuickSettings(): Boolean = performGlobalAction(GLOBAL_ACTION_QUICK_SETTINGS)

    fun captureScreenshot(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            performGlobalAction(GLOBAL_ACTION_TAKE_SCREENSHOT)
        } else {
            false
        }
    }

    /** Captures a JPEG screen frame for Gemini Live vision (Android 11+ / API 30+). */
    fun captureScreenshotJpeg(onDone: (ByteArray?, String?) -> Unit) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            onDone(null, "Screen vision requires Android 11 or newer.")
            return
        }
        try {
            takeScreenshot(
                Display.DEFAULT_DISPLAY,
                shotExec,
                object : TakeScreenshotCallback {
                    override fun onSuccess(screenshot: ScreenshotResult) {
                        try {
                            val hw = Bitmap.wrapHardwareBuffer(screenshot.hardwareBuffer, screenshot.colorSpace)
                            screenshot.hardwareBuffer.close()
                            if (hw == null) {
                                onDone(null, "Failed to wrap screenshot bitmap.")
                                return
                            }
                            val soft = hw.copy(Bitmap.Config.ARGB_8888, false)
                            hw.recycle()
                            val maxW = 860
                            val scaled = if (soft.width > maxW) {
                                val h = (soft.height.toFloat() * maxW / soft.width).toInt().coerceAtLeast(1)
                                Bitmap.createScaledBitmap(soft, maxW, h, true).also {
                                    if (it !== soft) soft.recycle()
                                }
                            } else soft
                            val out = ByteArrayOutputStream()
                            scaled.compress(Bitmap.CompressFormat.JPEG, 72, out)
                            scaled.recycle()
                            onDone(out.toByteArray(), null)
                        } catch (e: Exception) {
                            onDone(null, "Screenshot encode failed: ${e.message}")
                        }
                    }

                    override fun onFailure(errorCode: Int) {
                        onDone(null, "takeScreenshot failed (code $errorCode).")
                    }
                }
            )
        } catch (e: Exception) {
            onDone(null, "takeScreenshot exception: ${e.message}")
        }
    }

    fun readScreenText(maxItems: Int = 70): String {
        val root = rootInActiveWindow ?: return "No active window content available."
        val items = mutableListOf<String>()
        val seen = HashSet<String>()
        collectText(root, items, seen, maxItems)
        return if (items.isEmpty()) "Screen appears empty or inaccessible." else items.joinToString(" | ")
    }

    fun listInteractiveElements(maxItems: Int = 35): String {
        val root = rootInActiveWindow ?: return "No active window."
        val dm = resources.displayMetrics
        val out = mutableListOf<String>()
        collectInteractive(root, out, dm.widthPixels.toFloat(), dm.heightPixels.toFloat(), maxItems)
        return if (out.isEmpty()) "No clickable or editable controls detected." else out.joinToString("\n")
    }

    private fun collectInteractive(
        node: AccessibilityNodeInfo?,
        out: MutableList<String>,
        w: Float,
        h: Float,
        maxItems: Int
    ) {
        if (node == null || out.size >= maxItems) return
        val label = firstLabel(node)
        if ((node.isClickable || node.isEditable) && label.isNotEmpty()) {
            val r = Rect()
            node.getBoundsInScreen(r)
            if (!r.isEmpty && w > 0 && h > 0) {
                val xp = ((r.exactCenterX() / w) * 100).toInt().coerceIn(0, 100)
                val yp = ((r.exactCenterY() / h) * 100).toInt().coerceIn(0, 100)
                val kind = if (node.isEditable) "INPUT" else "BTN"
                out.add("[$kind] \"$label\" at ($xp%, $yp%)")
            }
        }
        for (i in 0 until node.childCount) {
            if (out.size >= maxItems) break
            collectInteractive(node.getChild(i), out, w, h, maxItems)
        }
    }

    private fun firstLabel(node: AccessibilityNodeInfo): String {
        val t = node.text?.toString()?.trim().orEmpty()
        if (t.isNotEmpty()) return t
        val d = node.contentDescription?.toString()?.trim().orEmpty()
        if (d.isNotEmpty()) return d
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val hint = node.hintText?.toString()?.trim().orEmpty()
            if (hint.isNotEmpty()) return hint
        }
        return ""
    }

    private fun collectText(
        node: AccessibilityNodeInfo?,
        out: MutableList<String>,
        seen: MutableSet<String>,
        maxItems: Int
    ) {
        if (node == null || out.size >= maxItems) return
        val t = node.text?.toString()?.trim().orEmpty()
        val d = node.contentDescription?.toString()?.trim().orEmpty()
        if (t.isNotEmpty() && seen.add(t)) out.add(t)
        if (d.isNotEmpty() && d != t && seen.add(d)) out.add(d)
        for (i in 0 until node.childCount) {
            if (out.size >= maxItems) break
            collectText(node.getChild(i), out, seen, maxItems)
        }
    }

    /** Clicks matching node via semantic ACTION_CLICK, falling back to real bounding-box gesture tap. */
    fun clickText(query: String): Boolean {
        val q = query.trim().lowercase()
        if (q.isEmpty()) return false
        val root = rootInActiveWindow ?: return false
        val match = findNode(root, q, exact = true) ?: findNode(root, q, exact = false) ?: return false

        var cur: AccessibilityNodeInfo? = match
        while (cur != null) {
            if (cur.isClickable && cur.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
                return true
            }
            cur = cur.parent
        }
        if (match.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true

        // Fallback: real finger tap at exact center of the element bounds (works for Flutter/Compose/games!)
        val r = Rect()
        match.getBoundsInScreen(r)
        if (!r.isEmpty) {
            return tapPx(r.exactCenterX(), r.exactCenterY())
        }
        return false
    }

    fun tapPercent(xPct: Double, yPct: Double): Boolean {
        val dm = resources.displayMetrics
        val x = (xPct.coerceIn(0.0, 100.0) / 100.0 * dm.widthPixels).toFloat()
        val y = (yPct.coerceIn(0.0, 100.0) / 100.0 * dm.heightPixels).toFloat()
        return tapPx(x, y)
    }

    fun tapPx(x: Float, y: Float): Boolean {
        val path = Path().apply { moveTo(x, y) }
        val stroke = GestureDescription.StrokeDescription(path, 0L, 65L)
        return dispatchGesture(GestureDescription.Builder().addStroke(stroke).build(), null, null)
    }

    /** Types text into a named field OR the currently focused input box (with clipboard paste fallback). */
    fun typeText(text: String, fieldHint: String = "", pressEnter: Boolean = false): Boolean {
        val root = rootInActiveWindow ?: return false
        val target: AccessibilityNodeInfo = (
            if (fieldHint.isNotBlank()) {
                findEditableNode(root, fieldHint.trim().lowercase())
            } else null
        )
            ?: root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
            ?: findFirstEditable(root)
            ?: return false

        target.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        target.performAction(AccessibilityNodeInfo.ACTION_FOCUS)

        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        }
        var ok = target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)

        if (!ok) {
            // Clipboard paste fallback for WebViews / custom inputs.
            val cb = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cb.setPrimaryClip(ClipData.newPlainText("sukuna_input", text))
            ok = target.performAction(AccessibilityNodeInfo.ACTION_PASTE)
        }

        if (ok && pressEnter) {
            pressEnterAction(target)
        }
        return ok
    }

    fun clearFocusedText(): Boolean {
        val root = rootInActiveWindow ?: return false
        val target = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: findFirstEditable(root) ?: return false
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "")
        }
        return target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
    }

    fun pressEnterAction(node: AccessibilityNodeInfo? = null): Boolean {
        val target = node ?: rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return false
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            target.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
        } else {
            false
        }
    }

    private fun findEditableNode(node: AccessibilityNodeInfo?, q: String): AccessibilityNodeInfo? {
        if (node == null) return null
        if (node.isEditable) {
            val combined = buildString {
                append(node.text?.toString().orEmpty()).append(' ')
                append(node.contentDescription?.toString().orEmpty()).append(' ')
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    append(node.hintText?.toString().orEmpty()).append(' ')
                }
                append(node.viewIdResourceName.orEmpty())
            }.lowercase()
            if (combined.contains(q)) return node
        }
        for (i in 0 until node.childCount) {
            val found = findEditableNode(node.getChild(i), q)
            if (found != null) return found
        }
        return null
    }

    private fun findFirstEditable(node: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        if (node == null) return null
        if (node.isEditable && node.isVisibleToUser) return node
        for (i in 0 until node.childCount) {
            val found = findFirstEditable(node.getChild(i))
            if (found != null) return found
        }
        return null
    }

    private fun findNode(node: AccessibilityNodeInfo?, queryLower: String, exact: Boolean): AccessibilityNodeInfo? {
        if (node == null) return null
        val t = node.text?.toString()?.trim()?.lowercase().orEmpty()
        val d = node.contentDescription?.toString()?.trim()?.lowercase().orEmpty()
        val h = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) node.hintText?.toString()?.trim()?.lowercase().orEmpty() else ""
        val matched = if (exact) {
            t == queryLower || d == queryLower || h == queryLower
        } else {
            t.contains(queryLower) || d.contains(queryLower) || h.contains(queryLower)
        }
        if (matched && node.isVisibleToUser) return node
        for (i in 0 until node.childCount) {
            val found = findNode(node.getChild(i), queryLower, exact)
            if (found != null) return found
        }
        return null
    }

    fun scroll(down: Boolean): Boolean {
        val metrics = resources.displayMetrics
        val cx = metrics.widthPixels * 0.5f
        val startY = if (down) metrics.heightPixels * 0.72f else metrics.heightPixels * 0.28f
        val endY = if (down) metrics.heightPixels * 0.28f else metrics.heightPixels * 0.72f
        val path = Path().apply {
            moveTo(cx, startY)
            lineTo(cx, endY)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0L, 280L)
        return dispatchGesture(GestureDescription.Builder().addStroke(stroke).build(), null, null)
    }
}
