plugins {
    id("kct.spring-boot-app")
}

dependencies {
    implementation(project(":libs:domain"))
    implementation(project(":libs:geo"))
    implementation(project(":libs:events"))
    implementation(project(":libs:ais-decoder"))
}
