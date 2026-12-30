plugins {
    id("com.android.application")
}

android {
    namespace = "com.sajal.sukuna"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.sajal.sukuna"
        minSdk = 26
        targetSdk = 36
        versionCode = 4
        versionName = "2.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.appcompat:appcompat:1.8.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
