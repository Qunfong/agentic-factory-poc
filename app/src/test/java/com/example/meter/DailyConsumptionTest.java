package com.example.meter;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@WebMvcTest(ReadingController.class)
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class DailyConsumptionTest {
    private static final String METER = "m-1";
    private static final String DAY = "2026-03-01";

    @Autowired MockMvc mvc;
    @Autowired MeterService meters;
    @Autowired ObjectMapper json;

    @Test
    @Tag("AC-F115-1")
    void ac_f115_1_returns_inclusive_ascending_daily_sums_without_rounding() throws Exception {
        register(METER);
        postReading(METER, "2026-03-03T08:00:00Z", "4.25");
        postReading(METER, "2026-03-01T09:00:00Z", "1.2000000000000000001");
        postReading(METER, "2026-03-02T08:00:00Z", "3.5");
        postReading(METER, "2026-03-01T08:00:00Z", "2.34");

        JsonNode days = dailyArray(DAY, "2026-03-03", 3);
        assertDay(days.get(0), DAY, "3.5400000000000000001");
        assertDay(days.get(1), "2026-03-02", "3.5");
        assertDay(days.get(2), "2026-03-03", "4.25");
    }

    @Test
    @Tag("AC-F115-2")
    void ac_f115_2_buckets_on_utc_midnight_and_excludes_readings_just_outside_range() throws Exception {
        register(METER);
        postReading(METER, "2026-02-28T23:59:59Z", "100");
        postReading(METER, "2026-03-01T23:59:59Z", "1.5");
        postReading(METER, "2026-03-02T00:00:00Z", "4");
        postReading(METER, "2026-03-03T00:00:00Z", "200");

        JsonNode days = dailyArray(DAY, "2026-03-02", 2);
        assertDay(days.get(0), DAY, "1.5");
        assertDay(days.get(1), "2026-03-02", "4");
    }

    @Test
    @Tag("AC-F115-3")
    void ac_f115_3_includes_zero_for_a_gap_between_reading_dates() throws Exception {
        register(METER);
        postReading(METER, "2026-03-01T12:00:00Z", "2");
        postReading(METER, "2026-03-03T12:00:00Z", "5");

        JsonNode days = dailyArray(DAY, "2026-03-03", 3);
        assertDay(days.get(1), "2026-03-02", "0");
    }

    @Test
    @Tag("AC-F115-3")
    void ac_f115_3_includes_every_date_for_a_meter_with_no_readings() throws Exception {
        register(METER);

        JsonNode days = dailyArray(DAY, "2026-03-02", 2);
        assertDay(days.get(0), DAY, "0");
        assertDay(days.get(1), "2026-03-02", "0");
    }

    @Test
    @Tag("AC-F115-4")
    void ac_f115_4_sums_only_readings_with_the_exact_case_sensitive_meter_id() throws Exception {
        register(METER);
        register("M-1");
        register("m-2");
        postReading(METER, "2026-03-01T08:00:00Z", "2.75");
        postReading("M-1", "2026-03-01T09:00:00Z", "100");
        postReading("m-2", "2026-03-01T10:00:00Z", "200");

        assertDay(dailyArray(DAY, DAY, 1).get(0), DAY, "2.75");
    }

    @Test
    @Tag("AC-F115-5")
    void ac_f115_5_returns_meter_not_found_for_an_unregistered_id() throws Exception {
        mvc.perform(consumption("nope").queryParam("from", DAY).queryParam("to", DAY))
                .andExpect(status().isNotFound())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/meter-not-found"))
                .andExpect(jsonPath("$.title").value("Meter not found"))
                .andExpect(jsonPath("$.status").value(404))
                .andExpect(jsonPath("$.detail").value("Meter 'nope' is not registered"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"from", "to"})
    @Tag("AC-F115-6")
    void ac_f115_6_reports_the_missing_parameter(String missing) throws Exception {
        register(METER);
        String present = missing.equals("from") ? "to" : "from";

        assertFieldError(consumption(METER).queryParam(present, DAY), missing, "is required");
    }

    @ParameterizedTest(name = "{0} = [{1}]")
    @CsvSource({
        "from, ''",
        "to, ''",
        "from, 2026-3-1",
        "to, 01-03-2026",
        "from, 20260301",
        "to, 2026-03-01T00:00:00Z",
        "from, 2026-03-01+01:00",
        "to, 2026-02-30",
        "from, 2026-13-01"
    })
    @Tag("AC-F115-6")
    void ac_f115_6_rejects_values_that_are_not_strict_calendar_dates(String field, String value)
            throws Exception {
        register(METER);
        String from = field.equals("from") ? value : DAY;
        String to = field.equals("to") ? value : DAY;

        assertFieldError(range(from, to), field, "must be a date YYYY-MM-DD");
    }

    @Test
    @Tag("AC-F115-6")
    void ac_f115_6_reports_only_from_when_both_dates_are_malformed() throws Exception {
        register(METER);

        assertFieldError(range("2026-3-1", "2026-02-30"), "from", "must be a date YYYY-MM-DD");
    }

    @Test
    @Tag("AC-F115-7")
    void ac_f115_7_rejects_a_start_date_after_the_end_date() throws Exception {
        register(METER);

        validationProblem(range("2026-03-05", DAY));
    }

    @Test
    @Tag("AC-F115-7")
    void ac_f115_7_accepts_equal_dates_as_a_one_day_range() throws Exception {
        register(METER);
        postReading(METER, "2026-03-01T00:00:00Z", "1.25");

        assertDay(dailyArray(DAY, DAY, 1).get(0), DAY, "1.25");
    }

    @Test
    @Tag("AC-F115-8")
    void ac_f115_8_accepts_a_range_of_31_inclusive_dates() throws Exception {
        register(METER);

        dailyArray("2026-01-01", "2026-01-31", 31);
    }

    @Test
    @Tag("AC-F115-8")
    void ac_f115_8_rejects_a_range_of_32_inclusive_dates() throws Exception {
        register(METER);

        validationProblem(range("2026-01-01", "2026-02-01"));
    }

    private void register(String id) {
        meters.register(id, MeterType.ELECTRICITY);
    }

    private void postReading(String id, String takenAt, String kwh) throws Exception {
        mvc.perform(post("/readings")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":%s}
                                """.formatted(id, takenAt, kwh)))
                .andExpect(status().isCreated());
    }

    private static MockHttpServletRequestBuilder consumption(String id) {
        return get("/meters/{id}/consumption", id);
    }

    private static MockHttpServletRequestBuilder range(String from, String to) {
        return consumption(METER).queryParam("from", from).queryParam("to", to);
    }

    private JsonNode dailyArray(String from, String to, int size) throws Exception {
        byte[] body = mvc.perform(range(from, to))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andReturn().getResponse().getContentAsByteArray();
        JsonNode days = json.reader().with(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS).readTree(body);
        assertThat(days.isArray()).as("response is a bare JSON array").isTrue();
        assertThat(days.size()).as("number of daily buckets").isEqualTo(size);
        return days;
    }

    private static void assertDay(JsonNode day, String date, String kwh) {
        assertThat(day.isObject()).as("bucket for %s is an object", date).isTrue();
        assertThat(day.size()).as("bucket for %s has only date and kwh", date).isEqualTo(2);
        assertThat(day.path("date").textValue()).isEqualTo(date);
        JsonNode amount = day.path("kwh");
        assertThat(amount.isNumber()).as("kwh for %s is a JSON number", date).isTrue();
        assertThat(amount.decimalValue()).as("kwh for %s", date).isEqualByComparingTo(new BigDecimal(kwh));
    }

    private ResultActions validationProblem(MockHttpServletRequestBuilder request) throws Exception {
        return mvc.perform(request)
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/validation-failed"));
    }

    private void assertFieldError(MockHttpServletRequestBuilder request, String field, String message)
            throws Exception {
        validationProblem(request)
                .andExpect(jsonPath("$.errors").isArray())
                .andExpect(jsonPath("$.errors.length()").value(1))
                .andExpect(jsonPath("$.errors[0].field").value(field))
                .andExpect(jsonPath("$.errors[0].message").value(message));
    }
}
