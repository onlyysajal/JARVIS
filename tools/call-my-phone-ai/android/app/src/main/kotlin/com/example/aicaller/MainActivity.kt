package com.example.aicaller

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.OpenableColumns
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.GraphicEq
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.MusicNote
import androidx.compose.material.icons.rounded.NotificationsOff
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Timer
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.aicaller.data.AppSettings
import com.example.aicaller.data.PairingPayload
import com.example.aicaller.data.protocolJson
import com.example.aicaller.service.ListenerService
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import java.io.File
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val GlassFillTop = Color.White.copy(alpha = 0.17f)
private val GlassFillBottom = Color.White.copy(alpha = 0.06f)
private val GlassRimTop = Color.White.copy(alpha = 0.40f)
private val GlassRimMid = Color.White.copy(alpha = 0.09f)
private val GlassRimBottom = Color.White.copy(alpha = 0.22f)
private val GlassPillTop = Color(0xF2241550)
private val GlassPillBottom = Color(0xF5130B2C)
private val AccentGreen = Color(0xFF34C759)
private val AccentPurple = Color(0xFF9E7BFF)
private val AccentCyan = Color(0xFF67E8F9)
private val TextSoft = Color.White.copy(alpha = 0.72f)
private val TextDim = Color.White.copy(alpha = 0.50f)

class MainActivity : ComponentActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    enableEdgeToEdge()

    val app = application as AiCallerApp
    handlePairDeepLink(intent, app)

    setContent {
      MainScaffold(app)
    }
  }

  override fun onNewIntent(intent: Intent) {
    super.onNewIntent(intent)
    handlePairDeepLink(intent, application as AiCallerApp)
  }

  private fun handlePairDeepLink(intent: Intent?, app: AiCallerApp) {
    val data = intent?.data ?: return
    if (data.scheme != "aicaller" || data.host != "pair") return
    val url = data.getQueryParameter("url") ?: return
    val token = data.getQueryParameter("token") ?: return
    val pin = data.getQueryParameter("certPin")
    val caller = data.getQueryParameter("callerName")
    kotlinx.coroutines.MainScope().launch {
      app.settingsStore.savePairing(url, token, pin, caller)
      ListenerService.start(this@MainActivity)
    }
  }
}

private fun getMissingPermissions(ctx: Context): List<String> {
  val missing = mutableListOf<String>()
  if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
    missing += "Microphone (required to speak on calls)"
  }
  if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
    ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
  ) {
    missing += "Notifications (required to keep listener alive)"
  }
  if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE &&
    !ctx.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()
  ) {
    missing += "Full-Screen Call (required to wake lock screen)"
  }
  if (!Settings.canDrawOverlays(ctx)) {
    missing += "Display Over Apps (required to pop call UI)"
  }
  if (!ctx.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(ctx.packageName)) {
    missing += "Battery Unrestricted (prevents OS from killing app)"
  }
  return missing
}

