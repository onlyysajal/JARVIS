package com.sajal.sukuna

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.WindowManager
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

class MainActivity : AppCompatActivity() {

    private companion object {
        const val REQ_PERMS = 1001
    }

    private lateinit var orbContainer: FrameLayout
    private lateinit var tvBadge: TextView
    private lateinit var tvSub: TextView
    private lateinit var tvLastHeard: TextView
    private lateinit var tvLog: TextView
    private lateinit var btnToggle: Button
    private lateinit var btnLiveTalk: Button
    private lateinit var etCommand: EditText
    private lateinit var chipVoice: TextView
    private lateinit var chipMic: TextView
    private lateinit var chipBattery: TextView
    private lateinit var chipAccess: TextView

    private val logLines = ArrayDeque<String>()

    private val stateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            val state = intent?.getStringExtra(WakeWordService.EXTRA_STATE) ?: return
            val msg = intent.getStringExtra(WakeWordService.EXTRA_MESSAGE).orEmpty()
            val heard = intent.getStringExtra(WakeWordService.EXTRA_LAST_HEARD).orEmpty()
            renderState(state)
            if (heard.isNotEmpty()) tvLastHeard.text = "Last heard: $heard"
            if (msg.isNotEmpty()) appendLog(msg)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        allowShowOverLockScreen()
        setContentView(R.layout.activity_main)

        orbContainer = findViewById(R.id.orb_container)
        tvBadge = findViewById(R.id.tv_state_badge)
        tvSub = findViewById(R.id.tv_state_sub)
        tvLastHeard = findViewById(R.id.tv_last_heard)
        tvLog = findViewById(R.id.tv_log)
        btnToggle = findViewById(R.id.btn_toggle_service)
        btnLiveTalk = findViewById(R.id.btn_test_wake)
        etCommand = findViewById(R.id.et_command)
        chipVoice = findViewById(R.id.chip_voice)
        chipMic = findViewById(R.id.chip_mic)
        chipBattery = findViewById(R.id.chip_battery)
        chipAccess = findViewById(R.id.chip_access)

        appendLog("SYS: SUKUNA Android v2.0 ready.")
        if (!SukunaPrefs.hasLiveGemini(this)) {
            appendLog("SYS: Tap CONFIG and add your Gemini API key for the exact desktop Algenib voice.")
        }

        btnToggle.setOnClickListener {
            if (WakeWordService.isRunning) sendServiceAction(WakeWordService.ACTION_STOP)
            else startWakeServiceWithPermissions()
        }

        val toggleLive = {
            if (!hasMicPermission()) {
                requestNeededPermissions()
            } else if (WakeWordService.isLiveActive) {
                sendServiceAction(WakeWordService.ACTION_END_LIVE)
            } else {
                sendServiceAction(WakeWordService.ACTION_TRIGGER_WAKE)
            }
        }
        btnLiveTalk.setOnClickListener { toggleLive() }
        orbContainer.setOnClickListener { toggleLive() }

        findViewById<Button>(R.id.btn_send).setOnClickListener {
            val txt = etCommand.text.toString().trim()
            if (txt.isEmpty()) return@setOnClickListener
            etCommand.setText("")
            if (!hasMicPermission()) {
                appendLog("YOU: $txt")
                Thread {
                    val reply = SukunaApiClient.sendCommand(this, txt)
                    runOnUiThread { appendLog("SUKUNA: ${reply.text}") }
                }.start()
            } else {
                val i = Intent(this, WakeWordService::class.java)
                    .setAction(WakeWordService.ACTION_TEXT_COMMAND)
                    .putExtra(WakeWordService.EXTRA_COMMAND_TEXT, txt)
                startCompatService(i)
            }
        }

        findViewById<Button>(R.id.btn_settings).setOnClickListener { showConfigDialog() }
        findViewById<Button>(R.id.btn_battery).setOnClickListener { requestBatteryExemption() }
        findViewById<Button>(R.id.btn_accessibility).setOnClickListener { openAccessibilitySettings() }

        chipVoice.setOnClickListener { showConfigDialog() }
        chipMic.setOnClickListener { requestNeededPermissions() }
        chipBattery.setOnClickListener { requestBatteryExemption() }
        chipAccess.setOnClickListener { openAccessibilitySettings() }

        refreshChips()
        renderState(if (WakeWordService.isRunning) WakeWordService.currentState else "STOPPED")

