package com.example.meter.billing;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;
import java.util.TreeMap;

@RestController
public class TariffController {
    private final Tariffs tariffs;

    /** Only constructor, no parameters: bare @WebMvcTest slices load every controller (see proposed-tariff-file-loading ADR). */
    public TariffController() {
        this.tariffs = Tariffs.loadFromClasspath();
    }

    public record TariffsResponse(String currency, List<VersionResponse> versions) {}

    public record VersionResponse(String effectiveFrom, Map<String, RatesResponse> rates) {}

    public record RatesResponse(String day, String night) {}

    @GetMapping("/tariffs")
    public TariffsResponse tariffs() {
        List<VersionResponse> versions = tariffs.versions().stream().map(version -> {
            Map<String, RatesResponse> rates = new TreeMap<>();
            version.rates().forEach((type, r) -> rates.put(type.wire(),
                    new RatesResponse(r.day().toPlainString(), r.night().toPlainString())));
            return new VersionResponse(version.effectiveFrom().toString(), rates);
        }).toList();
        return new TariffsResponse(Tariffs.CURRENCY, versions);
    }
}