@Composable
private fun MainScaffold(app: AiCallerApp) {
  val ctx = LocalContext.current
  val lifecycleOwner = LocalLifecycleOwner.current
  var selectedTab by remember { mutableIntStateOf(0) }
  var showSplash by remember { mutableStateOf(true) }
  var missingPermissions by remember { mutableStateOf(getMissingPermissions(ctx)) }
  var showPermPopup by remember { mutableStateOf(false) }
  var permDeniedWarning by remember { mutableStateOf(false) }
  val settings by app.settingsStore.settings.collectAsState(initial = AppSettings())
  val conn by CallSessionState.connection.collectAsState()
  val serverName by CallSessionState.connectedServer.collectAsState()
  val lastError by CallSessionState.lastError.collectAsState()

  DisposableEffect(lifecycleOwner) {
    val obs = LifecycleEventObserver { _, event ->
      if (event == Lifecycle.Event.ON_RESUME) {
        val missing = getMissingPermissions(ctx)
        missingPermissions = missing
        if (missing.isNotEmpty()) {
          showPermPopup = true
        } else {
          showPermPopup = false
          permDeniedWarning = false
        }
      }
    }
    lifecycleOwner.lifecycle.addObserver(obs)
    onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
  }

  LaunchedEffect(Unit) {
    delay(1100)
    showSplash = false
    val missing = getMissingPermissions(ctx)
    missingPermissions = missing
    if (missing.isNotEmpty()) {
      showPermPopup = true
    }
  }

  // Always keep permission state fresh when switching tabs (no stale Home banner!)
  LaunchedEffect(selectedTab) {
    val missing = getMissingPermissions(ctx)
    missingPermissions = missing
    if (missing.isEmpty()) {
      showPermPopup = false
      permDeniedWarning = false
    }
  }

  Box(
    modifier = Modifier
      .fillMaxSize()
      .background(
        Brush.verticalGradient(
          colors = listOf(
            Color(0xFF6347A6),
            Color(0xFF2B1958),
            Color(0xFF100926),
          ),
        ),
      ),
  ) {
    // Subtle decorative ambient glows matching the call screen aesthetic
    Box(
      modifier = Modifier
        .size(280.dp)
        .align(Alignment.TopEnd)
        .padding(top = 12.dp)
        .clip(CircleShape)
        .background(
          Brush.radialGradient(
            listOf(Color(0x40A78BFA), Color.Transparent),
          ),
        ),
    )

    Box(
      modifier = Modifier
        .fillMaxSize()
        .statusBarsPadding()
        .padding(horizontal = 20.dp),
    ) {
      when (selectedTab) {
        0 -> HomeTab(
          app = app,
          settings = settings,
          conn = conn,
          serverName = serverName,
          lastError = lastError,
          missingCount = missingPermissions.size,
          showDeniedWarning = permDeniedWarning && missingPermissions.isNotEmpty(),
          onGoPair = { selectedTab = 1 },
          onGoSetup = { selectedTab = 2 },
        )
        1 -> PairTab(app, settings)
        2 -> SetupTab(
          app = app,
          settings = settings,
          onPermissionsChanged = {
            val missing = getMissingPermissions(ctx)
            missingPermissions = missing
            if (missing.isEmpty()) {
              showPermPopup = false
              permDeniedWarning = false
            }
          },
        )
      }
    }

    // Floating curved glass pill navigation bar
    FloatingPillNavBar(
      selectedTab = selectedTab,
      onSelect = { selectedTab = it },
      modifier = Modifier
        .align(Alignment.BottomCenter)
        .navigationBarsPadding()
        .padding(bottom = 16.dp, start = 28.dp, end = 28.dp),
    )

    // Crucial permission enforcement modal (re-appears every open/resume until granted)
    AnimatedVisibility(
      visible = !showSplash && showPermPopup && missingPermissions.isNotEmpty() && selectedTab != 2,
      enter = fadeIn(),
      exit = fadeOut(),
      modifier = Modifier.fillMaxSize(),
    ) {
      Box(
        modifier = Modifier
          .fillMaxSize()
          .background(Color.Black.copy(alpha = 0.62f))
          .padding(horizontal = 22.dp),
        contentAlignment = Alignment.Center,
      ) {
        Column(
          modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(30.dp))
            .background(Brush.verticalGradient(listOf(Color(0xFA241650), Color(0xFC140C2E))))
            .border(
              1.dp,
              Brush.linearGradient(listOf(GlassRimTop, GlassRimMid, GlassRimBottom)),
              RoundedCornerShape(30.dp),
            )
            .padding(22.dp),
          verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
          Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
              modifier = Modifier
                .size(42.dp)
                .clip(CircleShape)
                .background(Color(0xFFFF453A).copy(alpha = 0.22f)),
              contentAlignment = Alignment.Center,
            ) {
              Icon(Icons.Rounded.Warning, contentDescription = null, tint = Color(0xFFFF6961), modifier = Modifier.size(22.dp))
            }
            Spacer(Modifier.width(12.dp))
            Column {
              Text("Permissions Required", color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.Bold)
              Text("${missingPermissions.size} crucial permission(s) missing", color = TextSoft, fontSize = 12.sp)
            }
          }

          Text(
            "For incoming AI calls to ring over your screen and carry live voice, please allow:",
            color = TextSoft,
            fontSize = 13.sp,
          )

          Column(
            modifier = Modifier
              .fillMaxWidth()
              .clip(RoundedCornerShape(16.dp))
              .background(Color.Black.copy(alpha = 0.24f))
              .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
          ) {
            missingPermissions.forEach { item ->
              Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.ErrorOutline, contentDescription = null, tint = Color(0xFFFBBF24), modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(8.dp))
                Text(item, color = Color.White.copy(alpha = 0.92f), fontSize = 12.sp)
              }
            }
          }

          Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedButton(
              onClick = {
                showPermPopup = false
                permDeniedWarning = true
              },
              shape = RoundedCornerShape(14.dp),
              modifier = Modifier.weight(1f).height(48.dp),
            ) {
              Text("Deny", color = Color(0xFFFF8A80), fontWeight = FontWeight.SemiBold)
            }
            Button(
              onClick = {
                showPermPopup = false
                selectedTab = 2
              },
              colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xFF2B1958)),
              shape = RoundedCornerShape(14.dp),
              modifier = Modifier.weight(1.3f).height(48.dp),
            ) {
              Text("Open Setup", fontWeight = FontWeight.Bold)
            }
          }
        }
      }
    }

    // Smooth Liquid Glass Splash Screen using logo.png
    AnimatedVisibility(
      visible = showSplash,
      enter = fadeIn(),
      exit = fadeOut(tween(420)),
      modifier = Modifier.fillMaxSize(),
    ) {
      Box(
        modifier = Modifier
          .fillMaxSize()
          .background(
            Brush.verticalGradient(
              colors = listOf(
                Color(0xFF6347A6),
                Color(0xFF2B1958),
                Color(0xFF100926),
              ),
            ),
          ),
        contentAlignment = Alignment.Center,
      ) {
        Column(
          horizontalAlignment = Alignment.CenterHorizontally,
          verticalArrangement = Arrangement.spacedBy(20.dp),
        ) {
          Box(
            modifier = Modifier
              .size(148.dp)
              .shadow(30.dp, RoundedCornerShape(36.dp), clip = false)
              .clip(RoundedCornerShape(36.dp))
              .background(Color.White)
              .border(
                2.dp,
                Brush.linearGradient(listOf(Color.White.copy(alpha = 0.9f), Color.White.copy(alpha = 0.25f))),
                RoundedCornerShape(36.dp),
              ),
            contentAlignment = Alignment.Center,
          ) {
            Image(
              painter = painterResource(id = R.drawable.app_logo),
              contentDescription = "Call My Phone AI",
              contentScale = ContentScale.Crop,
              modifier = Modifier.fillMaxSize(),
            )
          }
          Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
              text = "Call My Phone AI",
              color = Color.White,
              fontSize = 26.sp,
              fontWeight = FontWeight.Bold,
              letterSpacing = (-0.5).sp,
            )
            Spacer(Modifier.height(4.dp))
            Text(
              text = "Direct Wi-Fi Voice Caller",
              color = TextSoft,
              fontSize = 13.sp,
            )
          }
        }
      }
    }
  }
}

