package com.example.meter;

import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest
@Import(MeterService.class)
class OverviewPageTest {
    private static final String PATH = "/overview.html";
    private static final MediaType HTML_UTF8 = new MediaType("text", "html", StandardCharsets.UTF_8);

    // Keep quoted attribute values intact when scanning opening tags (a value can contain '>').
    private static final String TAG_ATTRIBUTES = "(?:\\s+(?:[^\"'<>]|\"[^\"]*\"|'[^']*')*)?";
    private static final Pattern COMMENT_OR_RAW_ELEMENT = Pattern.compile(
            "(?is)<!--.*?-->|(<(script|style|textarea|title)" + TAG_ATTRIBUTES + ">)(.*?)(</\\2\\s*>)");
    private static final Pattern OPEN_TAG = Pattern.compile("(?i)<[a-z][a-z0-9:-]*(" + TAG_ATTRIBUTES + ")/?>");
    private static final Pattern ATTRIBUTE = Pattern.compile(
            "([^\\s\"'<>/=]+)(?:\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s>]+)))?");
    private static final Pattern TABLE = Pattern.compile("(?is)<table(" + TAG_ATTRIBUTES + ")>(.*?)</table\\s*>");
    private static final Pattern TABLE_HEAD = Pattern.compile("(?is)<thead" + TAG_ATTRIBUTES + ">(.*?)</thead\\s*>");
    private static final Pattern HEADER_CELL = Pattern.compile("(?is)<th" + TAG_ATTRIBUTES + ">([^<]*)</th\\s*>");

    @Autowired
    MockMvc mvc;

    @Test
    @Tag("AC-F121-1")
    void ac_f121_1_plain_get_returns_utf8_html() throws Exception {
        mvc.perform(get(PATH))
                .andExpect(status().isOk())
                .andExpect(content().contentType(HTML_UTF8));
    }

    @Test
    @Tag("AC-F121-2")
    void ac_f121_2_meter_table_has_static_plain_text_headers_in_order() throws Exception {
        String markup = withoutRawText(page());
        var meterTables = TABLE.matcher(markup).results()
                .filter(table -> ATTRIBUTE.matcher(table.group(1)).results().anyMatch(attribute ->
                        "id".equalsIgnoreCase(attribute.group(1)) && "meters".equals(attributeValue(attribute))))
                .toList();
        assertThat(meterTables).as("tables with id=meters").hasSize(1);

        var heads = TABLE_HEAD.matcher(meterTables.getFirst().group(2)).results().toList();
        assertThat(heads).as("static thead in the meters table").hasSize(1);
        var headers = HEADER_CELL.matcher(heads.getFirst().group(1)).results()
                .map(cell -> cell.group(1))
                .toList();
        assertThat(headers).as("plain-text header cells")
                .containsExactly("Meter", "Type", "Unit", "Last reading", "kWh");
    }

    @Test
    @Tag("AC-F121-3")
    void ac_f121_3_src_and_href_use_dot_relative_references_if_present() throws Exception {
        OPEN_TAG.matcher(withoutRawText(page())).results().forEach(tag ->
                ATTRIBUTE.matcher(tag.group(1)).results()
                        .filter(attribute -> "src".equalsIgnoreCase(attribute.group(1))
                                || "href".equalsIgnoreCase(attribute.group(1)))
                        .forEach(attribute -> assertThat(attributeValue(attribute))
                                .as("%s on %s", attribute.group(1), tag.group())
                                .startsWith("./")));
    }

    @Test
    @Tag("AC-F121-4")
    void ac_f121_4_inline_script_names_both_data_sources() throws Exception {
        String scripts = COMMENT_OR_RAW_ELEMENT.matcher(page()).results()
                .filter(element -> "script".equalsIgnoreCase(element.group(2)))
                .map(element -> element.group(3))
                .collect(Collectors.joining("\n"));
        assertThat(scripts).contains("./meters", "./readings/latest");
    }

    @Test
    void post_overview_returns_the_standard_method_not_allowed_problem() throws Exception {
        mvc.perform(post(PATH))
                .andExpect(status().isMethodNotAllowed())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.type").value("about:blank"))
                .andExpect(jsonPath("$.status").value(405));
    }

    private String page() throws Exception {
        return mvc.perform(get(PATH))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
    }

    private static String withoutRawText(String html) {
        // Leave the opening and closing tags so their attributes still count.
        return COMMENT_OR_RAW_ELEMENT.matcher(html).replaceAll("$1$4");
    }

    private static String attributeValue(java.util.regex.MatchResult attribute) {
        for (int group = 2; group <= 4; group++) {
            if (attribute.group(group) != null) {
                return attribute.group(group);
            }
        }
        return "";
    }
}
