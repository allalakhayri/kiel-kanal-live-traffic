package io.kielcanal.geo

/**
 * Pure Kotlin canal geometry and linear-referencing module marker.
 *
 * Must never depend on Spring, Kafka, or JDBC (enforced by ArchitectureTest).
 */
object GeoModule {
    const val NAME: String = "geo"
}
