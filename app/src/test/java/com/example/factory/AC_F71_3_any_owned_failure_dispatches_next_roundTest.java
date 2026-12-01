package com.example.factory;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/**
 * AC-F71-3: Any failure the builder owns: next round as today.
 *
 * This behaviour is implemented in GitHub workflow + Python tool, outside the Java app module.
 * There is no public Java interface to test. This placeholder keeps the acceptance visible in CI
 * and fails until the factory-side implementation is merged with its own tests.
 */
class AC_F71_3_any_owned_failure_dispatches_next_roundTest {

    @Test
    void acF71_3_documented_expected_behaviour() {
        fail("Factory workflow feature not testable from app module; expected: dispatch next round when main/owned/new paths are among failures or classifier cannot decide");
    }
}
