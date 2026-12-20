package com.eigread.android.capability

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DeviceCapabilityDetectorTest {

    @Test
    fun lowRamDeviceSelectsLiteTier() {
        val profile = DeviceCapabilityDetector.classify(
            HardwareSnapshot(totalRamMb = 3072, availableRamMb = 900, freeStorageMb = 8000, cpuCores = 4)
        )
        assertEquals(DeviceTier.LITE, profile.tier)
        assertFalse(profile.allowKokoroInt8)
        assertEquals(VisionModelChoice.NONE, profile.recommendedVisionModel)
        assertEquals(720, profile.captureMaxWidthPx)
    }

    @Test
    fun midRangeDeviceSelectsBalancedTier() {
        val profile = DeviceCapabilityDetector.classify(
            HardwareSnapshot(totalRamMb = 6144, availableRamMb = 2500, freeStorageMb = 3000, cpuCores = 8)
        )
        assertEquals(DeviceTier.BALANCED, profile.tier)
        assertTrue(profile.allowKokoroInt8)
        assertEquals(VisionModelChoice.SMOLVLM2_500M, profile.recommendedVisionModel)
        assertEquals(900, profile.captureMaxWidthPx)
    }

    @Test
    fun flagshipDeviceSelectsProTier() {
        val profile = DeviceCapabilityDetector.classify(
            HardwareSnapshot(totalRamMb = 12288, availableRamMb = 5000, freeStorageMb = 20000, cpuCores = 8)
        )
        assertEquals(DeviceTier.PRO, profile.tier)
        assertTrue(profile.allowKokoroInt8)
        assertEquals(VisionModelChoice.GEMMA4_E2B, profile.recommendedVisionModel)
        assertEquals(1080, profile.captureMaxWidthPx)
    }

    @Test
    fun lowStorageForcesLiteEvenWithHighRam() {
        val profile = DeviceCapabilityDetector.classify(
            HardwareSnapshot(totalRamMb = 8192, availableRamMb = 4000, freeStorageMb = 500, cpuCores = 8)
        )
        assertEquals(DeviceTier.LITE, profile.tier)
    }

    @Test
    fun memoryPressureStepsDownGracefully() {
        val pro = DeviceCapabilityDetector.classify(
            HardwareSnapshot(totalRamMb = 12288, availableRamMb = 5000, freeStorageMb = 20000, cpuCores = 8)
        )
        val stepped1 = DeviceCapabilityDetector.stepDownOnMemoryPressure(pro)
        assertEquals(DeviceTier.BALANCED, stepped1.tier)
        val stepped2 = DeviceCapabilityDetector.stepDownOnMemoryPressure(stepped1)
        assertEquals(DeviceTier.LITE, stepped2.tier)
    }
}
