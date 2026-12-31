plugins {
  alias(libs.plugins.android.application)
  alias(libs.plugins.compose.compiler)
  alias(libs.plugins.kotlin.serialization)
  id("com.chaquo.python")
}

val plannerRulesVersion = Regex("(?m)^RULES_VERSION = \"([^\"]+)\"")
    .find(file("src/main/python/mobile_bridge.py").readText())!!.groupValues[1]

android {
    namespace = "com.example.pokemmobreederhelper"
    compileSdk = 36
    defaultConfig {
        applicationId = "com.example.pokemmobreederhelper"
        minSdk = 26
        targetSdk = 36
        versionCode = 34
        versionName = "0.10.16"
        buildConfigField("String", "PLANNER_RULES_VERSION", "\"$plannerRulesVersion\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk {
          abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    if (providers.gradleProperty("isolatedDeviceTests").orNull == "true") {
      sourceSets.getByName("debug") {
        kotlin.srcDir("src/deviceTestFixtures/java")
        manifest.srcFile("src/deviceTestFixtures/AndroidManifest.xml")
      }
    }

    buildTypes {
        debug {
            // Instrumentation fixtures must never clear the installed user app.
            if (providers.gradleProperty("isolatedDeviceTests").orNull == "true") {
                applicationIdSuffix = ".devtest"
                // The isolated test app must not be confused with the installed user app.
                resValue("string", "app_name", "孵蛋助手测试版")
            }
        }
        release {
            isMinifyEnabled = false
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
      buildConfig = true
      resValues = true
      shaders = false
    }

    packaging {
      resources {
        excludes += "/META-INF/{AL2.0,LGPL2.1}"
      }
    }
}

kotlin {
    jvmToolchain(21)
}

val plannerPythonDir = layout.buildDirectory.dir("generated/python/planner")
val syncPlannerPython by tasks.registering(Sync::class) {
  from(rootProject.projectDir.parentFile) {
    rootProject.file("planner-modules.txt").readLines()
      .map { it.substringBefore("#").trim() }
      .filter { it.isNotEmpty() }
      .forEach { include(it) }
    include("data/**")
  }
  into(plannerPythonDir)
}

chaquopy {
  defaultConfig {
    version = "3.12"
    buildPython(providers.gradleProperty("plannerBuildPython").getOrElse(
      rootProject.projectDir.parentFile.resolve(".runtime/python312/python.exe").absolutePath))
  }
  sourceSets {
    getByName("main") {
      srcDir(plannerPythonDir)
    }
  }
}

// The offline 平行五通 guide is shared with Windows; the pixel font comes from res/font instead.
abstract class SyncParallelGuide : DefaultTask() {
  @get:InputDirectory @get:PathSensitive(PathSensitivity.RELATIVE) abstract val source: DirectoryProperty
  @get:OutputDirectory abstract val output: DirectoryProperty
  @get:javax.inject.Inject abstract val files: FileSystemOperations

  @TaskAction fun copy() {
    files.sync {
      from(source) { exclude("self-test.js", "manifest.json", "assets/fonts/**") }
      into(output.dir("parallel-guide"))
    }
  }
}

val syncParallelGuide by tasks.registering(SyncParallelGuide::class) {
  source.set(rootProject.layout.projectDirectory.dir("../assets/parallel-guide"))
  output.set(layout.buildDirectory.dir("generated/assets/guide"))
}

androidComponents {
  onVariants { variant -> variant.sources.assets?.addGeneratedSourceDirectory(syncParallelGuide, SyncParallelGuide::output) }
}

tasks.named("preBuild").configure {
  dependsOn(syncPlannerPython)
}

tasks.matching { it.name.endsWith("PythonSources") }.configureEach {
  dependsOn(syncPlannerPython)
}

dependencies {
  val composeBom = platform(libs.androidx.compose.bom)
  implementation(composeBom)
  androidTestImplementation(composeBom)

  // Bundled Chinese/Latin OCR model: available without a first-run model download.
  implementation(libs.mlkit.text.chinese)
  implementation(libs.androidx.exif)

  // Core Android dependencies
  implementation(libs.androidx.core.ktx)
  implementation(libs.androidx.lifecycle.runtime.ktx)
  implementation(libs.androidx.activity.compose)

  // Arch Components
  implementation(libs.androidx.lifecycle.runtime.compose)
  implementation(libs.androidx.lifecycle.viewmodel.compose)

  // Compose
  implementation(libs.androidx.compose.ui)
  implementation(libs.androidx.compose.ui.tooling.preview)
  implementation(libs.androidx.compose.material3)
  implementation(libs.kotlinx.serialization.json)
  // Tooling
  debugImplementation(libs.androidx.compose.ui.tooling)
  // Instrumented tests
  androidTestImplementation(libs.androidx.compose.ui.test.junit4)
  debugImplementation(libs.androidx.compose.ui.test.manifest)

  // Local tests: jUnit, coroutines, Android runner
  testImplementation(libs.junit)
  testImplementation(libs.kotlinx.coroutines.test)

  // Instrumented tests: jUnit rules and runners
  androidTestImplementation(libs.androidx.test.core)
  androidTestImplementation(libs.androidx.test.ext.junit)
  androidTestImplementation(libs.androidx.test.runner)
  androidTestImplementation(libs.androidx.test.espresso.core)

  // Navigation
  implementation(libs.androidx.navigation3.ui)
  implementation(libs.androidx.navigation3.runtime)
  implementation(libs.androidx.lifecycle.viewmodel.navigation3)
}
