plugins {
    id("kct.spring-boot-app")
}

dependencies {
    implementation(platform(libs.springAi.bom))
    implementation(project(":libs:events"))
    implementation(project(":libs:geo"))
}
