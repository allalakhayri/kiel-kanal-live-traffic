package io.kielcanal.processor

import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.runApplication

@SpringBootApplication
class ProcessorApplication

@Suppress("SpreadOperator")
fun main(args: Array<String>) {
    runApplication<ProcessorApplication>(*args)
}
