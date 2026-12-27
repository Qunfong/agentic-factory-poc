package com.example.meter;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.not;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.util.Collections;
import java.util.UUID;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.ResultMatcher;

@WebMvcTest({MeterController.class, ReadingController.class})
@Import(MeterService.class)
class BoundedInputTest {
    private static final String TAKEN_AT = "2026-01-01T00:00:00Z";

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @ParameterizedTest
    @ValueSource(strings = {
            "1e999999999", "1e2147483647", "1e-999999999",
            "1000000000000", "0.0000000000000000000000000000001", "1.5000000000000000000000000000000"
    })
    @Tag("AC-F142-1")
    void ac_f142_1_rejects_kwh_beyond_digit_limits_without_storing(String kwh) throws Exception {
        String meterId = registerNewMeter();
        long before = readingCount();

        expectValidationFailure(postReading(meterId, TAKEN_AT, kwh), "kwh", 1)
                .andExpect(content().string(not(containsString(kwh))));

        assertThat(readingCount()).isEqualTo(before);
    }

    @Test
    @Tag("AC-F142-1")
    void ac_f142_1_reports_both_violations_for_negative_out_of_bounds_kwh() throws Exception {
        String meterId = registerNewMeter();
        long before = readingCount();
        String kwh = "-1e999999999";

        expectValidationFailure(postReading(meterId, TAKEN_AT, kwh), "kwh", 2)
                .andExpect(content().string(not(containsString(kwh))));

        assertThat(readingCount()).isEqualTo(before);
    }

    @ParameterizedTest
    @ValueSource(strings = {"999999999999.999999999999999999999999999999", "1E+11", "0.000000000000000000000000000001", "1.2000000000000000001"})
    @Tag("AC-F142-2")
    void ac_f142_2_accepts_and_round_trips_kwh_at_limits(String kwh) throws Exception {
        String meterId = registerNewMeter();
        BigDecimal expected = new BigDecimal(kwh);

        postReading(meterId, TAKEN_AT, kwh)
                .andExpect(status().isCreated())
                .andExpect(exactKwh(expected));
        mvc.perform(get("/readings/latest").queryParam("meterId", meterId))
                .andExpect(status().isOk())
                .andExpect(exactKwh(expected));
    }

    @ParameterizedTest
    @ValueSource(strings = {"a", "😀"})
    @Tag("AC-F142-3")
    void ac_f142_3_rejects_registration_id_of_65_utf16_code_units(String unit) throws Exception {
        String id = unit.repeat(64 / unit.length()) + "m";
        expectValidationFailure(postMeter(id), "id", 1);
    }

    @ParameterizedTest
    @ValueSource(strings = {"a", "😀"})
    @Tag("AC-F142-3")
    void ac_f142_3_rejects_meter_id_of_65_utf16_code_units_before_lookup(String unit) throws Exception {
        String unregisteredId = unit.repeat(64 / unit.length()) + "r";
        expectValidationFailure(postReading(unregisteredId, TAKEN_AT, "1"), "meterId", 1);
    }

    @ParameterizedTest
    @ValueSource(strings = {"a", "😀"})
    @Tag("AC-F142-3")
    void ac_f142_3_accepts_64_utf16_code_units_on_both_endpoints(String unit) throws Exception {
        String id = unit.repeat(64 / unit.length());
        postMeter(id).andExpect(status().isCreated());
        postReading(id, TAKEN_AT, "1").andExpect(status().isCreated());
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "-0001-12-31T23:59:59Z", "+10000-01-01T00:00:00Z", "9999-12-31T23:59:59.000000001Z"
    })
    @Tag("AC-F142-4")
    void ac_f142_4_rejects_parseable_instants_outside_bounds_without_storing(String takenAt) throws Exception {
        String meterId = registerNewMeter();
        long before = readingCount();

        expectValidationFailure(postReading(meterId, takenAt, "1"), "takenAt", 1);

        assertThat(readingCount()).isEqualTo(before);
    }

    @ParameterizedTest
    @ValueSource(strings = {"0000-01-01T00:00:00Z", "9999-12-31T23:59:59Z"})
    @Tag("AC-F142-4")
    void ac_f142_4_accepts_both_inclusive_instant_bounds(String takenAt) throws Exception {
        String meterId = registerNewMeter();
        postReading(meterId, takenAt, "1").andExpect(status().isCreated());
    }

    @Test
    @Tag("AC-F142-4")
    void ac_f142_4_reports_unparseable_instant_as_malformed_request() throws Exception {
        String meterId = registerNewMeter();
        long before = readingCount();

        postReading(meterId, "10000-01-01T00:00:00Z", "1")
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/malformed-request"))
                .andExpect(jsonPath("$.errors").doesNotExist());

        assertThat(readingCount()).isEqualTo(before);
    }

    private String registerNewMeter() throws Exception {
        String id = "bounded-" + UUID.randomUUID();
        postMeter(id).andExpect(status().isCreated());
        return id;
    }

    private ResultActions postMeter(String id) throws Exception {
        return mvc.perform(post("/meters")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                        {"id":"%s","type":"electricity"}
                        """.formatted(id)));
    }

    private ResultActions postReading(String id, String takenAt, String kwh) throws Exception {
        // Keep kwh as a raw JSON number to preserve precision, scale, and exponent.
        return mvc.perform(post("/readings")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                        {"meterId":"%s","takenAt":"%s","kwh":%s}
                        """.formatted(id, takenAt, kwh)));
    }

    private ResultActions expectValidationFailure(ResultActions response, String field, int errorCount)
            throws Exception {
        return response.andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/validation-failed"))
                .andExpect(jsonPath("$.status").value(400))
                .andExpect(jsonPath("$.detail").value(containsString(field)))
                .andExpect(jsonPath("$.errors[*].field").value(contains(Collections.nCopies(errorCount, field).toArray(new String[0]))));
    }

    private long readingCount() throws Exception {
        byte[] response = mvc.perform(get("/readings/count"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.count").isNumber())
                .andReturn().getResponse().getContentAsByteArray();
        return json.readTree(response).get("count").longValue();
    }

    private ResultMatcher exactKwh(BigDecimal expected) {
        return result -> {
            JsonNode kwh = json.reader().with(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS)
                    .readTree(result.getResponse().getContentAsByteArray()).path("kwh");
            assertThat(kwh.isNumber()).as("kwh is a JSON number").isTrue();
            assertThat(kwh.decimalValue()).as("exact kwh").isEqualByComparingTo(expected);
        };
    }
}
