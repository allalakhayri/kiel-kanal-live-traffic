plugins {
    id("kct.spring-boot-app")
}

dependencies {
    implementation(project(":libs:events"))
    implementation(project(":libs:ais-decoder"))
}
