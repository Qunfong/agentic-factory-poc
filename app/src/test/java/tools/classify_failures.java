// factory-test-stub
package tools;

import java.util.*;

public final class classify_failures {
    public static final class Failure {
        public final String path;
        public final String kind;
        public Failure(String path, String kind) { this.path = path; this.kind = kind; }
    }
    public static final class Decision {
        public final String action;
        public final List<Failure> failures;
        public final String reason;
        public Decision(String action, List<Failure> failures, String reason) {
            this.action = action; this.failures = failures; this.reason = reason;
        }
    }
    public static List<Failure> parse_log(String log, String[] repo_root_prefixes) { return null; }
    public static Decision classify(List<Failure> failures, Set<String> base_tree, Set<String> head_tree, List<String> declared_paths, boolean other_jobs_green) { return new Decision("dispatch", Collections.emptyList(), "unparsed"); }
    public static String escalation_comment(Decision decision, int verify_run_id) { return ""; }
    public static int main(String[] argv) { return 1; }
}
