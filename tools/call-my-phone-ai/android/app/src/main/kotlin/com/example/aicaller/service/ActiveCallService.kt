package com.example.aicaller.service

import android.Manifest
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.example.aicaller.AiCallerApp
import com.example.aicaller.CallActivity
import com.example.aicaller.R

class ActiveCallService : Service() {
  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    val callerName = intent?.getStringExtra(EXTRA_CALLER) ?: "Jarvis"
    val openIntent = PendingIntent.getActivity(
      this, 200, Intent(this, CallActivity::class.java),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    val hangupIntent = PendingIntent.getService(
      this, 201, Intent(this, ListenerService::class.java).setAction(ListenerService.ACTION_HANGUP),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    val notif = NotificationCompat.Builder(this, AiCallerApp.CHANNEL_ACTIVE_CALL)
      .setSmallIcon(R.drawable.ic_stat_call)
      .setContentTitle(callerName)
      .setContentText("AI Call in progress")
      .setOngoing(true)
      .setContentIntent(openIntent)
      .addAction(0, "End Call", hangupIntent)
      .build()

    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
      val hasMic = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
      val fgsType = if (hasMic) {
        ServiceInfo.FOREGROUND_SERVICE_TYPE_PHONE_CALL or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
      } else {
        ServiceInfo.FOREGROUND_SERVICE_TYPE_PHONE_CALL
      }
      runCatching {
        ServiceCompat.startForeground(this, NOTIF_ID, notif, fgsType)
      }.onFailure {
        stopSelf()
      }
    } else {
      startForeground(NOTIF_ID, notif)
    }

    return START_NOT_STICKY
  }

  override fun onBind(intent: Intent?): IBinder? = null

  companion object {
    private const val NOTIF_ID = 1003
    private const val EXTRA_CALLER = "caller"

    fun start(context: Context, callerName: String) {
      val intent = Intent(context, ActiveCallService::class.java).putExtra(EXTRA_CALLER, callerName)
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        context.startForegroundService(intent)
      } else {
        context.startService(intent)
      }
    }

    fun stop(context: Context) {
      context.stopService(Intent(context, ActiveCallService::class.java))
    }
  }
}
