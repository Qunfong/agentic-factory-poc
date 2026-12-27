package com.example.meter.billing;

import com.example.meter.MeterType;
import com.example.meter.UnknownMeterTypeException;
import org.yaml.snakeyaml.LoaderOptions;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.constructor.SafeConstructor;
import org.yaml.snakeyaml.error.YAMLException;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;

/** All tariff versions, ascending by effectiveFrom. Parsed and validated once; never changes at runtime. */
public final class Tariffs {
    public static final String CURRENCY = "EUR";
    public static final String CLASSPATH_LOCATION = "tariffs.yaml";

    private static final Pattern MONTH = Pattern.compile("[0-9]{4}-(0[1-9]|1[0-2])");
    private static final Pattern RATE = Pattern.compile("(0|[1-9][0-9]*)(\\.[0-9]+)?");

    /** One version: applies from effectiveFrom until the next version's month. */
    public record TariffVersion(YearMonth effectiveFrom, Map<MeterType, Rates> rates) {}

    /** Per-kWh rates; scale as written in the file ("0.30" keeps scale 2). */
    public record Rates(BigDecimal day, BigDecimal night) {}

    private final List<TariffVersion> versions;

    private Tariffs(List<TariffVersion> versions) {
        this.versions = versions;
    }

    /** Reads CLASSPATH_LOCATION; throws InvalidTariffFileException if missing or invalid. */
    public static Tariffs loadFromClasspath() {
        try (InputStream in = Tariffs.class.getClassLoader().getResourceAsStream(CLASSPATH_LOCATION)) {
            if (in == null) {
                throw new InvalidTariffFileException(CLASSPATH_LOCATION + ": not found on the classpath");
            }
            return parse(new String(in.readAllBytes(), StandardCharsets.UTF_8), CLASSPATH_LOCATION);
        } catch (IOException e) {
            throw new UncheckedIOException(CLASSPATH_LOCATION + ": cannot be read", e);
        }
    }

    /** Pure: parses and validates YAML text; source is the name used in error messages. */
    public static Tariffs parse(String yaml, String source) {
        LoaderOptions options = new LoaderOptions();
        options.setAllowDuplicateKeys(false);
        Object document;
        try {
            document = new Yaml(new SafeConstructor(options)).load(yaml);
        } catch (YAMLException e) {
            throw new InvalidTariffFileException(source + ": not valid YAML: " + e.getMessage());
        }

        Map<?, ?> root = mapping(document, source, "document");
        requireExactKeys(root, source, "document", "versions");
        if (!(root.get("versions") instanceof List<?> list) || list.isEmpty()) {
            throw invalid(source, "versions", "must be a non-empty list");
        }

        List<TariffVersion> result = new ArrayList<>();
        Map<YearMonth, Integer> firstIndex = new HashMap<>();
        for (int i = 0; i < list.size(); i++) {
            String path = "versions[" + i + "]";
            Map<?, ?> version = mapping(list.get(i), source, path);
            if (!version.containsKey("effectiveFrom")) {
                throw invalid(source, path, "missing key effectiveFrom");
            }
            Object month = version.get("effectiveFrom");
            if (!(month instanceof String text) || !MONTH.matcher(text).matches()) {
                throw invalid(source, path + ".effectiveFrom", "must be a month written as YYYY-MM, e.g. \"2026-01\"");
            }
            YearMonth effectiveFrom = YearMonth.parse(text);
            path += " (effectiveFrom " + text + ")";
            Integer previous = firstIndex.putIfAbsent(effectiveFrom, i);
            if (previous != null) {
                throw invalid(source, path, "duplicate effectiveFrom, already used by versions[" + previous + "]");
            }
            requireExactKeys(version, source, path, "effectiveFrom", "rates");
            result.add(new TariffVersion(effectiveFrom, rates(version.get("rates"), source, path + ".rates")));
        }
        result.sort(Comparator.comparing(TariffVersion::effectiveFrom));
        return new Tariffs(List.copyOf(result));
    }

    public List<TariffVersion> versions() {
        return versions;
    }

    /** The version with the greatest effectiveFrom <= month; empty if month is before the first version. */
    public Optional<TariffVersion> versionFor(YearMonth month) {
        TariffVersion found = null;
        for (TariffVersion v : versions) { // ascending, so the last match wins
            if (v.effectiveFrom().isAfter(month)) {
                break;
            }
            found = v;
        }
        return Optional.ofNullable(found);
    }

    private static Map<MeterType, Rates> rates(Object value, String source, String path) {
        Map<?, ?> map = mapping(value, source, path);
        if (map.isEmpty()) {
            throw invalid(source, path, "must list at least one meter type");
        }
        Map<MeterType, Rates> rates = new EnumMap<>(MeterType.class);
        for (Map.Entry<?, ?> entry : map.entrySet()) {
            String typePath = path + "." + entry.getKey();
            MeterType type;
            try {
                type = MeterType.fromWire(String.valueOf(entry.getKey()));
            } catch (UnknownMeterTypeException e) {
                throw invalid(source, typePath, "unknown meter type");
            }
            Map<?, ?> band = mapping(entry.getValue(), source, typePath);
            requireExactKeys(band, source, typePath, "day", "night");
            rates.put(type, new Rates(rate(band.get("day"), source, typePath + ".day"),
                    rate(band.get("night"), source, typePath + ".night")));
        }
        return Collections.unmodifiableMap(rates);
    }

    private static BigDecimal rate(Object value, String source, String path) {
        if (!(value instanceof String text) || !RATE.matcher(text).matches()) {
            throw invalid(source, path, "must be a non-negative decimal written as a quoted string, e.g. \"0.30\"");
        }
        return new BigDecimal(text);
    }

    private static Map<?, ?> mapping(Object value, String source, String path) {
        if (!(value instanceof Map<?, ?> map)) {
            throw invalid(source, path, "must be a mapping");
        }
        return map;
    }

    private static void requireExactKeys(Map<?, ?> map, String source, String path, String... keys) {
        Set<String> expected = Set.of(keys);
        for (String key : keys) {
            if (!map.containsKey(key)) {
                throw invalid(source, path, "missing key " + key);
            }
        }
        Set<Object> extra = new LinkedHashSet<>(map.keySet());
        extra.removeAll(expected);
        if (!extra.isEmpty()) {
            throw invalid(source, path, "unexpected key(s) " + extra);
        }
    }

    private static InvalidTariffFileException invalid(String source, String path, String reason) {
        return new InvalidTariffFileException(source + ": " + path + ": " + reason);
    }
}
