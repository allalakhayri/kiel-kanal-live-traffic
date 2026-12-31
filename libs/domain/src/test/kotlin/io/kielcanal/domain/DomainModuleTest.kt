package io.kielcanal.domain

import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test

class DomainModuleTest {
    @Test
    fun `exposes module name`() {
        assertEquals("domain", DomainModule.NAME)
    }
}
