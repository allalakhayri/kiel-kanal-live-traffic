package io.kielcanal.geo

import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test

class GeoModuleTest {
    @Test
    fun `exposes module name`() {
        assertEquals("geo", GeoModule.NAME)
    }
}
