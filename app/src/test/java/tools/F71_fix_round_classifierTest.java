package tools;

import org.junit.jupiter.api.Test;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

public class F71_fix_round_classifierTest {

    @Test
    void ac_f71_1_only_undeclared_pre_existing_test_failures_escalate() {
        // Arrange: two failures in pre-existing test files, none declared
        classify_failures.Failure f1 = new classify_failures.Failure(
                "app/src/test/java/com/example/meter/ReadingControllerTest.java", "compile error");
        classify_failures.Failure f2 = new classify_failures.Failure(
                "app/src/test/java/com/example/meter/ReadingExportTest.java", "assertion failure");
        List<classify_failures.Failure> failures = Arrays.asList(f1, f2);

        Set<String> baseTree = new HashSet<>(Arrays.asList(
                "app/src/test/java/com/example/meter/ReadingControllerTest.java",
                "app/src/test/java/com/example/meter/ReadingExportTest.java"
        ));
        Set<String> headTree = new HashSet<>(baseTree);
        List<String> declared = Collections.emptyList();

        // Act
        classify_failures.Decision decision = classify_failures.classify(failures, baseTree, headTree, declared, true);

        // Assert
        assertEquals("escalate", decision.action, "Expected escalate when only undeclared pre-existing tests fail");
        assertEquals("undeclared-pre-existing-only", decision.reason);
        // Failures should list distinct files with kinds
        assertTrue(decision.failures.stream().anyMatch(fl ->
                fl.path.equals("app/src/test/java/com/example/meter/ReadingControllerTest.java") &&
                fl.kind.equals("compile error")));
        assertTrue(decision.failures.stream().anyMatch(fl ->
                fl.path.equals("app/src/test/java/com/example/meter/ReadingExportTest.java") &&
                fl.kind.equals("assertion failure")));
    }

    @Test
    void ac_f71_2_escalation_comment_lists_files_and_kinds_and_no_log_text() {
        // Arrange
        List<classify_failures.Failure> failures = Arrays.asList(
                new classify_failures.Failure("app/src/test/java/com/example/meter/ReadingControllerTest.java", "compile error"),
                new classify_failures.Failure("app/src/test/java/com/example/meter/ReadingExportTest.java", "assertion failure")
        );
        classify_failures.Decision decision = new classify_failures.Decision("escalate", failures, "undeclared-pre-existing-only");

        // Act
        String comment = classify_failures.escalation_comment(decision, 12345);

        // Assert: contains idempotency marker and bullet lines per failure with fixed vocabulary kinds
        assertTrue(comment.contains("<!-- factory:fix-round-classifier run=12345 -->"), "Missing idempotency marker");
        assertTrue(comment.contains("app/src/test/java/com/example/meter/ReadingControllerTest.java"));
        assertTrue(comment.contains("compile error"));
        assertTrue(comment.contains("app/src/test/java/com/example/meter/ReadingExportTest.java"));
        assertTrue(comment.contains("assertion failure"));
        // Ensure no raw surefire/maven log markers appear in the comment
        assertFalse(comment.contains("<<<"), "Comment must not include raw log markers");
        assertFalse(comment.toLowerCase(Locale.ROOT).contains("[error]"), "Comment must not echo log text");
    }

    @Test
    void ac_f71_3_any_owned_failure_dispatches_next_round() {
        // Arrange: one failure in app/src/main/** should be owned and lead to dispatch
        List<classify_failures.Failure> failures = Collections.singletonList(
                new classify_failures.Failure("app/src/main/java/com/example/meter/MeterService.java", "compile error")
        );
        Set<String> baseTree = new HashSet<>(Collections.singletonList(
                "app/src/main/java/com/example/meter/MeterService.java"
        ));
        Set<String> headTree = new HashSet<>(baseTree);
        List<String> declared = Collections.emptyList();

        // Act
        classify_failures.Decision decision = classify_failures.classify(failures, baseTree, headTree, declared, true);

        // Assert
        assertEquals("dispatch", decision.action, "Owned failure should dispatch next round");
        assertEquals("owned-or-main", decision.reason);
    }
}