@Composable
private fun FloatingPillNavBar(
  selectedTab: Int,
  onSelect: (Int) -> Unit,
  modifier: Modifier = Modifier,
) {
  val items = listOf(
    Triple(0, "Home", Icons.Rounded.Home),
    Triple(1, "Pair", Icons.Rounded.QrCodeScanner),
    Triple(2, "Setup", Icons.Rounded.Tune),
  )

  var prevTab by remember { mutableIntStateOf(selectedTab) }
  val movingRight = selectedTab >= prevTab

  // Liquid Glass trailing animation: leading edge snaps faster, trailing edge glides behind!
  BoxWithConstraints(
    modifier = modifier
      .fillMaxWidth()
      .height(68.dp)
      .shadow(elevation = 28.dp, shape = RoundedCornerShape(999.dp), clip = false)
      .clip(RoundedCornerShape(999.dp))
      .background(Brush.verticalGradient(listOf(GlassPillTop, GlassPillBottom)))
      .border(
        1.dp,
        Brush.linearGradient(listOf(GlassRimTop, GlassRimMid, GlassRimBottom)),
        RoundedCornerShape(999.dp),
      )
      .padding(horizontal = 8.dp, vertical = 7.dp),
  ) {
    val tabWidth = maxWidth / items.size
    val targetLeft = tabWidth * selectedTab
    val targetRight = targetLeft + tabWidth

    val animLeft by animateDpAsState(
      targetValue = targetLeft,
      animationSpec = spring(
        dampingRatio = 0.78f,
        stiffness = if (movingRight) Spring.StiffnessLow else Spring.StiffnessMedium,
      ),
      label = "liquidLeft",
    )
    val animRight by animateDpAsState(
      targetValue = targetRight,
      animationSpec = spring(
        dampingRatio = 0.78f,
        stiffness = if (movingRight) Spring.StiffnessMedium else Spring.StiffnessLow,
      ),
      label = "liquidRight",
    )

    val pillWidth = (animRight - animLeft).coerceAtLeast(tabWidth * 0.8f)

    // Elastic sliding liquid-glass white pill indicator
    Box(
      modifier = Modifier
        .offset(x = animLeft)
        .width(pillWidth)
        .fillMaxHeight()
        .clip(RoundedCornerShape(999.dp))
        .background(
          Brush.verticalGradient(
            listOf(Color.White, Color(0xFFEDE9FE)),
          ),
        )
        .border(
          1.dp,
          Color.White.copy(alpha = 0.85f),
          RoundedCornerShape(999.dp),
        ),
    )

    // Foreground tab buttons
    Row(
      modifier = Modifier.fillMaxSize(),
      verticalAlignment = Alignment.CenterVertically,
    ) {
      items.forEach { (index, label, icon) ->
        val selected = selectedTab == index
        val fg by animateColorAsState(
          targetValue = if (selected) Color(0xFF2B1958) else Color.White.copy(alpha = 0.76f),
          animationSpec = tween(220),
          label = "pillFg",
        )
        Row(
          modifier = Modifier
            .weight(1f)
            .fillMaxHeight()
            .clip(RoundedCornerShape(999.dp))
            .clickable(
              indication = null,
              interactionSource = remember { MutableInteractionSource() },
            ) {
              prevTab = selectedTab
              onSelect(index)
            },
          horizontalArrangement = Arrangement.Center,
          verticalAlignment = Alignment.CenterVertically,
        ) {
          Icon(icon, contentDescription = label, tint = fg, modifier = Modifier.size(21.dp))
          if (selected) {
            Spacer(Modifier.width(6.dp))
            Text(label, color = fg, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
          }
        }
      }
    }
  }
}

@Composable
private fun GlassCard(
  modifier: Modifier = Modifier,
  content: @Composable ColumnScope.() -> Unit,
) {
  Column(
    modifier = modifier
      .fillMaxWidth()
      .clip(RoundedCornerShape(26.dp))
      .background(Brush.verticalGradient(listOf(GlassFillTop, GlassFillBottom)))
      .border(
        1.dp,
        Brush.linearGradient(listOf(GlassRimTop, GlassRimMid, GlassRimBottom)),
        RoundedCornerShape(26.dp),
      )
      .padding(18.dp),
    verticalArrangement = Arrangement.spacedBy(12.dp),
    content = content,
  )
}

@Composable
private fun HomeTab(
  app: AiCallerApp,
  settings: AppSettings,
  conn: ConnectionStatus,
  serverName: String,
  lastError: String?,
  missingCount: Int,
  showDeniedWarning: Boolean,
  onGoPair: () -> Unit,
  onGoSetup: () -> Unit,
) {
  val ctx = LocalContext.current
  val scope = rememberCoroutineScope()
  var callerInput by remember(settings.callerNameOverride) { mutableStateOf(settings.callerNameOverride) }

  val isConnected = conn == ConnectionStatus.CONNECTED
  val statusColor = when (conn) {
    ConnectionStatus.CONNECTED -> AccentGreen
    ConnectionStatus.CONNECTING -> Color(0xFFFBBF24)
    ConnectionStatus.AUTH_ERROR -> Color(0xFFFF453A)
    ConnectionStatus.DISCONNECTED -> Color(0xFF94A3B8)
  }
  val statusTitle = when (conn) {
    ConnectionStatus.CONNECTED -> "Ready for Calls"
    ConnectionStatus.CONNECTING -> "Connecting..."
    ConnectionStatus.AUTH_ERROR -> "Re-pair Needed"
    ConnectionStatus.DISCONNECTED -> "Paused"
  }
  val statusSub = when (conn) {
    ConnectionStatus.CONNECTED -> "Linked to ${serverName.ifBlank { "Laptop Bridge" }}"
    ConnectionStatus.CONNECTING -> "Reaching your laptop on Wi-Fi"
    ConnectionStatus.AUTH_ERROR -> lastError ?: "Pairing token rejected"
    ConnectionStatus.DISCONNECTED -> if (settings.isPaired) "Tap Connect to listen for calls" else "Pair your laptop first"
  }

  val infinite = rememberInfiniteTransition(label = "statusPulse")
  val pulse by infinite.animateFloat(
    initialValue = 1.0f,
    targetValue = if (isConnected) 1.32f else 1.04f,
    animationSpec = infiniteRepeatable(tween(1500, easing = FastOutSlowInEasing), RepeatMode.Reverse),
    label = "pulse",
  )

  Column(
    modifier = Modifier
      .fillMaxSize()
      .verticalScroll(rememberScrollState()),
    verticalArrangement = Arrangement.spacedBy(16.dp),
  ) {
    Spacer(Modifier.height(10.dp))
    Row(
      modifier = Modifier.fillMaxWidth(),
      horizontalArrangement = Arrangement.SpaceBetween,
      verticalAlignment = Alignment.CenterVertically,
    ) {
      Column {
        Text("Call My Phone AI", color = Color.White, fontSize = 27.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.5).sp)
        Text("Direct Wi-Fi Voice Caller", color = TextSoft, fontSize = 13.sp)
      }
      Box(
        modifier = Modifier
          .size(46.dp)
          .clip(RoundedCornerShape(14.dp))
          .background(Color.White)
          .border(1.dp, Brush.linearGradient(listOf(GlassRimTop, GlassRimMid)), RoundedCornerShape(14.dp)),
        contentAlignment = Alignment.Center,
      ) {
        Image(
          painter = painterResource(id = R.drawable.app_logo),
          contentDescription = "App Logo",
          contentScale = ContentScale.Crop,
          modifier = Modifier.fillMaxSize(),
        )
      }
    }

    // Red warning banner if user denied crucial permissions (or any remain missing)
    if (showDeniedWarning || missingCount > 0) {
      Row(
        modifier = Modifier
          .fillMaxWidth()
          .clip(RoundedCornerShape(20.dp))
          .background(Color(0xFFDC2626).copy(alpha = 0.28f))
          .border(1.dp, Color(0xFFFF6961).copy(alpha = 0.65f), RoundedCornerShape(20.dp))
          .clickable { onGoSetup() }
          .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
      ) {
        Icon(Icons.Rounded.Warning, contentDescription = null, tint = Color(0xFFFF8A80), modifier = Modifier.size(22.dp))
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
          Text(
            text = if (showDeniedWarning) "Permission Request Denied" else "$missingCount Permission(s) Missing",
            color = Color(0xFFFFCDD2),
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
          )
          Text(
            text = "Incoming calls or voice may not work. Tap to fix in Setup.",
            color = Color.White.copy(alpha = 0.85f),
            fontSize = 11.sp,
          )
        }
      }
    }

    // Hero status card
    GlassCard {
      Row(verticalAlignment = Alignment.CenterVertically) {
        Box(contentAlignment = Alignment.Center, modifier = Modifier.size(46.dp)) {
          Box(
            modifier = Modifier
              .size(28.dp)
              .scale(pulse)
              .clip(CircleShape)
              .background(statusColor.copy(alpha = 0.28f)),
          )
          Box(
            modifier = Modifier
              .size(16.dp)
              .clip(CircleShape)
              .background(statusColor),
          )
        }
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
          Text(statusTitle, color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
          Text(statusSub, color = TextSoft, fontSize = 12.sp)
        }
      }

      if (settings.wsUrl.isNotBlank()) {
        Text(
          text = settings.wsUrl,
          color = TextDim,
          fontSize = 11.sp,
          modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .background(Color.Black.copy(alpha = 0.20f))
            .padding(horizontal = 10.dp, vertical = 6.dp),
        )
      }

      Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        if (settings.isPaired) {
          Button(
            onClick = { ListenerService.start(ctx) },
            colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xFF2B1958)),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.weight(1f).height(48.dp),
          ) {
            Icon(Icons.Rounded.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
            Text(if (isConnected) "Reconnect" else "Connect", fontWeight = FontWeight.SemiBold)
          }
          OutlinedButton(
            onClick = { ListenerService.stop(ctx) },
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.weight(1f).height(48.dp),
          ) {
            Icon(Icons.Rounded.Pause, contentDescription = null, tint = Color.White, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
            Text("Pause", color = Color.White, fontWeight = FontWeight.SemiBold)
          }
        } else {
          Button(
            onClick = onGoPair,
            colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xFF2B1958)),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth().height(50.dp),
          ) {
            Icon(Icons.Rounded.QrCodeScanner, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
            Text("Pair with Laptop", fontWeight = FontWeight.Bold)
          }
        }
      }
    }

    // Preview call button
    Button(
      onClick = { ListenerService.triggerTestRing(ctx) },
      colors = ButtonDefaults.buttonColors(containerColor = AccentGreen, contentColor = Color(0xFF041409)),
      shape = RoundedCornerShape(22.dp),
      modifier = Modifier
        .fillMaxWidth()
        .height(58.dp),
    ) {
      Icon(Icons.Rounded.Call, contentDescription = null, modifier = Modifier.size(22.dp))
      Spacer(Modifier.width(10.dp))
      Text("Preview Incoming Call", fontSize = 16.sp, fontWeight = FontWeight.Bold)
    }

    // Default caller identity card
    GlassCard {
      Text("Default Caller Name", color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
      OutlinedTextField(
        value = callerInput,
        onValueChange = { callerInput = it },
        singleLine = true,
        shape = RoundedCornerShape(16.dp),
        colors = OutlinedTextFieldDefaults.colors(
          focusedTextColor = Color.White,
          unfocusedTextColor = Color.White,
          focusedBorderColor = Color.White.copy(alpha = 0.7f),
          unfocusedBorderColor = Color.White.copy(alpha = 0.25f),
          focusedContainerColor = Color.Black.copy(alpha = 0.16f),
          unfocusedContainerColor = Color.Black.copy(alpha = 0.16f),
        ),
        placeholder = { Text("Jarvis", color = TextDim) },
        modifier = Modifier.fillMaxWidth(),
      )
      Button(
        onClick = { scope.launch { app.settingsStore.saveCallerName(callerInput) } },
        shape = RoundedCornerShape(14.dp),
        colors = ButtonDefaults.buttonColors(containerColor = Color.White.copy(alpha = 0.18f), contentColor = Color.White),
        modifier = Modifier.fillMaxWidth().height(46.dp),
      ) {
        Text("Save Name", fontWeight = FontWeight.SemiBold)
      }
      Text(
        "Your laptop/AI can override this name per call without touching the app.",
        color = TextDim,
        fontSize = 11.sp,
      )
    }

    Spacer(Modifier.height(100.dp))
  }
}

