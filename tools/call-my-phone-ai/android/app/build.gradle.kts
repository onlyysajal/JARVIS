plugins {
  alias(libs.plugins.android.application)
  alias(libs.plugins.compose.compiler)
  alias(libs.plugins.kotlin.serialization)
}

android {
  namespace = "com.example.aicaller"
  compileSdk = 36
  defaultConfig {
    applicationId = "com.example.aicaller"
    minSdk = 26
    targetSdk = 35
    versionCode = 9
    versionName = "1.0.1"
    ndk {
      // Most modern Android phones are arm64-v8a — cuts APK size dramatically
      abiFilters += listOf("arm64-v8a")
    }
  }

  val hasReleaseSigning =
    rootProject.file("local.keystore").exists() &&
      !System.getenv("AICALLER_STORE_PASS").isNullOrBlank() &&
      !System.getenv("AICALLER_KEY_PASS").isNullOrBlank()

  signingConfigs {
    if (hasReleaseSigning) {
      create("release") {
        storeFile = rootProject.file("local.keystore")
        storePassword = System.getenv("AICALLER_STORE_PASS")
        keyAlias = System.getenv("AICALLER_KEY_ALIAS") ?: "aicaller"
        keyPassword = System.getenv("AICALLER_KEY_PASS")
      }
    }
  }

  buildTypes {
    release {
      isMinifyEnabled = false
      if (hasReleaseSigning) {
        signingConfig = signingConfigs.getByName("release")
      }
      proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
    }
  }
  compileOptions {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
  }
  buildFeatures {
    compose = true
    aidl = false
    buildConfig = false
    shaders = false
  }

  packaging {
    resources {
      excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
  }
}

kotlin {
  jvmToolchain(17)
}

dependencies {
  val composeBom = platform(libs.androidx.compose.bom)
  implementation(composeBom)
  androidTestImplementation(composeBom)

  implementation(libs.androidx.core.ktx)
  implementation(libs.androidx.lifecycle.runtime.ktx)
  implementation(libs.androidx.activity.compose)
  implementation(libs.androidx.lifecycle.runtime.compose)
  implementation(libs.androidx.lifecycle.viewmodel.compose)

  implementation(libs.androidx.compose.ui)
  implementation(libs.androidx.compose.ui.tooling.preview)
  implementation(libs.androidx.compose.material3)
  implementation("androidx.compose.material:material-icons-extended")
  debugImplementation(libs.androidx.compose.ui.tooling)

  // WebRTC (wideband Opus + built-in HW/SW echo cancellation)
  implementation("io.getstream:stream-webrtc-android:1.3.10")

  // Signaling WebSocket with SHA-256 cert pinning
  implementation("com.squareup.okhttp3:okhttp:4.12.0")

  // Persistent pairing & preferences
  implementation("androidx.datastore:datastore-preferences:1.1.4")

  // JSON protocol
  implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.8.0")

  // Offline QR scanner (works without Play Services)
  implementation("com.journeyapps:zxing-android-embedded:4.3.0")

  testImplementation(libs.junit)
  testImplementation(libs.kotlinx.coroutines.test)
  androidTestImplementation(libs.androidx.compose.ui.test.junit4)
  debugImplementation(libs.androidx.compose.ui.test.manifest)
  androidTestImplementation(libs.androidx.test.core)
  androidTestImplementation(libs.androidx.test.ext.junit)
  androidTestImplementation(libs.androidx.test.runner)
  androidTestImplementation(libs.androidx.test.espresso.core)

  implementation(libs.androidx.navigation3.ui)
  implementation(libs.androidx.navigation3.runtime)
  implementation(libs.androidx.lifecycle.viewmodel.navigation3)
}
