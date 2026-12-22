package io.kielcanal.ingestion

import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.runApplication

@SpringBootApplication
class IngestionApplication

@Suppress("SpreadOperator")
fun main(args: Array<String>) {
    runApplication<IngestionApplication>(*args)
}
