pluginManagement {
    includeBuild("build-logic")
    repositories {
        gradlePluginPortal()
        mavenCentral()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        mavenCentral()
    }
}

rootProject.name = "kiel-kanal-live-traffic"

include(
    ":libs:domain",
    ":libs:geo",
    ":libs:events",
    ":libs:ais-decoder",
    ":apps:ingestion",
    ":apps:processor",
    ":apps:api",
)
