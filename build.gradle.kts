// Root project: holds only repository-wide architecture tests and aggregated Kover coverage.
// Module build logic lives in build-logic/ convention plugins (never allprojects/subprojects blocks).

plugins {
    id("kct.kotlin-common")
}

group = "io.kielcanal"
version = "0.1.0-SNAPSHOT"

dependencies {
    testImplementation(project(":libs:domain"))
    testImplementation(project(":libs:geo"))
    testImplementation(project(":libs:events"))
    testImplementation(project(":libs:ais-decoder"))
    testImplementation(project(":apps:ingestion"))
    testImplementation(project(":apps:processor"))
    testImplementation(project(":apps:api"))
    testImplementation(libs.archunit.junit5)

    // Aggregate coverage across all modules into a single root report
    kover(project(":libs:domain"))
    kover(project(":libs:geo"))
    kover(project(":libs:events"))
    kover(project(":libs:ais-decoder"))
    kover(project(":apps:ingestion"))
    kover(project(":apps:processor"))
    kover(project(":apps:api"))
}

// Spring Boot app jars are executable by default (bootJar); depend on plain jars for ArchUnit test classpath
// while keeping bootJar intact for deployment.
tasks.test {
    systemProperty("kct.repoRoot", rootDir.absolutePath)
}