@Composable
private fun PairTab(app: AiCallerApp, settings: AppSettings) {
  val ctx = LocalContext.current
  val scope = rememberCoroutineScope()
  var jsonInput by remember { mutableStateOf("") }
  var feedback by remember { mutableStateOf<String?>(null) }

  fun applyPairingJson(raw: String) {
    runCatching {
      val parsed = protocolJson.decodeFromString(PairingPayload.serializer(), raw.trim())
      require(parsed.url.isNotBlank() && parsed.token.isNotBlank()) { "Missing url or token" }
      scope.launch {
        app.settingsStore.savePairing(parsed.url, parsed.token, parsed.certPin, parsed.callerName)
        ListenerService.start(ctx)
        feedback = "Paired! Connecting to ${parsed.url}"
      }
    }.onFailure {
      feedback = "Invalid pairing JSON: ${it.message}"
    }
  }

  val qrLauncher = rememberLauncherForActivityResult(ScanContract()) { result ->
    if (!result.contents.isNullOrBlank()) {
      jsonInput = result.contents
      applyPairingJson(result.contents)
    }
  }

  Column(
    modifier = Modifier
      .fillMaxSize()
      .verticalScroll(rememberScrollState()),
    verticalArrangement = Arrangement.spacedBy(16.dp),
  ) {
    Spacer(Modifier.height(10.dp))
    Text("Pair Laptop", color = Color.White, fontSize = 27.sp, fontWeight = FontWeight.Bold)
    Text("Open http://127.0.0.1:8788/ on your laptop and scan the QR code.", color = TextSoft, fontSize = 13.sp)

    Button(
      onClick = {
        val opts = ScanOptions().apply {
          setPrompt("Scan the QR code from your AI Caller dashboard")
          setBeepEnabled(false)
          setOrientationLocked(false)
        }
        qrLauncher.launch(opts)
      },
      colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xFF2B1958)),
      shape = RoundedCornerShape(22.dp),
      modifier = Modifier
        .fillMaxWidth()
        .height(60.dp),
    ) {
      Icon(Icons.Rounded.QrCodeScanner, contentDescription = null, modifier = Modifier.size(22.dp))
      Spacer(Modifier.width(10.dp))
      Text("Scan Dashboard QR Code", fontSize = 16.sp, fontWeight = FontWeight.Bold)
    }

    GlassCard {
      Text("Manual Pairing JSON", color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
      OutlinedTextField(
        value = jsonInput,
        onValueChange = { jsonInput = it },
        minLines = 4,
        shape = RoundedCornerShape(16.dp),
        colors = OutlinedTextFieldDefaults.colors(
          focusedTextColor = Color.White,
          unfocusedTextColor = Color.White,
          focusedBorderColor = Color.White.copy(alpha = 0.7f),
          unfocusedBorderColor = Color.White.copy(alpha = 0.25f),
          focusedContainerColor = Color.Black.copy(alpha = 0.16f),
          unfocusedContainerColor = Color.Black.copy(alpha = 0.16f),
        ),
        placeholder = { Text("{\"v\":1,\"url\":\"wss://...\",\"token\":\"...\"}", color = TextDim) },
        modifier = Modifier.fillMaxWidth(),
      )
      Button(
        onClick = { applyPairingJson(jsonInput) },
        shape = RoundedCornerShape(14.dp),
        colors = ButtonDefaults.buttonColors(containerColor = AccentPurple, contentColor = Color.White),
        modifier = Modifier.fillMaxWidth().height(48.dp),
      ) {
        Text("Save & Connect", fontWeight = FontWeight.Bold)
      }
    }

    if (feedback != null) {
      GlassCard {
        Text(feedback!!, color = AccentCyan, fontSize = 13.sp)
      }
    }
    if (settings.isPaired) {
      Text("Currently paired: ${settings.wsUrl}", color = TextDim, fontSize = 12.sp)
    }

    Spacer(Modifier.height(100.dp))
  }
}

