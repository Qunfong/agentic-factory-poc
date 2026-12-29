package com.example.meter;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Arrays;
import java.util.List;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(controllers = {ReadingController.class, MeterController.class})
@Import(MeterService.class)
class MeterHealthConsistencyTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @Test
    @Tag("AC-F197-1")
    void ac_f197_1_includes_reading_written_before_registry_snapshot() {
        Instant recent = Instant.now().minus(1, ChronoUnit.HOURS);
        class RegistryWithConcurrentWrite extends MeterService {
            final ReadingController controller = new ReadingController(this, 100);
            int snapshots;

            @Override
            public List<Meter> findAll() {
                if (++snapshots == 1) {
                    register("m-race", MeterType.ELECTRICITY);
                    controller.add(new ReadingController.Reading("m-race", recent, BigDecimal.ONE));
                    List<Meter> snapshot = super.findAll();
                    register("m-too-late", MeterType.ELECTRICITY);
                    return snapshot;
                }
                return super.findAll();
            }
        }
        var registry = new RegistryWithConcurrentWrite();

        assertThat(registry.controller.health())
                .containsExactly(new ReadingController.MeterHealth("m-race", List.of("OK")));
        assertThat(registry.snapshots).isEqualTo(1);
    }

    @Test
    @Tag("AC-F197-2")
    void ac_f197_2_returns_sorted_health_for_each_registered_meter_with_unchanged_statuses() throws Exception {
        Instant now = Instant.now().truncatedTo(ChronoUnit.SECONDS);
        List<String> ids = List.of("m-stale-spike", "m-stale", "m-recent", "m-empty", "m-recent-spike");
        for (String id : ids) {
            mvc.perform(post("/meters")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {"id":"%s","type":"electricity"}
                                    """.formatted(id)))
                    .andExpect(status().isCreated());
        }
        postReading("m-recent", now.minus(1, ChronoUnit.HOURS), 1);
        postReading("m-stale", now.minus(30, ChronoUnit.HOURS), 1);
        postReading("m-stale", now.plus(48, ChronoUnit.HOURS), 1);
        for (int hour = 2; hour <= 11; hour++) {
            postReading("m-recent-spike", now.minus(hour, ChronoUnit.HOURS), 1);
            postReading("m-stale-spike", now.minus(30 + hour, ChronoUnit.HOURS), 1);
        }
        postReading("m-recent-spike", now.minus(1, ChronoUnit.HOURS), 4);
        postReading("m-stale-spike", now.minus(31, ChronoUnit.HOURS), 4);

        String body = mvc.perform(get("/meters/health"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andReturn().getResponse().getContentAsString();

        assertThat(healthOf(ids, body)).containsExactly(
                new ReadingController.MeterHealth("m-empty", List.of("SILENT")),
                new ReadingController.MeterHealth("m-recent", List.of("OK")),
                new ReadingController.MeterHealth("m-recent-spike", List.of("SPIKE")),
                new ReadingController.MeterHealth("m-stale", List.of("SILENT")),
                new ReadingController.MeterHealth("m-stale-spike", List.of("SILENT", "SPIKE")));
    }

    private List<ReadingController.MeterHealth> healthOf(List<String> ids, String body) throws Exception {
        return Arrays.stream(json.readValue(body, ReadingController.MeterHealth[].class))
                .filter(health -> ids.contains(health.meterId()))
                .toList();
    }

    private void postReading(String meterId, Instant takenAt, int kwh) throws Exception {
        mvc.perform(post("/readings")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"meterId":"%s","takenAt":"%s","kwh":%d}
                                """.formatted(meterId, takenAt, kwh)))
                .andExpect(status().isCreated());
    }
}
