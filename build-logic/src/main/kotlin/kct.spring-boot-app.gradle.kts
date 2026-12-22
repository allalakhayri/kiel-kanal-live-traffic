import org.gradle.api.artifacts.VersionCatalogsExtension
import org.gradle.kotlin.dsl.dependencies
import org.gradle.kotlin.dsl.getByType

plugins {
    id("kct.kotlin-common")
    id("org.jetbrains.kotlin.plugin.spring")
    id("org.springframework.boot")
}

val libs = extensions.getByType<VersionCatalogsExtension>().named("libs")

dependencies {
    "implementation"(platform(libs.findLibrary("springBoot-dependencies").get()))
    "implementation"(libs.findLibrary("springBoot-starter").get())
    "testImplementation"(libs.findLibrary("springBoot-starter-test").get())
}