@Composable
private fun SetupTab(
  app: AiCallerApp,
  settings: AppSettings,
  onPermissionsChanged: () -> Unit,
) {
  val ctx = LocalContext.current
  val lifecycleOwner = LocalLifecycleOwner.current
  val scope = rememberCoroutineScope()
  var refreshTick by remember { mutableIntStateOf(0) }

  // Auto-refresh checkmarks immediately when returning from Android Settings
  DisposableEffect(lifecycleOwner) {
    val obs = LifecycleEventObserver { _, event ->
      if (event == Lifecycle.Event.ON_RESUME) {
        refreshTick++
        onPermissionsChanged()
      }
    }
    lifecycleOwner.lifecycle.addObserver(obs)
    onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
  }

  val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
    refreshTick++
    onPermissionsChanged()
  }
  val ringtoneLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
    if (uri != null) {
      scope.launch {
        val copied = copyRingtoneToPrivateStorage(ctx, uri)
        if (copied != null) {
          app.settingsStore.saveRingtone(copied.first, copied.second)
        }
      }
    }
  }

  val hasMic = ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
  val hasNotif = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
    ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
  val hasFsi = Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE ||
    ctx.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()
  val hasOverlay = Settings.canDrawOverlays(ctx)
  val hasBattery = ctx.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(ctx.packageName)

  @Suppress("UNUSED_EXPRESSION")
  refreshTick

  Column(
    modifier = Modifier
      .fillMaxSize()
      .verticalScroll(rememberScrollState()),
    verticalArrangement = Arrangement.spacedBy(14.dp),
  ) {
    Spacer(Modifier.height(10.dp))
    Text("Setup", color = Color.White, fontSize = 27.sp, fontWeight = FontWeight.Bold)

    // Call Experience Toggles
    GlassCard {
      Text("Call Experience", color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)

      GlassToggleRow(
        icon = Icons.Rounded.Timer,
        title = "Show Call Timer",
        subtitle = "Display live MM:SS duration during calls",
        checked = settings.showCallTimer,
        onCheckedChange = { scope.launch { app.settingsStore.setShowCallTimer(it) } },
      )
      GlassToggleRow(
        icon = Icons.Rounded.NotificationsOff,
        title = "Hide Call Notification",
        subtitle = "Pop only the full-screen call UI",
        checked = settings.suppressCallNotification,
        onCheckedChange = { scope.launch { app.settingsStore.setSuppressCallNotification(it) } },
      )
      GlassToggleRow(
        icon = Icons.Rounded.MusicNote,
        title = "Ring on Silent Mode",
        subtitle = "Use alarm stream when muted",
        checked = settings.overrideSilentMode,
        onCheckedChange = { scope.launch { app.settingsStore.setOverrideSilent(it) } },
      )
      GlassToggleRow(
        icon = Icons.Rounded.Settings,
        title = "Force Software Echo Cancel",
        subtitle = "Enable if speakerphone echoes",
        checked = settings.forceSoftwareAec,
        onCheckedChange = { scope.launch { app.settingsStore.setForceSoftwareAec(it) } },
      )
    }

    // Ringtone card
    GlassCard {
      Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Rounded.MusicNote, contentDescription = null, tint = Color.White)
        Spacer(Modifier.width(10.dp))
        Column {
          Text("Custom Ringtone", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
          Text(settings.ringtoneLabel, color = TextSoft, fontSize = 12.sp)
        }
      }
      Button(
        onClick = { ringtoneLauncher.launch(arrayOf("audio/*")) },
        shape = RoundedCornerShape(14.dp),
        colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xFF2B1958)),
        modifier = Modifier.fillMaxWidth().height(46.dp),
      ) {
        Text("Pick Audio File (MP3 / OGG / WAV)", fontWeight = FontWeight.SemiBold)
      }
    }

    // Permissions card
    GlassCard {
      Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
      ) {
        Text("Permissions", color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
        Text(
          text = "Refresh",
          color = AccentCyan,
          fontSize = 13.sp,
          fontWeight = FontWeight.Medium,
          modifier = Modifier.clickable {
            refreshTick++
            onPermissionsChanged()
          },
        )
      }

      PermissionRow("Microphone", "For two-way voice", hasMic) {
        permLauncher.launch(arrayOf(Manifest.permission.RECORD_AUDIO))
      }
      PermissionRow("Notifications", "Required for service", hasNotif) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
          permLauncher.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS))
        }
      }
      PermissionRow("Full-Screen Call", "Wake over lock screen", hasFsi) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
          ctx.startActivity(
            Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT).apply {
              data = Uri.parse("package:${ctx.packageName}")
            },
          )
        }
      }
      PermissionRow("Display Over Apps", "Pop up over any app", hasOverlay) {
        ctx.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${ctx.packageName}")))
      }
      PermissionRow("Battery Unrestricted", "Stops HyperOS sleep", hasBattery) {
        ctx.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${ctx.packageName}")))
      }
    }

    Spacer(Modifier.height(100.dp))
  }
}

