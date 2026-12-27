package com.example.meter;

import static org.hamcrest.Matchers.aMapWithSize;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsInAnyOrder;
import static org.hamcrest.Matchers.matchesPattern;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

@WebMvcTest(controllers = {ReadingController.class, MeterController.class})
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class MeterHealthTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @Test
    @Tag("AC-F161-1")
    void ac_f161_1_lists_exactly_one_health_object_per_meter_in_id_order() throws Exception {
        register("m-b");
        register("m-a");
        register("m-c");

        ResultActions response = health()
                .andExpect(jsonPath("$.length()").value(3))
                .andExpect(jsonPath("$[*].meterId", contains("m-a", "m-b", "m-c")));
        for (int index = 0; index < 3; index++) {
            String entry = "$[" + index + "]";
            response.andExpect(jsonPath(entry, aMapWithSize(2)))
                    .andExpect(jsonPath(entry + ".statuses").isArray());
        }
    }

    @Test
    @Tag("AC-F161-1")
    void ac_f161_1_returns_empty_array_for_empty_registry() throws Exception {
        health().andExpect(content().json("[]"));
    }

    @Test
    @Tag("AC-F161-2")
    void ac_f161_2_marks_meter_without_readings_silent_even_when_another_meter_reports() throws Exception {
        register("m-empty");
        register("m-reporting");
        postReading("m-reporting", hoursFromNow(-1));

        expectStatuses("m-empty", "SILENT");
    }

    @Test
    @Tag("AC-F161-2")
    void ac_f161_2_marks_meter_silent_when_latest_reading_is_older_than_24_hours() throws Exception {
        register("m-old");
        postReading("m-old", hoursFromNow(-25));

        expectStatuses("m-old", "SILENT");
    }

    @Test
    @Tag("AC-F161-2")
    void ac_f161_2_marks_meter_silent_after_its_readings_are_deleted() throws Exception {
        register("m-deleted");
        postReading("m-deleted", hoursFromNow(-1));

        mvc.perform(delete("/readings").queryParam("meterId", "m-deleted"))
                .andExpect(status().isNoContent());

        expectStatuses("m-deleted", "SILENT");
    }

    @Test
    @Tag("AC-F161-3")
    void ac_f161_3_marks_meter_ok_with_recent_reading() throws Exception {
        register("m-recent");
        postReading("m-recent", hoursFromNow(-1));

        expectStatuses("m-recent", "OK");
    }

    @Test
    @Tag("AC-F161-3")
    void ac_f161_3_uses_latest_timestamp_not_last_posted_reading() throws Exception {
        register("m-out-of-order");
        postReading("m-out-of-order", hoursFromNow(-1));
        postReading("m-out-of-order", hoursFromNow(-25));

        expectStatuses("m-out-of-order", "OK");
    }

    @Test
    @Tag("AC-F161-4")
    void ac_f161_4_marks_meter_silent_when_all_readings_are_in_the_future() throws Exception {
        register("m-future");
        postReading("m-future", hoursFromNow(48));

        expectStatuses("m-future", "SILENT");
    }

    @Test
    @Tag("AC-F161-4")
    void ac_f161_4_marks_meter_silent_when_only_nonfuture_reading_is_stale() throws Exception {
        register("m-stale");
        postReading("m-stale", hoursFromNow(-25));
        postReading("m-stale", hoursFromNow(48));

        expectStatuses("m-stale", "SILENT");
    }

    @Test
    @Tag("AC-F161-4")
    void ac_f161_4_marks_meter_ok_when_recent_reading_is_followed_by_future_reading() throws Exception {
        register("m-recent");
        postReading("m-recent", hoursFromNow(-1));
        postReading("m-recent", hoursFromNow(48));

        expectStatuses("m-recent", "OK");
    }

    @Test
    @Tag("AC-F161-4")
    void ac_f161_4_health_does_not_remove_future_reading_from_latest() throws Exception {
        register("m-future");
        Instant future = hoursFromNow(48);
        postReading("m-future", future);

        health();

        mvc.perform(get("/readings/latest").queryParam("meterId", "m-future"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.takenAt").value(future.toString()));
    }

    @Test
    @Tag("AC-F161-5")
    void ac_f161_5_rejects_exact_reserved_id_without_registering_it() throws Exception {
        postMeter("health")
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/validation-failed"))
                .andExpect(jsonPath("$.detail", matchesPattern("(?s).*\\bid\\b.*")))
                .andExpect(jsonPath("$.errors[?(@.field == 'id')].message", contains("is reserved")));

        mvc.perform(get("/meters"))
                .andExpect(status().isOk())
                .andExpect(content().json("[]"));
        health().andExpect(content().json("[]"));
    }

    @Test
    @Tag("AC-F161-5")
    void ac_f161_5_reports_reserved_id_and_missing_type_in_the_same_response() throws Exception {
        mvc.perform(post("/meters")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"id":"health"}
                                """))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.type").value("/problems/validation-failed"))
                .andExpect(jsonPath("$.errors[*].field", containsInAnyOrder("id", "type")))
                .andExpect(jsonPath("$.errors[?(@.field == 'id')].message", contains("is reserved")));
    }

    @ParameterizedTest
    @ValueSource(strings = {"Health", "healthy", " health", "health\n"})
    @Tag("AC-F161-5")
    void ac_f161_5_accepts_ids_that_only_resemble_the_reserved_id(String id) throws Exception {
        postMeter(id)
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.id").value(id));
    }

    private ResultActions health() throws Exception {
        return mvc.perform(get("/meters/health"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$").isArray());
    }

    private void expectStatuses(String meterId, String expected) throws Exception {
        health().andExpect(jsonPath("$[?(@.meterId == '%s')].statuses".formatted(meterId),
                contains(List.of(expected))));
    }

    private ResultActions postMeter(String id) throws Exception {
        return mvc.perform(post("/meters")
                .contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(Map.of("id", id, "type", "electricity"))));
    }

    private void register(String id) throws Exception {
        postMeter(id).andExpect(status().isCreated());
    }

    private void postReading(String meterId, Instant takenAt) throws Exception {
        mvc.perform(post("/readings")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":12.5}
                                """.formatted(meterId, takenAt)))
                .andExpect(status().isCreated());
    }

    private static Instant hoursFromNow(long hours) {
        return Instant.now().truncatedTo(ChronoUnit.SECONDS).plus(hours, ChronoUnit.HOURS);
    }
}
