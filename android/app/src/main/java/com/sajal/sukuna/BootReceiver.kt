package com.sajal.sukuna

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val act = intent.action ?: return
        val allowed = act == Intent.ACTION_BOOT_COMPLETED ||
            act == Intent.ACTION_MY_PACKAGE_REPLACED ||
            act == "android.intent.action.QUICKBOOT_POWERON" ||
            act == "com.htc.intent.action.QUICKBOOT_POWERON" ||
            act == WakeWordService.ACTION_RESTART_BROADCAST
        if (!allowed) return
        if (!SukunaPrefs.isWakeEnabled(context)) return
        if (act != WakeWordService.ACTION_RESTART_BROADCAST && !SukunaPrefs.isAutoBoot(context)) return

        val svc = Intent(context, WakeWordService::class.java).setAction(WakeWordService.ACTION_START)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(svc)
            } else {
                context.startService(svc)
            }
        } catch (_: Exception) {
            // Android 14+ may block FGS microphone start directly from boot until app opens once.
        }
    }
}
