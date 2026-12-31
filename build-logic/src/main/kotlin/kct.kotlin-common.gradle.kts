import dev.detekt.gradle.extensions.DetektExtension
import org.gradle.api.artifacts.VersionCatalogsExtension
import org.gradle.kotlin.dsl.configure
import org.gradle.kotlin.dsl.getByType
import org.jetbrains.kotlin.gradle.dsl.KotlinJvmProjectExtension

plugins {
    id("org.jetbrains.kotlin.jvm")
    id("org.jlleitschuh.gradle.ktlint")
    id("dev.detekt")
    id("kct.testing")
}

val libs = extensions.getByType<VersionCatalogsExtension>().named("libs")
val javaVersion = libs.findVersion("java").get().requiredVersion.toInt()

group = "io.kielcanal"
version = "0.1.0-SNAPSHOT"

configure<KotlinJvmProjectExtension> {
    jvmToolchain(javaVersion)
    compilerOptions {
        freeCompilerArgs.addAll(
            "-Xjsr305=strict",
            "-Werror",
        )
    }
}

configure<DetektExtension> {
    buildUponDefaultConfig.set(true)
    allRules.set(false)
    config.setFrom(rootProject.file("config/detekt/detekt.yml"))
}