        // Auto-start background wake listener whenever permissions are already granted.
        if (SukunaPrefs.isWakeEnabled(this) && hasMicPermission() && !WakeWordService.isRunning) {
            sendServiceAction(WakeWordService.ACTION_START)
        }
    }

    override fun onStart() {
        super.onStart()
        val filter = IntentFilter(WakeWordService.BROADCAST_STATE)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(stateReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(stateReceiver, filter)
        }
        refreshChips()
        renderState(if (WakeWordService.isRunning) WakeWordService.currentState else "STOPPED")
    }

    override fun onResume() {
        super.onResume()
        refreshChips()
    }

    override fun onStop() {
        try { unregisterReceiver(stateReceiver) } catch (_: Exception) {}
        super.onStop()
    }

    private fun refreshChips() {
        val green = ContextCompat.getColor(this, R.color.sukuna_green)
        val amber = ContextCompat.getColor(this, R.color.sukuna_amber)
        val muted = ContextCompat.getColor(this, R.color.sukuna_muted)

        if (SukunaPrefs.hasLiveGemini(this)) {
            chipVoice.text = "VOICE: ${SukunaPrefs.getVoiceName(this).uppercase()}"
            chipVoice.setTextColor(green)
        } else {
            chipVoice.text = "VOICE: LOCAL TTS"
            chipVoice.setTextColor(amber)
        }

        val micOk = hasMicPermission()
        chipMic.text = if (micOk) "MIC: OK" else "MIC: OFF"
        chipMic.setTextColor(if (micOk) green else amber)

        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        val batOk = pm.isIgnoringBatteryOptimizations(packageName)
        chipBattery.text = if (batOk) "BATTERY: UNRESTRICTED" else "BATTERY: RESTRICTED"
        chipBattery.setTextColor(if (batOk) green else amber)

        val accOk = SukunaAccessibilityService.isEnabled
        chipAccess.text = if (accOk) "SCREEN: FULL" else "SCREEN: TAP TO ENABLE"
        chipAccess.setTextColor(if (accOk) green else muted)
    }

    private fun allowShowOverLockScreen() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            )
        }
    }

    private fun hasMicPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED

    private fun requestNeededPermissions() {
        val req = mutableListOf(
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.READ_CONTACTS,
            Manifest.permission.CALL_PHONE,
            Manifest.permission.CAMERA,
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            req.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        val missing = req.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), REQ_PERMS)
        } else {
            Toast.makeText(this, "All runtime permissions granted.", Toast.LENGTH_SHORT).show()
        }
    }

    private fun startWakeServiceWithPermissions() {
        if (!hasMicPermission()) {
            requestNeededPermissions()
            return
        }
        sendServiceAction(WakeWordService.ACTION_START)
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refreshChips()
        if (requestCode == REQ_PERMS && hasMicPermission()) {
            sendServiceAction(WakeWordService.ACTION_START)
        }
    }

    private fun sendServiceAction(action: String) {
        startCompatService(Intent(this, WakeWordService::class.java).setAction(action))
    }

    private fun startCompatService(intent: Intent) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            ContextCompat.startForegroundService(this, intent)
        } else {
            startService(intent)
        }
    }

    private fun renderState(state: String) {
        val green = ContextCompat.getColor(this, R.color.sukuna_green)
        val crimson = ContextCompat.getColor(this, R.color.sukuna_crimson)
        val amber = ContextCompat.getColor(this, R.color.sukuna_amber)
        val muted = ContextCompat.getColor(this, R.color.sukuna_muted)

        btnLiveTalk.text = if (WakeWordService.isLiveActive) "END LIVE" else "LIVE TALK"

        when (state) {
            "LISTENING" -> {
                tvBadge.text = "• SUKUNA LISTENING"
                tvBadge.setTextColor(green)
                tvSub.text = "Say \"Wake up SUKUNA\" anytime"
                btnToggle.text = "STOP ALWAYS-ON"
                orbContainer.animate().scaleX(1.03f).scaleY(1.03f).setDuration(260).start()
            }
            "CONNECTING" -> {
                tvBadge.text = "• CONNECTING LIVE"
                tvBadge.setTextColor(amber)
                tvSub.text = "Linking ${SukunaPrefs.getVoiceName(this)} voice..."
                btnToggle.text = "STOP ALWAYS-ON"
                orbContainer.animate().scaleX(1.05f).scaleY(1.05f).setDuration(200).start()
            }
            "AWAKE", "COMMAND" -> {
                tvBadge.text = if (WakeWordService.isLiveActive) "• SUKUNA LIVE" else "• SUKUNA AWAKE"
                tvBadge.setTextColor(crimson)
                tvSub.text = "Kya hukum hai Sajal Sir?"
                btnToggle.text = "STOP ALWAYS-ON"
                orbContainer.animate().scaleX(1.10f).scaleY(1.10f).setDuration(180).start()
            }
            "THINKING", "SPEAKING" -> {
                tvBadge.text = if (state == "SPEAKING") "• SUKUNA RESPONDING" else "• SUKUNA PROCESSING"
                tvBadge.setTextColor(amber)
                tvSub.text = if (state == "SPEAKING") "Voice: ${SukunaPrefs.getVoiceName(this)}" else "Executing..."
                btnToggle.text = "STOP ALWAYS-ON"
                orbContainer.animate().scaleX(1.07f).scaleY(1.07f).setDuration(200).start()
            }
            "PAUSED" -> {
                tvBadge.text = "• MICROPHONE PAUSED"
                tvBadge.setTextColor(amber)
                tvSub.text = "Tap notification or Start"
                btnToggle.text = "START ALWAYS-ON"
                orbContainer.animate().scaleX(0.97f).scaleY(0.97f).setDuration(200).start()
            }
            else -> {
                tvBadge.text = "• SUKUNA STANDBY"
                tvBadge.setTextColor(muted)
                tvSub.text = "Tap START ALWAYS-ON"
                btnToggle.text = "START ALWAYS-ON"
                orbContainer.animate().scaleX(1.0f).scaleY(1.0f).setDuration(200).start()
            }
        }
    }

    private fun appendLog(line: String) {
        logLines.addLast(line)
        while (logLines.size > 18) logLines.removeFirst()
        tvLog.text = logLines.joinToString("\n")
    }

    private fun requestBatteryExemption() {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        if (pm.isIgnoringBatteryOptimizations(packageName)) {
            Toast.makeText(this, "Unrestricted background already enabled.", Toast.LENGTH_SHORT).show()
            return
        }
        try {
            startActivity(
                Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
                    .setData(Uri.parse("package:$packageName"))
            )
        } catch (_: Exception) {
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }

    private fun openAccessibilitySettings() {
        try {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            Toast.makeText(this, "Turn ON \"SUKUNA Device Control\" for full screen access.", Toast.LENGTH_LONG).show()
        } catch (_: Exception) {
        }
    }

    private fun showConfigDialog() {
        val wrap = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 24, 48, 12)
        }
        val etGemini = EditText(this).apply {
            hint = "Gemini API Key (enables exact Algenib desktop voice)"
            setText(SukunaPrefs.getGeminiKey(this@MainActivity))
        }
        val etVoice = EditText(this).apply {
            hint = "Voice name (default: Algenib)"
            setText(SukunaPrefs.getVoiceName(this@MainActivity))
        }
        val etUrl = EditText(this).apply {
            hint = "PC Server URL (e.g. http://192.168.31.192:8000)"
            setText(SukunaPrefs.getServerUrl(this@MainActivity))
        }
        val etPin = EditText(this).apply {
            hint = "PC 6-char Session Key"
            setText(SukunaPrefs.getSessionKey(this@MainActivity))
        }
        val cbLive = CheckBox(this).apply {
            text = "Use Gemini Live real-time voice (same as desktop)"
            isChecked = SukunaPrefs.isLiveVoiceEnabled(this@MainActivity)
        }
        val cbGreeting = CheckBox(this).apply {
            text = "Say \"Kya hukum hai Sajal Sir?\" on wake"
            isChecked = SukunaPrefs.isSpeakGreeting(this@MainActivity)
        }
        val cbBoot = CheckBox(this).apply {
            text = "Auto-start always-on listener after reboot"
            isChecked = SukunaPrefs.isAutoBoot(this@MainActivity)
        }
        wrap.addView(etGemini)
        wrap.addView(etVoice)
        wrap.addView(etUrl)
        wrap.addView(etPin)
        wrap.addView(cbLive)
        wrap.addView(cbGreeting)
        wrap.addView(cbBoot)

        AlertDialog.Builder(this)
            .setTitle("SUKUNA Android v2.0 Config")
            .setView(wrap)
            .setPositiveButton("SAVE") { _, _ ->
                SukunaPrefs.setGeminiKey(this, etGemini.text.toString())
                SukunaPrefs.setVoiceName(this, etVoice.text.toString())
                SukunaPrefs.setServerUrl(this, etUrl.text.toString())
                SukunaPrefs.setSessionKey(this, etPin.text.toString())
                SukunaPrefs.setLiveVoiceEnabled(this, cbLive.isChecked)
                SukunaPrefs.setSpeakGreeting(this, cbGreeting.isChecked)
                SukunaPrefs.setAutoBoot(this, cbBoot.isChecked)
                refreshChips()
                appendLog("SYS: Settings saved. Voice mode: ${if (SukunaPrefs.hasLiveGemini(this)) SukunaPrefs.getVoiceName(this) + " (Live)" else "Local TTS"}.")
            }
            .setNegativeButton("CANCEL", null)
            .show()
    }
}
