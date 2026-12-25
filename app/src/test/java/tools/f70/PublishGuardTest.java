package tools.f70;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.fail;

/**
 * F70 WI-1 tests: tester publish guard accepts modifications to declared existing test files,
 * never fewer test methods; builder still never touches tests.
 *
 * Note: The observable behaviour for these ACs is implemented in Python tooling under tools/**,
 * which is outside the Java runtime of this app. Per factory test rules, we can only add Java tests
 * under app/src/test/java and have no shell or git access here to drive the Python publish guard.
 * These tests are placeholders that express the intended behaviours and are expected to fail until
 * an integration harness exists to exercise the Python guard from Java tests or until Python tests
 * under tools/tests are allowed in this track.
 */
public class PublishGuardTest {

    @Test
    void ac_f70_1_accepts_declared_existing_test_modification() {
        fail("AC-F70-1 requires testing Python publish guard behaviour (tester modifies declared existing test file). Cannot exercise from Java app tests.");
    }

    @Test
    void ac_f70_2_rejects_undeclared_or_delete_or_rename() {
        fail("AC-F70-2 requires testing Python publish guard rejections for undeclared modifications, deletes, renames, and globs. Cannot exercise from Java app tests.");
    }

    @Test
    void ac_f70_3_rejects_reduction_in_test_method_count() {
        fail("AC-F70-3 requires testing Python-side test method count enforcement on declared files. Cannot exercise from Java app tests.");
    }

    @Test
    void ac_f70_4_builder_still_cannot_touch_tests() {
        fail("AC-F70-4 requires testing builder role path guard (Python code). Cannot exercise from Java app tests.");
    }
}
