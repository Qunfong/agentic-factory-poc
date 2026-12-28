package com.example.meter.billing;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.example.meter.MeterController;
import com.example.meter.MeterService;
import com.example.meter.ReadingController;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest({CostController.class, MeterController.class, ReadingController.class})
@Import(MeterService.class)
class SolarCostTest {
    @Autowired MockMvc mvc;

    @Test
    @Tag("AC-F165-1")
    void ac1_credits_both_bands_without_negating_energy_or_rates() throws Exception {
        registerSolar("solar-credit");
        postReading("solar-credit", "2026-03-02T11:00:00Z", "10"); // Monday, day
        postReading("solar-credit", "2026-03-08T11:00:00Z", "5"); // Sunday, night

        assertCost("solar-credit", "2026-03", """
                {"meterId":"solar-credit","month":"2026-03","tariffVersion":"2026-01","currency":"EUR",
                 "kwh":15,"unroundedAmount":"-1.20","amount":"-1.20",
                 "bands":[{"band":"day","kwh":10,"rate":"0.08","amount":"-0.80"},
                          {"band":"night","kwh":5,"rate":"0.08","amount":"-0.40"}]}
                """);
    }

    @Test
    @Tag("AC-F165-2")
    void ac2_rounds_a_half_cent_credit_away_from_zero_only_in_the_total() throws Exception {
        registerSolar("solar-half-cent");
        postReading("solar-half-cent", "2026-03-02T11:00:00Z", "0.0625");

        assertCost("solar-half-cent", "2026-03", """
                {"meterId":"solar-half-cent","month":"2026-03","tariffVersion":"2026-01","currency":"EUR",
                 "kwh":0.0625,"unroundedAmount":"-0.005","amount":"-0.01",
                 "bands":[{"band":"day","kwh":0.0625,"rate":"0.08","amount":"-0.005"},
                          {"band":"night","kwh":0,"rate":"0.08","amount":"0.00"}]}
                """);
    }

    @Test
    @Tag("AC-F165-3")
    void ac3_formats_all_amounts_as_unsigned_zero_in_an_empty_month() throws Exception {
        registerSolar("solar-empty");

        assertZeroCost("solar-empty", "2026-01");
    }

    @Test
    @Tag("AC-F165-3")
    void ac3_formats_all_amounts_as_unsigned_zero_with_zero_kwh_readings() throws Exception {
        registerSolar("solar-zero");
        postReading("solar-zero", "2026-03-02T11:00:00Z", "0.0000");
        postReading("solar-zero", "2026-03-08T11:00:00Z", "0");

        assertZeroCost("solar-zero", "2026-03");
    }

    private void assertZeroCost(String meterId, String month) throws Exception {
        assertCost(meterId, month, """
                {"meterId":"%s","month":"%s","tariffVersion":"2026-01","currency":"EUR",
                 "kwh":0,"unroundedAmount":"0.00","amount":"0.00",
                 "bands":[{"band":"day","kwh":0,"rate":"0.08","amount":"0.00"},
                          {"band":"night","kwh":0,"rate":"0.08","amount":"0.00"}]}
                """.formatted(meterId, month));
    }

    private void assertCost(String meterId, String month, String expectedJson) throws Exception {
        mvc.perform(get("/meters/{id}/cost", meterId).queryParam("month", month))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(content().json(expectedJson, JsonCompareMode.STRICT));
    }

    private void registerSolar(String meterId) throws Exception {
        mvc.perform(post("/meters").contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"id":"%s","type":"solar"}
                                """.formatted(meterId)))
                .andExpect(status().isCreated());
    }

    private void postReading(String meterId, String takenAt, String kwh) throws Exception {
        mvc.perform(post("/readings").contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":%s}
                                """.formatted(meterId, takenAt, kwh)))
                .andExpect(status().isCreated());
    }
}
