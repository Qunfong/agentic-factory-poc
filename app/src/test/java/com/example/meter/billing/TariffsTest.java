package com.example.meter.billing;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;

import java.time.YearMonth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(TariffController.class)
class TariffsTest {
    private static final String SHIPPED_TARIFF_JSON = """
            {
              "currency": "EUR",
              "versions": [{
                "effectiveFrom": "2026-01",
                "rates": {
                  "electricity": {"day": "0.30", "night": "0.21"},
                  "ev_charger": {"day": "0.34", "night": "0.24"},
                  "solar": {"day": "0.08", "night": "0.08"}
                }
              }]
            }
            """;

    @Autowired
    MockMvc mvc;

    @Autowired
    ObjectMapper json;

    @Test
    @Tag("AC-F163-1")
    void ac_f163_1_returns_exact_shipped_tariff_with_json_string_rates_without_meter_data() throws Exception {
        mvc.perform(get("/tariffs"))
                .andExpect(status().isOk())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(content().json(SHIPPED_TARIFF_JSON, JsonCompareMode.STRICT));
    }

    @Test
    @Tag("AC-F163-1")
    void ac_f163_1_writes_meter_type_keys_in_wire_name_order() throws Exception {
        byte[] body = mvc.perform(get("/tariffs"))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsByteArray();

        assertThat(json.readTree(body).at("/versions/0/rates").fieldNames())
                .toIterable().containsExactly("electricity", "ev_charger", "solar");
    }

    @Test
    @Tag("AC-F163-1")
    void ac_f163_1_repeated_get_returns_the_same_body() throws Exception {
        byte[] first = mvc.perform(get("/tariffs"))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsByteArray();

        mvc.perform(get("/tariffs"))
                .andExpect(status().isOk())
                .andExpect(content().bytes(first));
    }

    @Test
    @Tag("AC-F163-1")
    void ac_f163_1_parsed_versions_are_in_ascending_month_order() {
        Tariffs tariffs = Tariffs.parse("""
                versions:
                  - effectiveFrom: 2026-10
                    rates:
                      electricity: {day: "0.40", night: "0.31"}
                  - effectiveFrom: "2026-02"
                    rates:
                      electricity: {day: "0.30", night: "0.21"}
                """, "tariffs.yaml");

        assertThat(tariffs.versions()).extracting(Tariffs.TariffVersion::effectiveFrom)
                .containsExactly(YearMonth.of(2026, 2), YearMonth.of(2026, 10));
    }

    @ParameterizedTest(name = "invalid day rate: {0}")
    @ValueSource(strings = {"0.30", "\"-0.30\"", "\"abc\"", "\"3E-1\"", "\"0,30\"", "\"\"",
            "\"+0.30\"", "\"00.30\"", "\"0.\""})
    @Tag("AC-F163-2")
    void ac_f163_2_rejects_invalid_day_rate_and_names_its_path(String rate) {
        assertInvalid("""
                versions:
                  - effectiveFrom: "2026-01"
                    rates:
                      electricity: {day: %s, night: "0.21"}
                """.formatted(rate), "versions[0] (effectiveFrom 2026-01).rates.electricity.day");
    }

    @Test
    @Tag("AC-F163-2")
    void ac_f163_2_rejects_an_unquoted_night_rate_and_names_its_path() {
        assertInvalid("""
                versions:
                  - effectiveFrom: "2026-01"
                    rates:
                      electricity: {day: "0.30", night: 0.21}
                """, "versions[0] (effectiveFrom 2026-01).rates.electricity.night");
    }

    @ParameterizedTest(name = "invalid effectiveFrom: {0}")
    @ValueSource(strings = {"\"2026-1\"", "\"2026-00\"", "\"2026-13\"", "\"2026-01-01\"", "2026-01-01", "202601"})
    @Tag("AC-F163-2")
    void ac_f163_2_rejects_invalid_effective_from_and_names_its_path(String month) {
        assertInvalid("""
                versions:
                  - effectiveFrom: %s
                    rates:
                      electricity: {day: "0.30", night: "0.21"}
                """.formatted(month), "versions[0].effectiveFrom");
    }

    @Test
    @Tag("AC-F163-2")
    void ac_f163_2_rejects_missing_effective_from_and_names_the_version() {
        assertInvalid("""
                versions:
                  - rates:
                      electricity: {day: "0.30", night: "0.21"}
                """, "versions[0]", "effectiveFrom");
    }

    @Test
    @Tag("AC-F163-2")
    void ac_f163_2_rejects_duplicate_months_and_names_both_versions() {
        assertInvalid("""
                versions:
                  - effectiveFrom: "2026-01"
                    rates:
                      electricity: {day: "0.30", night: "0.21"}
                  - effectiveFrom: "2026-01"
                    rates:
                      solar: {day: "0.08", night: "0.08"}
                """, "versions[0]", "versions[1]", "(effectiveFrom 2026-01)");
    }

    @ParameterizedTest(name = "unknown meter type: {0}")
    @ValueSource(strings = {"heat_pump", "Electricity"})
    @Tag("AC-F163-2")
    void ac_f163_2_rejects_unknown_meter_types_and_names_their_path(String type) {
        assertInvalid("""
                versions:
                  - effectiveFrom: "2026-01"
                    rates:
                      %s: {day: "0.30", night: "0.21"}
                """.formatted(type), "versions[0] (effectiveFrom 2026-01).rates." + type);
    }

    @Test
    @Tag("AC-F163-2")
    void ac_f163_2_accepts_the_shipped_file_at_controller_construction() {
        assertThatCode(TariffController::new).doesNotThrowAnyException();
    }

    @Test
    @Tag("AC-F163-2")
    void ac_f163_2_loads_one_version_from_the_shipped_classpath_file() {
        assertThat(Tariffs.loadFromClasspath().versions()).hasSize(1);
    }

    private static void assertInvalid(String yaml, String... entryDetails) {
        assertThatThrownBy(() -> Tariffs.parse(yaml, "test-tariffs.yaml"))
                .isInstanceOf(InvalidTariffFileException.class)
                .hasMessageStartingWith("test-tariffs.yaml: ")
                .hasMessageContainingAll(entryDetails);
    }
}
