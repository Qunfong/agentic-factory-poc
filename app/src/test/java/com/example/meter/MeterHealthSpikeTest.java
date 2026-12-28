package com.example.meter;

import static org.hamcrest.Matchers.contains;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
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

@WebMvcTest(controllers = {ReadingController.class, MeterController.class})
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class MeterHealthSpikeTest {
    private static final String METER_ID = "m-spike";

    @Autowired MockMvc mvc;

    private final Instant base = Instant.now().truncatedTo(ChronoUnit.SECONDS);

    @ParameterizedTest
    @ValueSource(strings = {"3.1", "3.000000000000000000000000000001"})
    @Tag("AC-F162-1")
    void ac_f162_1_flags_latest_strictly_above_three_times_mean(String latestKwh) throws Exception {
        register(METER_ID);
        for (int hour = -11; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading(METER_ID, -1, latestKwh);

        expectStatuses(METER_ID, "SPIKE");
    }

    @Test
    @Tag("AC-F162-1")
    void ac_f162_1_flags_spike_when_newest_reading_was_posted_first() throws Exception {
        register(METER_ID);
        postReading(METER_ID, -1, "3.1");
        for (int hour = -11; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }

        expectStatuses(METER_ID, "SPIKE");
    }

    @ParameterizedTest
    @ValueSource(strings = {"3", "3.000"})
    @Tag("AC-F162-1")
    void ac_f162_1_does_not_flag_exactly_three_times_mean(String latestKwh) throws Exception {
        register(METER_ID);
        for (int hour = -11; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading(METER_ID, -1, latestKwh);

        expectStatuses(METER_ID, "OK");
    }

    @ParameterizedTest
    @ValueSource(ints = {0, 9})
    @Tag("AC-F162-2")
    void ac_f162_2_never_flags_with_fewer_than_ten_predecessors(int predecessors) throws Exception {
        register(METER_ID);
        for (int hour = -(predecessors + 1); hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading(METER_ID, -1, "100");

        expectStatuses(METER_ID, "OK");
    }

    @Test
    @Tag("AC-F162-2")
    void ac_f162_2_does_not_count_readings_from_another_meter() throws Exception {
        register(METER_ID);
        register("m-other");
        for (int hour = -10; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading("m-other", -11, "1");
        postReading(METER_ID, -1, "100");

        expectStatuses(METER_ID, "OK");
    }

    @Test
    @Tag("AC-F162-2")
    void ac_f162_2_keeps_meter_without_readings_silent_only() throws Exception {
        register(METER_ID);

        expectStatuses(METER_ID, "SILENT");
    }

    @Test
    @Tag("AC-F162-3")
    void ac_f162_3_ignores_outlier_older_than_ten_immediate_predecessors() throws Exception {
        register(METER_ID);
        for (int hour = -11; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        // Posted last among the predecessors, but oldest by takenAt.
        postReading(METER_ID, -20, "1000");
        postReading(METER_ID, -1, "4");

        expectStatuses(METER_ID, "SPIKE");
    }

    @ParameterizedTest
    @ValueSource(strings = {"1", "100"})
    @Tag("AC-F162-3")
    void ac_f162_3_excludes_future_reading_from_latest_and_window(String futureKwh) throws Exception {
        register(METER_ID);
        for (int hour = -11; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading(METER_ID, -1, "3.1");
        postReading(METER_ID, 48, futureKwh);

        expectStatuses(METER_ID, "SPIKE");
    }

    @Test
    @Tag("AC-F162-3")
    void ac_f162_3_does_not_use_future_reading_to_complete_history() throws Exception {
        register(METER_ID);
        for (int hour = -11; hour <= -2; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading(METER_ID, 48, "100");

        expectStatuses(METER_ID, "OK");
    }

    @Test
    @Tag("AC-F162-4")
    void ac_f162_4_returns_silent_before_spike_without_ok_or_duplicates() throws Exception {
        register(METER_ID);
        for (int hour = -35; hour <= -26; hour++) {
            postReading(METER_ID, hour, "1");
        }
        postReading(METER_ID, -25, "10");

        expectStatuses(METER_ID, "SILENT", "SPIKE");
    }

    private void register(String meterId) throws Exception {
        mvc.perform(post("/meters")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"id":"%s","type":"electricity"}
                                """.formatted(meterId)))
                .andExpect(status().isCreated());
    }

    private void postReading(String meterId, int hourOffset, String kwh) throws Exception {
        mvc.perform(post("/readings")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":%s}
                                """.formatted(meterId, base.plus(hourOffset, ChronoUnit.HOURS), kwh)))
                .andExpect(status().isCreated());
    }

    private void expectStatuses(String meterId, String... expected) throws Exception {
        mvc.perform(get("/meters/health"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$[?(@.meterId == '%s')].statuses".formatted(meterId),
                        contains(List.of(expected))));
    }
}
