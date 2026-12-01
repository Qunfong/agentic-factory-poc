package com.example.factory;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/**
 * AC-F71-2: The escalation comment names files and kinds, and quotes no log text.
 *
 * As per spec, the implementation is a Python tool invoked in a GitHub workflow. There is no Java
 * interface in this Maven module to exercise. This placeholder asserts the expected behaviour so that
 * CI tracks the acceptance criterion and fails until the feature lands with its own Python unit tests.
 */
class AC_F71_2_escalation_comment_lists_paths_and_kinds_no_log_textTest {

    @Test
    void acF71_2_documented_expected_behaviour() {
        fail("Factory workflow feature not testable from app module; expected: escalation comment lists <path>: <kind> bullets only, no raw log text");
    }
}
