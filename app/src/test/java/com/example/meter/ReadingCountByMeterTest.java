package com.example.meter;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@WebMvcTest(ReadingController.class)
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class ReadingCountByMeterTest {
    @Autowired MockMvc mvc;
    @Autowired MeterService meters;

    @Test
    @Tag("AC-F100-1")
    void ac_f100_1_counts_exact_meter_id_and_reflects_deletion_and_reposting() throws Exception {
        meters.register("m-a", MeterType.ELECTRICITY);
        meters.register("m-A", MeterType.ELECTRICITY);
        postReading("m-a", "2026-01-01T00:00:00Z");
        postReading("m-a", "2026-01-02T00:00:00Z");
        postReading("m-A", "2026-01-01T00:00:00Z");
        postReading("m-A", "2026-01-02T00:00:00Z");
        postReading("m-A", "2026-01-03T00:00:00Z");

        expectCount(get("/readings/count").queryParam("meterId", "m-a"), 2);
        expectCount(get("/readings/count").queryParam("meterId", "m-A"), 3);

        mvc.perform(delete("/readings").queryParam("meterId", "m-a"))
                .andExpect(status().isNoContent());
        postReading("m-a", "2026-01-04T00:00:00Z");

        expectCount(get("/readings/count").queryParam("meterId", "m-a"), 1);
        expectCount(get("/readings/count").queryParam("meterId", "m-A"), 3);
    }

    @Test
    @Tag("AC-F100-2")
    void ac_f100_2_returns_zero_for_registered_meter_without_stored_readings() throws Exception {
        meters.register("m-empty", MeterType.ELECTRICITY);
        meters.register("m-reporting", MeterType.ELECTRICITY);
        postReading("m-reporting", "2026-01-01T00:00:00Z");

        expectCount(get("/readings/count").queryParam("meterId", "m-empty"), 0);

        postReading("m-empty", "2026-01-01T00:00:00Z");
        mvc.perform(delete("/readings").queryParam("meterId", "m-empty"))
                .andExpect(status().isNoContent());

        expectCount(get("/readings/count").queryParam("meterId", "m-empty"), 0);
    }

    @ParameterizedTest
    @ValueSource(strings = {"unknown", ""})
    @Tag("AC-F100-3")
    void ac_f100_3_returns_meter_not_found_problem_for_unregistered_id(String meterId) throws Exception {
        mvc.perform(get("/readings/count").queryParam("meterId", meterId))
                .andExpect(status().isNotFound())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/meter-not-found"))
                .andExpect(jsonPath("$.title").value("Meter not found"))
                .andExpect(jsonPath("$.status").value(404))
                .andExpect(jsonPath("$.detail").value("Meter '" + meterId + "' is not registered"));
    }

    @Test
    @Tag("AC-F100-4")
    void ac_f100_4_returns_total_across_meters_when_parameter_is_omitted() throws Exception {
        meters.register("m-first", MeterType.ELECTRICITY);
        meters.register("m-second", MeterType.ELECTRICITY);
        postReading("m-first", "2026-01-01T00:00:00Z");
        postReading("m-first", "2026-01-02T00:00:00Z");
        postReading("m-second", "2026-01-01T00:00:00Z");

        expectCount(get("/readings/count"), 3);
    }

    private void postReading(String meterId, String takenAt) throws Exception {
        mvc.perform(post("/readings")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":1}
                                """.formatted(meterId, takenAt)))
                .andExpect(status().isCreated());
    }

    private void expectCount(MockHttpServletRequestBuilder request, long expected) throws Exception {
        mvc.perform(request)
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(content().json("{\"count\":" + expected + "}", JsonCompareMode.STRICT));
    }
}
