package com.example.meter;

import java.nio.charset.StandardCharsets;
import org.springframework.core.io.ClassPathResource;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/** Serves the operator's read-only meter overview page; the page loads its data from /meters and /readings/latest. */
@RestController
public class OverviewController {

    // the file lives outside static/: resource mappings are off (application.properties) and stay off
    static final String PAGE = "pages/overview.html";
    static final MediaType TEXT_HTML_UTF8 = new MediaType("text", "html", StandardCharsets.UTF_8);

    @GetMapping(value = "/overview.html", produces = MediaType.TEXT_HTML_VALUE)
    public ResponseEntity<Resource> overview() {
        return ResponseEntity.ok().contentType(TEXT_HTML_UTF8).body(new ClassPathResource(PAGE));
    }
}
