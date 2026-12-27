package com.example.meter;

import static org.hamcrest.Matchers.comparesEqualTo;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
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

@WebMvcTest(ReadingController.class)
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class LatestReadingTest {
    @Autowired MockMvc mvc;
    @Autowired MeterService meters;

    @Test
    @Tag("AC-F107-1")
    void ac_f107_1_returns_reading_with_greatest_taken_at_for_exact_meter_id() throws Exception {
        meters.register("m-a", MeterType.ELECTRICITY);
        meters.register("m-A", MeterType.ELECTRICITY);
        postReading("m-a", "2026-01-02T00:00:00Z", "12.5");
        postReading("m-a", "2026-01-03T00:00:00Z", "14.25");
        postReading("m-a", "2026-01-01T00:00:00Z", "16.0");
        postReading("m-A", "2026-01-04T00:00:00Z", "20.0");

        mvc.perform(get("/readings/latest").queryParam("meterId", "m-a"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.meterId").value("m-a"))
                .andExpect(jsonPath("$.takenAt").value("2026-01-03T00:00:00Z"))
                .andExpect(jsonPath("$.kwh").isNumber())
                .andExpect(jsonPath("$.kwh").value(comparesEqualTo(new BigDecimal("14.25")), BigDecimal.class));
    }

    @ParameterizedTest(name = "had a reading before deletion: {0}")
    @ValueSource(booleans = {false, true})
    @Tag("AC-F107-2")
    void ac_f107_2_returns_reading_not_found_when_no_readings_remain(boolean hadReading) throws Exception {
        meters.register("m-empty", MeterType.ELECTRICITY);
        meters.register("m-other", MeterType.ELECTRICITY);
        postReading("m-other", "2026-01-02T00:00:00Z", "8.0");
        if (hadReading) {
            postReading("m-empty", "2026-01-03T00:00:00Z", "14.25");
            mvc.perform(delete("/readings").queryParam("meterId", "m-empty"))
                    .andExpect(status().isNoContent());
        }

        mvc.perform(get("/readings/latest").queryParam("meterId", "m-empty"))
                .andExpect(status().isNotFound())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/reading-not-found"))
                .andExpect(jsonPath("$.title").value("Reading not found"))
                .andExpect(jsonPath("$.status").value(404))
                .andExpect(jsonPath("$.detail").value("Meter 'm-empty' has no readings"));
    }

    @Test
    @Tag("AC-F107-3")
    void ac_f107_3_returns_meter_not_found_for_unregistered_id() throws Exception {
        mvc.perform(get("/readings/latest").queryParam("meterId", "unknown"))
                .andExpect(status().isNotFound())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/meter-not-found"))
                .andExpect(jsonPath("$.title").value("Meter not found"))
                .andExpect(jsonPath("$.status").value(404))
                .andExpect(jsonPath("$.detail").value("Meter 'unknown' is not registered"));
    }

    @Test
    @Tag("AC-F107-4")
    void ac_f107_4_reports_required_meter_id_when_parameter_is_absent() throws Exception {
        mvc.perform(get("/readings/latest"))
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/validation-failed"))
                .andExpect(jsonPath("$.title").value("Invalid request"))
                .andExpect(jsonPath("$.status").value(400))
                .andExpect(jsonPath("$.detail").value("Invalid field(s): meterId"))
                .andExpect(jsonPath("$.errors.length()").value(1))
                .andExpect(jsonPath("$.errors[0].field").value("meterId"))
                .andExpect(jsonPath("$.errors[0].message").value("is required"));
    }

    private void postReading(String meterId, String takenAt, String kwh) throws Exception {
        mvc.perform(post("/readings")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":%s}
                                """.formatted(meterId, takenAt, kwh)))
                .andExpect(status().isCreated());
    }
}
