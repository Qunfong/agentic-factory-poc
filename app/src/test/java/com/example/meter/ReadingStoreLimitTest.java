package com.example.meter;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

@WebMvcTest(controllers = ReadingController.class, properties = "meter.limits.max-readings=3")
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_EACH_TEST_METHOD)
@Tag("AC-F142-5")
class ReadingStoreLimitTest {
    private static final Instant START = Instant.parse("2026-01-01T00:00:00Z");
    private static final String METER_A = "cap-a";
    private static final String METER_B = "cap-b";
    private static final String METER_C = "cap-c";
    private static final String LIMIT_PROPERTY = "meter.limits.max-readings";

    @Autowired MockMvc mvc;
    @Autowired MeterService meters;
    @Autowired ObjectMapper json;

    @Test
    void ac_f142_5_rejects_a_new_key_at_the_shared_limit_without_storing_it() throws Exception {
        fillStoreAcrossTwoMeters();
        meters.register(METER_C, MeterType.ELECTRICITY);

        assertStoreFull(mvc.perform(readingPost(METER_C, 0, "1")), 3);

        assertCount(mvc, 3);
        mvc.perform(get("/readings/count").param("meterId", METER_C))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.count").value(0));
    }

    @Test
    void ac_f142_5_returns_the_stored_reading_for_an_equal_repost_at_capacity() throws Exception {
        fillStoreAcrossTwoMeters();

        byte[] body = mvc.perform(readingPost(METER_A, 0, "12.50"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.meterId").value(METER_A))
                .andExpect(jsonPath("$.takenAt").value(START.toString()))
                .andExpect(jsonPath("$.kwh").isNumber())
                .andReturn().getResponse().getContentAsByteArray();
        BigDecimal returnedKwh = json.readValue(body, ReadingController.Reading.class).kwh();
        assertThat(returnedKwh).isEqualByComparingTo("12.5");
        assertThat(returnedKwh.scale()).as("scale of the original reading, not the repost").isEqualTo(1);
        assertCount(mvc, 3);
    }

    @Test
    void ac_f142_5_reports_a_conflict_instead_of_store_full_for_a_changed_value() throws Exception {
        fillStoreAcrossTwoMeters();

        mvc.perform(readingPost(METER_A, 0, "13"))
                .andExpect(status().isConflict())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/reading-conflict"));

        assertCount(mvc, 3);
        mvc.perform(get("/readings").param("meterId", METER_A))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].takenAt").value(START.toString()))
                .andExpect(jsonPath("$[0].kwh").value(12.5));
    }

    @Test
    void ac_f142_5_delete_reopens_exactly_the_slots_it_freed() throws Exception {
        fillStoreAcrossTwoMeters();

        mvc.perform(delete("/readings").param("meterId", METER_A)).andExpect(status().isNoContent());
        assertCount(mvc, 1);

        mvc.perform(readingPost(METER_B, 1, "2")).andExpect(status().isCreated());
        mvc.perform(readingPost(METER_B, 2, "3")).andExpect(status().isCreated());
        assertStoreFull(mvc.perform(readingPost(METER_B, 3, "4")), 3);
        assertCount(mvc, 3);
    }

    @Test
    void ac_f142_5_concurrent_posts_for_distinct_keys_do_not_oversubscribe_the_store() throws Exception {
        meters.register(METER_A, MeterType.ELECTRICITY);
        int requestCount = 12;
        CountDownLatch ready = new CountDownLatch(requestCount);
        CountDownLatch start = new CountDownLatch(1);
        var workers = Executors.newFixedThreadPool(requestCount);
        List<Integer> statuses = new ArrayList<>();
        try {
            List<Future<Integer>> requests = new ArrayList<>();
            for (int i = 0; i < requestCount; i++) {
                int seconds = i;
                requests.add(workers.submit(() -> {
                    ready.countDown();
                    start.await();
                    return mvc.perform(readingPost(METER_A, seconds, "1"))
                            .andReturn().getResponse().getStatus();
                }));
            }
            assertThat(ready.await(10, TimeUnit.SECONDS)).as("all POST workers are ready").isTrue();
            start.countDown();
            for (Future<Integer> request : requests) {
                statuses.add(request.get(10, TimeUnit.SECONDS));
            }
        } finally {
            workers.shutdownNow();
        }

        assertThat(statuses).containsOnly(201, 507);
        assertThat(statuses.stream().filter(code -> code == 201).count()).isEqualTo(3);
        assertCount(mvc, 3);
    }

    @Test
    void ac_f142_5_zero_limit_rejects_even_the_first_reading() {
        readingContext().withPropertyValues(LIMIT_PROPERTY + "=0").run(context -> {
            assertThat(context).hasNotFailed();
            context.getBean(MeterService.class).register(METER_A, MeterType.ELECTRICITY);
            MockMvc zeroLimitMvc = mvcFor(context.getBean(ReadingController.class));

            assertStoreFull(zeroLimitMvc.perform(readingPost(METER_A, 0, "1")), 0);
            assertCount(zeroLimitMvc, 0);
        });
    }

    @Test
    void ac_f142_5_negative_limit_prevents_context_startup() {
        readingContext().withPropertyValues(LIMIT_PROPERTY + "=-1").run(context ->
                assertThat(context).hasFailed().getFailure().hasRootCauseInstanceOf(IllegalArgumentException.class));
    }

    @Test
    void ac_f142_5_missing_property_defaults_to_ten_thousand_readings() {
        readingContext().run(context -> {
            assertThat(context).hasNotFailed();
            context.getBean(MeterService.class).register(METER_A, MeterType.ELECTRICITY);
            ReadingController controller = context.getBean(ReadingController.class);
            // Use the public creation method to fill this large store without 10,000 MockMvc dispatches.
            for (int i = 0; i < 10_000; i++) {
                var reading = new ReadingController.Reading(METER_A, START.plusSeconds(i), BigDecimal.ONE);
                assertThat(controller.add(reading).getStatusCode()).as("reading %s", i + 1)
                        .isEqualTo(HttpStatus.CREATED);
            }

            MockMvc defaultLimitMvc = mvcFor(controller);
            assertStoreFull(defaultLimitMvc.perform(readingPost(METER_A, 10_000, "1")), 10_000);
            assertCount(defaultLimitMvc, 10_000);
        });
    }

    private void fillStoreAcrossTwoMeters() throws Exception {
        meters.register(METER_A, MeterType.ELECTRICITY);
        meters.register(METER_B, MeterType.ELECTRICITY);
        mvc.perform(readingPost(METER_A, 0, "12.5")).andExpect(status().isCreated());
        mvc.perform(readingPost(METER_A, 1, "1")).andExpect(status().isCreated());
        mvc.perform(readingPost(METER_B, 0, "1")).andExpect(status().isCreated());
    }

    private static ApplicationContextRunner readingContext() {
        // Do not load application.properties here: the missing-property case checks the fallback.
        return new ApplicationContextRunner().withUserConfiguration(ReadingController.class, MeterService.class);
    }

    private static MockMvc mvcFor(ReadingController controller) {
        return MockMvcBuilders.standaloneSetup(controller).setControllerAdvice(new MeterProblemHandler()).build();
    }

    private static MockHttpServletRequestBuilder readingPost(String meterId, int seconds, String kwh) {
        return post("/readings").contentType(MediaType.APPLICATION_JSON).content("""
                {"meterId":"%s","takenAt":"%s","kwh":%s}
                """.formatted(meterId, START.plusSeconds(seconds), kwh));
    }

    private static void assertStoreFull(ResultActions response, int limit) throws Exception {
        response.andExpect(status().is(507))
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/store-full"))
                .andExpect(jsonPath("$.title").value("Reading store full"))
                .andExpect(jsonPath("$.status").value(507))
                .andExpect(jsonPath("$.detail").value("The reading store holds the maximum of " + limit
                        + " readings; delete readings to free room"));
    }

    private static void assertCount(MockMvc mvc, int expected) throws Exception {
        mvc.perform(get("/readings/count"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.count").value(expected));
    }
}
