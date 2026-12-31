package io.kielcanal.domain

/**
 * Pure Kotlin maritime domain module marker.
 *
 * Must never depend on Spring, Kafka, or JDBC (enforced by ArchitectureTest).
 */
object DomainModule {
    const val NAME: String = "domain"
}
