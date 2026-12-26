package com.example.meter;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.stream.Collectors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = MeterController.class)
@Import({MeterService.class})
@DirtiesContext(classMode = DirtiesContext.ClassMode.BEFORE_EACH_TEST_METHOD)
class MeterListTest {

    @Autowired
    MockMvc mockMvc;

    @Autowired
    ObjectMapper objectMapper;

    private void register(String id, String typeWire) throws Exception {
        String body = "{\n" +
                "  \"id\": \"" + id + "\",\n" +
                "  \"type\": \"" + typeWire + "\"\n" +
                "}";
        mockMvc.perform(post("/meters")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated());
    }

    @Test
    @Tag("AC-F89-1")
    void ac_f89_1_lists_all_registered_meters_with_id_type_unit() throws Exception {
        // arrange: register two meters
        register("m-1", "electricity");
        register("m-2", "gas");

        // act
        MvcResult result = mockMvc.perform(get("/meters"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andReturn();

        // assert: parse JSON array and verify exactly one entry per registered meter with expected fields only
        String json = result.getResponse().getContentAsString(StandardCharsets.UTF_8);
        List<Map<String, Object>> list = objectMapper.readValue(json, new TypeReference<List<Map<String, Object>>>() {});
        assertThat(list).hasSize(2);

        Map<String, Map<String, Object>> byId = list.stream()
                .collect(Collectors.toMap(m -> Objects.toString(m.get("id")), m -> m));

        // m-1: electricity -> kWh
        Map<String, Object> m1 = byId.get("m-1");
        assertThat(m1).isNotNull();
        assertThat(m1.keySet()).containsExactlyInAnyOrder("id", "type", "unit");
        assertThat(m1.get("type")).isEqualTo("electricity");
        assertThat(m1.get("unit")).isEqualTo("kWh");

        // m-2: gas -> m3
        Map<String, Object> m2 = byId.get("m-2");
        assertThat(m2).isNotNull();
        assertThat(m2.keySet()).containsExactlyInAnyOrder("id", "type", "unit");
        assertThat(m2.get("type")).isEqualTo("gas");
        assertThat(m2.get("unit")).isEqualTo("m3");
    }

    @Test
    @Tag("AC-F89-2")
    void ac_f89_2_orders_entries_by_id_string_natural_order() throws Exception {
        // arrange: register ids out of order
        List<String> ids = List.of("c", "a", "b", "m-10", "m-2", "M-1");
        for (String id : ids) {
            register(id, "electricity");
        }

        // act
        MvcResult result = mockMvc.perform(get("/meters"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andReturn();

        // assert: ids are globally sorted by String natural order
        String json = result.getResponse().getContentAsString(StandardCharsets.UTF_8);
        List<Map<String, Object>> list = objectMapper.readValue(json, new TypeReference<List<Map<String, Object>>>() {});
        List<String> returnedIds = list.stream().map(m -> Objects.toString(m.get("id"))).toList();

        List<String> expectedOrder = new ArrayList<>(ids);
        expectedOrder.sort(Comparator.naturalOrder());

        assertThat(returnedIds).isEqualTo(expectedOrder);
    }

    @Test
    @Tag("AC-F89-3")
    void ac_f89_3_returns_empty_array_when_no_meters_registered() throws Exception {
        mockMvc.perform(get("/meters"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(content().json("[]"));
    }
}
