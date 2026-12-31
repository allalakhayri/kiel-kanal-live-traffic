package io.kielcanal

import com.tngtech.archunit.core.importer.ClassFileImporter
import com.tngtech.archunit.core.importer.ImportOption
import com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import java.nio.file.Files
import java.nio.file.Path
import kotlin.io.path.extension
import kotlin.io.path.readLines

/**
 * Enforces the module boundaries documented in docs/architecture/02-system-architecture.md §3:
 *  - libs/domain and libs/geo must stay pure Kotlin (no Spring, Kafka, or JDBC).
 *  - App deployables under apps/ must never depend on each other.
 *  - Only apps/api may depend on Spring AI.
 */
class ArchitectureTest {
    private val importedClasses =
        ClassFileImporter()
            .withImportOption(ImportOption.DoNotIncludeTests())
            .importPackages("io.kielcanal")

    @Test
    fun `domain and geo must not depend on Spring, Kafka, or JDBC (bytecode)`() {
        val rule =
            noClasses()
                .that()
                .resideInAnyPackage("io.kielcanal.domain..", "io.kielcanal.geo..")
                .should()
                .dependOnClassesThat()
                .resideInAnyPackage(
                    "org.springframework..",
                    "org.apache.kafka..",
                    "java.sql..",
                    "javax.sql..",
                )
        rule.check(importedClasses)
    }

    @Test
    fun `domain and geo sources must not import Spring, Kafka, or JDBC`() {
        val forbiddenPrefixes =
            listOf(
                "org.springframework.",
                "org.apache.kafka.",
                "java.sql.",
                "javax.sql.",
            )
        assertNoForbiddenImports(
            sourceRoots = listOf("libs/domain/src/main/kotlin", "libs/geo/src/main/kotlin"),
            forbiddenPrefixes = forbiddenPrefixes,
        )
    }

    @Test
    fun `apps must not depend on each other`() {
        val appPackages =
            mapOf(
                "ingestion" to "io.kielcanal.ingestion..",
                "processor" to "io.kielcanal.processor..",
                "api" to "io.kielcanal.api..",
            )
        appPackages.forEach { (appName, ownPackage) ->
            val otherPackages = appPackages.filterKeys { it != appName }.values.toTypedArray()
            noClasses()
                .that()
                .resideInAPackage(ownPackage)
                .should()
                .dependOnClassesThat()
                .resideInAnyPackage(*otherPackages)
                .check(importedClasses)
        }
    }

    @Test
    fun `only apps api may depend on Spring AI`() {
        val rule =
            noClasses()
                .that()
                .resideOutsideOfPackage("io.kielcanal.api..")
                .should()
                .dependOnClassesThat()
                .resideInAPackage("org.springframework.ai..")
        rule.check(importedClasses)

        assertNoForbiddenImports(
            sourceRoots =
                listOf(
                    "libs/domain/src/main/kotlin",
                    "libs/geo/src/main/kotlin",
                    "libs/events/src/main/kotlin",
                    "libs/ais-decoder/src/main/kotlin",
                    "apps/ingestion/src/main/kotlin",
                    "apps/processor/src/main/kotlin",
                ),
            forbiddenPrefixes = listOf("org.springframework.ai."),
        )
    }

    private fun assertNoForbiddenImports(
        sourceRoots: List<String>,
        forbiddenPrefixes: List<String>,
    ) {
        val repoRoot = Path.of(System.getProperty("kct.repoRoot", "."))
        val violations = mutableListOf<String>()

        for (relativeRoot in sourceRoots) {
            val root = repoRoot.resolve(relativeRoot)
            if (!Files.exists(root)) continue
            Files.walk(root).use { stream ->
                stream
                    .filter { Files.isRegularFile(it) && it.extension == "kt" }
                    .forEach { file ->
                        file.readLines().forEachIndexed { idx, line ->
                            val trimmed = line.trim()
                            if (trimmed.startsWith("import ")) {
                                val imported = trimmed.removePrefix("import ").trim()
                                if (forbiddenPrefixes.any { imported.startsWith(it) }) {
                                    violations.add("${repoRoot.relativize(file)}:${idx + 1} -> $trimmed")
                                }
                            }
                        }
                    }
            }
        }

        assertTrue(
            violations.isEmpty(),
            "Forbidden architecture imports detected:\n${violations.joinToString("\n")}",
        )
    }
}
