package com.example.meter.billing;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.example.meter.MeterController;
import com.example.meter.MeterService;
import com.example.meter.ReadingController;
import com.fasterxml.jackson.core.JsonToken;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.HashMap;
import java.util.Map;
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
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@WebMvcTest({CostController.class, MeterController.class, ReadingController.class})
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class CostControllerTest {
    private static final String METER = "cost-meter";

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @Test
    @Tag("AC-F164-1")
    void ac_f164_1_returns_exact_electricity_response_with_ordered_bands() throws Exception {
        register(METER, "electricity");
        postReading(METER, "2026-03-02T11:00:00Z", "10.000");
        postReading(METER, "2026-03-07T11:00:00Z", "5.00");

        ResultActions result = successfulCost("2026-03").andExpect(content().json("""
                {"meterId":"cost-meter","month":"2026-03","tariffVersion":"2026-01","currency":"EUR",
                 "kwh":15,"unroundedAmount":"4.05","amount":"4.05",
                 "bands":[{"band":"day","kwh":10,"rate":"0.30","amount":"3.00"},
                          {"band":"night","kwh":5,"rate":"0.21","amount":"1.05"}]}
                """, JsonCompareMode.STRICT));
        assertEnergyTokens(result, "15", "10", "5");
    }

    @Test
    @Tag("AC-F164-1")
    void ac_f164_1_prices_ev_charger_with_its_own_rates_including_the_empty_band() throws Exception {
        register(METER, "ev_charger");
        postReading(METER, "2026-03-02T11:00:00Z", "2.0");

        ResultActions result = successfulCost("2026-03").andExpect(content().json("""
                {"meterId":"cost-meter","month":"2026-03","tariffVersion":"2026-01","currency":"EUR",
                 "kwh":2,"unroundedAmount":"0.68","amount":"0.68",
                 "bands":[{"band":"day","kwh":2,"rate":"0.34","amount":"0.68"},
                          {"band":"night","kwh":0,"rate":"0.24","amount":"0.00"}]}
                """, JsonCompareMode.STRICT));
        assertEnergyTokens(result, "2", "2", "0");
    }

    @Test
    @Tag("AC-F164-1")
    void ac_f164_1_prices_only_the_requested_meter() throws Exception {
        register(METER, "electricity");
        register("other-meter", "electricity");
        postReading(METER, "2026-03-02T11:00:00Z", "2");
        postReading("other-meter", "2026-03-02T11:00:00Z", "100");

        successfulCost("2026-03")
                .andExpect(jsonPath("$.kwh").value(2))
                .andExpect(jsonPath("$.amount").value("0.60"));
    }

    @ParameterizedTest(name = "{0} contributes to {1} as {2} day kWh and {3} night kWh")
    @CsvSource({
        "2026-03-02T21:30:00Z, 2026-03, 1, 0", // Monday 22:30 CET
        "2026-03-02T21:59:59Z, 2026-03, 1, 0", // Immediately before night
        "2026-03-02T22:00:00Z, 2026-03, 0, 1", // Monday 23:00 CET
        "2026-01-05T04:30:00Z, 2026-01, 0, 1", // Monday 05:30 CET
        "2026-07-06T03:30:00Z, 2026-07, 0, 1", // Monday 05:30 CEST
        "2026-03-02T05:59:59Z, 2026-03, 0, 1", // Immediately before day
        "2026-03-02T06:00:00Z, 2026-03, 1, 0", // Monday 07:00 CET
        "2026-07-06T05:30:00Z, 2026-07, 1, 0", // Monday 07:30 CEST, not 06:30 CET
        "2026-03-07T11:00:00Z, 2026-03, 0, 1", // Saturday noon
        "2026-03-08T11:00:00Z, 2026-03, 0, 1", // Sunday noon
        "2026-03-06T23:30:00Z, 2026-03, 0, 1"  // Saturday 00:30 CET, Friday UTC
    })
    @Tag("AC-F164-2")
    void ac_f164_2_prices_the_whole_reading_in_its_local_band(
            String takenAt, String month, int dayKwh, int nightKwh) throws Exception {
        register(METER, "electricity");
        postReading(METER, takenAt, "1");

        successfulCost(month)
                .andExpect(jsonPath("$.bands[0].kwh").value(dayKwh))
                .andExpect(jsonPath("$.bands[1].kwh").value(nightKwh))
                .andExpect(jsonPath("$.amount").value(dayKwh == 1 ? "0.30" : "0.21"));
    }

    @Test
    @Tag("AC-F164-2")
    void ac_f164_2_bills_in_the_amsterdam_month_but_keeps_daily_consumption_in_utc() throws Exception {
        register(METER, "electricity");
        postReading(METER, "2026-03-31T22:30:00Z", "1"); // April 1, 00:30 CEST

        successfulCost("2026-03").andExpect(jsonPath("$.kwh").value(0));
        successfulCost("2026-04")
                .andExpect(jsonPath("$.kwh").value(1))
                .andExpect(jsonPath("$.bands[0].kwh").value(0))
                .andExpect(jsonPath("$.bands[1].kwh").value(1))
                .andExpect(jsonPath("$.amount").value("0.21"));
        mvc.perform(get("/meters/{id}/consumption", METER)
                        .queryParam("from", "2026-03-31").queryParam("to", "2026-03-31"))
                .andExpect(status().isOk())
                .andExpect(content().json("""
                        [{"date":"2026-03-31","kwh":1}]
                        """, JsonCompareMode.STRICT));
    }

    @Test
    @Tag("AC-F164-3")
    void ac_f164_3_sums_exact_products_without_rounding_each_reading() throws Exception {
        register(METER, "electricity");
        postReading(METER, "2026-03-02T11:00:00Z", "0.025");
        postReading(METER, "2026-03-03T11:00:00Z", "0.025");
        postReading(METER, "2026-03-04T11:00:00Z", "0.025");

        ResultActions result = successfulCost("2026-03")
                .andExpect(jsonPath("$.bands[0].amount").value("0.0225"))
                .andExpect(jsonPath("$.unroundedAmount").value("0.0225"))
                .andExpect(jsonPath("$.amount").value("0.02"));
        assertEnergyTokens(result, "0.075", "0.075", "0");
    }

    @Test
    @Tag("AC-F164-3")
    void ac_f164_3_rounds_the_combined_total_not_each_band() throws Exception {
        register(METER, "electricity");
        postReading(METER, "2026-03-02T11:00:00Z", "0.01");
        postReading(METER, "2026-03-07T11:00:00Z", "0.02");

        successfulCost("2026-03")
                .andExpect(jsonPath("$.bands[0].amount").value("0.003"))
                .andExpect(jsonPath("$.bands[1].amount").value("0.0042"))
                .andExpect(jsonPath("$.unroundedAmount").value("0.0072"))
                .andExpect(jsonPath("$.amount").value("0.01"));
    }

    @Test
    @Tag("AC-F164-3")
    void ac_f164_3_rounds_a_half_cent_up_instead_of_to_even() throws Exception {
        register(METER, "electricity");
        postReading(METER, "2026-03-02T11:00:00Z", "0.15");

        successfulCost("2026-03")
                .andExpect(jsonPath("$.unroundedAmount").value("0.045"))
                .andExpect(jsonPath("$.amount").value("0.05"));
    }

    @Test
    @Tag("AC-F164-3")
    void ac_f164_3_keeps_decimal_precision_at_the_reading_scale_limit() throws Exception {
        register(METER, "electricity");
        String kwh = "0.150000000000000000000000000001";
        postReading(METER, "2026-03-02T11:00:00Z", kwh);

        ResultActions result = successfulCost("2026-03")
                .andExpect(jsonPath("$.bands[0].amount").value("0.0450000000000000000000000000003"))
                .andExpect(jsonPath("$.unroundedAmount").value("0.0450000000000000000000000000003"))
                .andExpect(jsonPath("$.amount").value("0.05"));
        assertEnergyTokens(result, kwh, kwh, "0");
    }

    @ParameterizedTest
    @CsvSource({"electricity, 2026-01, 0.30, 0.21", "ev_charger, 2099-12, 0.34, 0.24"})
    @Tag("AC-F164-4")
    void ac_f164_4_prices_an_empty_month_at_zero_with_both_rates(
            String type, String month, String dayRate, String nightRate) throws Exception {
        register(METER, type);

        ResultActions result = successfulCost(month).andExpect(content().json("""
                {"meterId":"cost-meter","month":"%s","tariffVersion":"2026-01","currency":"EUR",
                 "kwh":0,"unroundedAmount":"0.00","amount":"0.00",
                 "bands":[{"band":"day","kwh":0,"rate":"%s","amount":"0.00"},
                          {"band":"night","kwh":0,"rate":"%s","amount":"0.00"}]}
                """.formatted(month, dayRate, nightRate), JsonCompareMode.STRICT));
        assertEnergyTokens(result, "0", "0", "0");
    }

    @Test
    @Tag("AC-F164-4")
    void ac_f164_4_returns_meter_not_found_for_an_unknown_id_with_a_valid_month() throws Exception {
        problem(cost().queryParam("month", "2026-03"), 404, "/problems/meter-not-found");
    }

    @Test
    @Tag("AC-F164-4")
    void ac_f164_4_reports_a_missing_month_before_looking_up_the_meter() throws Exception {
        assertMonthError(cost(), "is required"); // METER is unregistered
    }

    @ParameterizedTest(name = "rejects month [{0}]")
    @ValueSource(strings = {"", "2026-3", "2026-00", "2026-13", "2026-03-01", "202603",
            " 2026-03", "2026-03 ", "+2026-03", "-2026-03", "02026-03", "2026-03Z", "2026-03T00:00"})
    @Tag("AC-F164-4")
    void ac_f164_4_rejects_a_malformed_month_before_looking_up_the_meter(String month) throws Exception {
        assertMonthError(cost().queryParam("month", month), "must be a month YYYY-MM");
    }

    @ParameterizedTest
    @ValueSource(strings = {"gas", "battery", "transformer"})
    @Tag("AC-F164-4")
    void ac_f164_4_reports_no_tariff_for_an_unpriced_meter_type(String type) throws Exception {
        register(METER, type);

        assertNoTariff("2026-03", "No tariff for meter type " + type);
    }

    @ParameterizedTest
    @ValueSource(strings = {"electricity", "ev_charger"})
    @Tag("AC-F164-4")
    void ac_f164_4_reports_no_tariff_before_the_first_version(String type) throws Exception {
        register(METER, type);

        assertNoTariff("2025-12", "No tariff for month 2025-12; the first tariff applies from 2026-01");
    }

    private void register(String meterId, String type) throws Exception {
        mvc.perform(post("/meters").contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"id":"%s","type":"%s"}
                                """.formatted(meterId, type)))
                .andExpect(status().isCreated());
    }

    private void postReading(String meterId, String takenAt, String kwh) throws Exception {
        mvc.perform(post("/readings").contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":%s}
                                """.formatted(meterId, takenAt, kwh)))
                .andExpect(status().isCreated());
    }

    private static MockHttpServletRequestBuilder cost() {
        return get("/meters/{id}/cost", METER);
    }

    private ResultActions successfulCost(String month) throws Exception {
        return mvc.perform(cost().queryParam("month", month))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON));
    }

    private void assertEnergyTokens(ResultActions result, String total, String day, String night) throws Exception {
        // A numeric comparison alone cannot distinguish 15 from 15.0 or 1.5E+1.
        Map<String, String> energy = new HashMap<>();
        try (var parser = json.createParser(result.andReturn().getResponse().getContentAsByteArray())) {
            for (JsonToken token = parser.nextToken(); token != null; token = parser.nextToken()) {
                if (token.isScalarValue() && "kwh".equals(parser.currentName())) {
                    String path = parser.getParsingContext().pathAsPointer().toString();
                    assertThat(token.isNumeric()).as("%s is a JSON number", path).isTrue();
                    energy.put(path, parser.getText());
                }
            }
        }
        assertThat(energy).containsExactlyInAnyOrderEntriesOf(
                Map.of("/kwh", total, "/bands/0/kwh", day, "/bands/1/kwh", night));
    }

    private ResultActions problem(MockHttpServletRequestBuilder request, int code, String type) throws Exception {
        return mvc.perform(request)
                .andExpect(status().is(code))
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.status").value(code))
                .andExpect(jsonPath("$.type").value(type));
    }

    private void assertMonthError(MockHttpServletRequestBuilder request, String message) throws Exception {
        problem(request, 400, "/problems/validation-failed")
                .andExpect(jsonPath("$.detail").value("Invalid field(s): month"))
                .andExpect(jsonPath("$.errors.length()").value(1))
                .andExpect(jsonPath("$.errors[0].field").value("month"))
                .andExpect(jsonPath("$.errors[0].message").value(message));
    }

    private void assertNoTariff(String month, String detail) throws Exception {
        problem(cost().queryParam("month", month), 422, "/problems/no-tariff")
                .andExpect(jsonPath("$.title").value("No tariff"))
                .andExpect(jsonPath("$.detail").value(detail));
    }
}