@Composable
private fun GlassToggleRow(
  icon: ImageVector,
  title: String,
  subtitle: String,
  checked: Boolean,
  onCheckedChange: (Boolean) -> Unit,
) {
  Row(
    modifier = Modifier.fillMaxWidth(),
    horizontalArrangement = Arrangement.SpaceBetween,
    verticalAlignment = Alignment.CenterVertically,
  ) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.weight(1f)) {
      Icon(icon, contentDescription = null, tint = Color.White.copy(alpha = 0.85f), modifier = Modifier.size(20.dp))
      Spacer(Modifier.width(12.dp))
      Column {
        Text(title, color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.Medium)
        Text(subtitle, color = TextDim, fontSize = 11.sp)
      }
    }
    Switch(
      checked = checked,
      onCheckedChange = onCheckedChange,
      colors = SwitchDefaults.colors(
        checkedThumbColor = Color.White,
        checkedTrackColor = AccentGreen,
        uncheckedThumbColor = Color.White.copy(alpha = 0.85f),
        uncheckedTrackColor = Color.White.copy(alpha = 0.18f),
      ),
    )
  }
}

@Composable
private fun PermissionRow(title: String, subtitle: String, granted: Boolean, onFix: () -> Unit) {
  Row(
    modifier = Modifier.fillMaxWidth(),
    verticalAlignment = Alignment.CenterVertically,
    horizontalArrangement = Arrangement.SpaceBetween,
  ) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.weight(1f)) {
      Icon(
        imageVector = if (granted) Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline,
        contentDescription = null,
        tint = if (granted) AccentGreen else Color(0xFFFBBF24),
        modifier = Modifier.size(22.dp),
      )
      Spacer(Modifier.width(12.dp))
      Column {
        Text(title, color = Color.White, fontWeight = FontWeight.Medium, fontSize = 14.sp)
        Text(subtitle, color = TextDim, fontSize = 11.sp)
      }
    }
    if (!granted) {
      Button(
        onClick = onFix,
        shape = RoundedCornerShape(12.dp),
        colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xFF2B1958)),
      ) {
        Text("Grant", fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
      }
    }
  }
}

private fun copyRingtoneToPrivateStorage(context: Context, uri: Uri): Pair<String, String>? {
  return runCatching {
    var displayName = "custom_ringtone.mp3"
    context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
      if (c.moveToFirst()) displayName = c.getString(0) ?: displayName
    }
    val dir = File(context.filesDir, "ringtones").apply { mkdirs() }
    val dest = File(dir, "active_ringtone")
    context.contentResolver.openInputStream(uri)?.use { input ->
      dest.outputStream().use { output -> input.copyTo(output) }
    } ?: return null
    dest.absolutePath to displayName
  }.getOrNull()
}
