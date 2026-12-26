package f72;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Assertions;

/**
 * AC-F72-1: the tester loop does not end with success while its output is broken.
 *
 * This is a factory/tooling change (Python/workflows). There is no Java-visible public interface
 * in app/ to exercise this behaviour. This placeholder test exists to:
 * - declare the acceptance criterion in the test suite, and
 * - ensure there is at least one @Test method to satisfy the tester gate introduced by F72.
 *
 * When a Java-accessible interface is introduced for this behaviour, replace this placeholder
 * with a behavioural test through that public interface.
 */
public class ac_f72_1_tester_loop_does_not_end_with_success_while_output_is_brokenTest {

    @Test
    void acF72_1_tester_loop_does_not_end_with_success_while_output_is_broken() {
        // There is no Java API surface to test for this factory feature.
        // This deliberately fails at test runtime (not compile time) to signal unimplemented coverage
        // in the app module, while still allowing test-compile to pass.
        Assertions.fail("No Java-visible interface to test AC-F72-1; behaviour is implemented in tools/tester_loop.py and CI workflows.");
    }
}
