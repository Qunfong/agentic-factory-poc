package com.example.factory;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/**
 * AC-F71-1: Only undeclared pre-existing test failures: no build round, escalated.
 *
 * This work item implements factory workflow and a Python tool (tools/classify_failures.py),
 * not a meter-service Java API. Within this Maven module we cannot exercise the GitHub Actions
 * job or the Python classifier. Therefore this test is a placeholder documenting the expected
 * observable behaviour: when build-test failures are only in pre-existing, undeclared test files,
 * the fix-round workflow must escalate immediately (no new round label, no 30 build dispatch).
 *
 * Rationale: We are constrained to creating tests only under app/src/test/java, and there is no
 * Java public interface exposed by this work item to call. The actual tests will live under
 * tools/tests/ in the trusted tools tree once implemented. Here we record the acceptance to make
 * sure the behaviour is tracked in CI.
 */
class AC_F71_1_only_undeclared_pre_existing_test_failures_escalatesTest {

    @Test
    void acF71_1_documented_expected_behaviour() {
        fail("Factory workflow feature (tools/classify_failures.py, 45-fix-round.yml) not testable from app module; expected: escalate immediately when only undeclared pre-existing test failures are present");
    }
}
