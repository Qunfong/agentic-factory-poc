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
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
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
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@WebMvcTest(ReadingController.class)
@Import(MeterService.class)
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class IdempotentReadingTest {
    private static final String METER = "m-f119";
    private static final String TAKEN_AT = "2026-01-01T00:00:00Z";
    private static final String DAY = "2026-01-01";

    @Autowired MockMvc mvc;
    @Autowired MeterService meters;
    @Autowired ObjectMapper json;

    @Test
    @Tag("AC-F119-1")
    void ac_f119_1_creates_and_returns_a_new_reading() throws Exception {
        register(METER);
        assertCount(METER, 0);

        MvcResult created = postReading(METER, TAKEN_AT, "12.5")
                .andExpect(status().isCreated())
                .andReturn();

        assertReadingBody(created, METER, TAKEN_AT, "12.5");
        assertCount(METER, 1);
    }

    @ParameterizedTest
    @ValueSource(strings = {"12.50", "1.25E+1"})
    @Tag("AC-F119-2")
    void ac_f119_2_returns_the_stored_reading_without_changing_read_views(String retryKwh) throws Exception {
        register(METER);
        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());
        assertCount(METER, 1);
        String listBefore = body(mvc.perform(readings(METER))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andReturn());
        String exportBefore = body(mvc.perform(get("/readings/export")).andExpect(status().isOk()).andReturn());
        String consumptionBefore = body(mvc.perform(consumption(METER)).andExpect(status().isOk()).andReturn());

        MvcResult retry = postReading(METER, TAKEN_AT, retryKwh)
                .andExpect(status().isOk())
                .andReturn();

        ReadingBody stored = assertReadingBody(retry, METER, TAKEN_AT, "12.5");
        assertThat(stored.kwh().scale()).as("scale of the stored kwh in the retry response").isEqualTo(1);
        assertCount(METER, 1);
        mvc.perform(readings(METER)).andExpect(status().isOk())
                .andExpect(content().json(listBefore, JsonCompareMode.STRICT));
        mvc.perform(get("/readings/export")).andExpect(status().isOk())
                .andExpect(content().string(exportBefore));
        mvc.perform(consumption(METER)).andExpect(status().isOk())
                .andExpect(content().json(consumptionBefore, JsonCompareMode.STRICT));
    }

    @Test
    @Tag("AC-F119-3")
    void ac_f119_3_reports_conflicting_kwh_without_overwriting_the_reading() throws Exception {
        register(METER);
        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());

        postReading(METER, TAKEN_AT, "13")
                .andExpect(status().isConflict())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("/problems/reading-conflict"))
                .andExpect(jsonPath("$.title").value("Reading conflict"))
                .andExpect(jsonPath("$.status").value(409));

        assertCount(METER, 1);
        MvcResult list = mvc.perform(readings(METER))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].kwh").isNumber())
                .andReturn();
        ReadingBody[] stored = json.readValue(list.getResponse().getContentAsByteArray(), ReadingBody[].class);
        assertThat(stored).hasSize(1);
        assertThat(stored[0].meterId()).isEqualTo(METER);
        assertThat(stored[0].takenAt()).isEqualTo(TAKEN_AT);
        assertThat(stored[0].kwh()).isEqualByComparingTo(new BigDecimal("12.5"));
    }

    @Test
    @Tag("AC-F119-4")
    void ac_f119_4_keeps_same_instant_separate_for_case_sensitive_meter_ids() throws Exception {
        register(METER);
        register("m-f119-other");
        register("M-f119");
        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());

        postReading("m-f119-other", TAKEN_AT, "12.5").andExpect(status().isCreated());
        postReading("M-f119", TAKEN_AT, "13").andExpect(status().isCreated());

        assertCount(METER, 1);
        assertCount("m-f119-other", 1);
        assertCount("M-f119", 1);
    }

    @ParameterizedTest
    @CsvSource({"12.5, 200", "13, 409"})
    @Tag("AC-F119-5")
    void ac_f119_5_treats_both_z_spellings_as_the_same_instant(String retryKwh, int expectedStatus)
            throws Exception {
        register(METER);
        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());

        postReading(METER, "2026-01-01T00:00:00.000Z", retryKwh)
                .andExpect(status().is(expectedStatus));

        assertCount(METER, 1);
    }

    @Test
    @Tag("AC-F119-5")
    void ac_f119_5_creates_a_new_reading_one_millisecond_later() throws Exception {
        register(METER);
        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());

        postReading(METER, "2026-01-01T00:00:00.001Z", "12.5").andExpect(status().isCreated());

        assertCount(METER, 2);
    }

    @Test
    @Tag("AC-F119-6")
    void ac_f119_6_creates_only_one_reading_for_twenty_concurrent_posts() throws Exception {
        register(METER);
        int requestCount = 20;
        CountDownLatch ready = new CountDownLatch(requestCount);
        CountDownLatch start = new CountDownLatch(1);
        var workers = Executors.newFixedThreadPool(requestCount,
                Thread.ofPlatform().daemon().name("reading-post-", 0).factory());
        List<MvcResult> responses = new ArrayList<>();
        try {
            List<Future<MvcResult>> requests = new ArrayList<>();
            for (int i = 0; i < requestCount; i++) {
                requests.add(workers.submit(() -> {
                    ready.countDown();
                    start.await();
                    return postReading(METER, TAKEN_AT, "12.5").andReturn();
                }));
            }
            assertThat(ready.await(10, TimeUnit.SECONDS)).as("all POST workers are ready").isTrue();
            start.countDown();
            for (Future<MvcResult> request : requests) {
                responses.add(request.get(10, TimeUnit.SECONDS));
            }
        } finally {
            workers.shutdownNow();
        }

        List<Integer> statuses = responses.stream().map(r -> r.getResponse().getStatus()).toList();
        assertThat(statuses).containsOnly(200, 201);
        assertThat(statuses.stream().filter(code -> code == 201).count()).as("created responses").isEqualTo(1);
        assertThat(statuses.stream().filter(code -> code == 200).count()).as("retry responses").isEqualTo(19);
        for (MvcResult response : responses) {
            assertReadingBody(response, METER, TAKEN_AT, "12.5");
        }
        assertCount(METER, 1);
    }

    @Test
    @Tag("AC-F119-7")
    void ac_f119_7_delete_makes_all_deleted_keys_reusable() throws Exception {
        register(METER);
        String secondInstant = "2026-01-01T00:00:01Z";
        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());
        postReading(METER, secondInstant, "15").andExpect(status().isCreated());

        mvc.perform(delete("/readings").param("meterId", METER)).andExpect(status().isNoContent());
        assertCount(METER, 0);

        postReading(METER, TAKEN_AT, "12.5").andExpect(status().isCreated());
        assertCount(METER, 1);
        postReading(METER, secondInstant, "16").andExpect(status().isCreated());
        assertCount(METER, 2);
    }

    private void register(String meterId) {
        meters.register(meterId, MeterType.ELECTRICITY);
    }

    private ResultActions postReading(String meterId, String takenAt, String kwh) throws Exception {
        return mvc.perform(post("/readings").contentType(MediaType.APPLICATION_JSON).content("""
                {"meterId":"%s","takenAt":"%s","kwh":%s}
                """.formatted(meterId, takenAt, kwh)));
    }

    private void assertCount(String meterId, int expected) throws Exception {
        mvc.perform(get("/readings/count").param("meterId", meterId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.count").value(expected));
    }

    private static MockHttpServletRequestBuilder readings(String meterId) {
        return get("/readings").param("meterId", meterId);
    }

    private static MockHttpServletRequestBuilder consumption(String meterId) {
        return get("/meters/{id}/consumption", meterId).param("from", DAY).param("to", DAY);
    }

    private static String body(MvcResult result) throws Exception {
        return result.getResponse().getContentAsString(StandardCharsets.UTF_8);
    }

    private ReadingBody assertReadingBody(MvcResult result, String meterId, String takenAt, String kwh)
            throws Exception {
        content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON).match(result);
        jsonPath("$.kwh").isNumber().match(result);
        ReadingBody reading = json.readValue(result.getResponse().getContentAsByteArray(), ReadingBody.class);
        assertThat(reading.meterId()).isEqualTo(meterId);
        assertThat(reading.takenAt()).isEqualTo(takenAt);
        assertThat(reading.kwh()).isEqualByComparingTo(new BigDecimal(kwh));
        return reading;
    }

    private record ReadingBody(String meterId, String takenAt, BigDecimal kwh) {}
}
