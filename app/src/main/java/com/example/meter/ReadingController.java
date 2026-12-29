package com.example.meter;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CopyOnWriteArrayList;
import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/** Seed endpoint so the factory has something real to extend. */
@RestController
public class ReadingController implements ReadingSource {

    public record Reading(@NotBlank @Size(max = 64, message = "must be at most 64 characters") String meterId,
                          @NotNull @TakenAtBounds Instant takenAt,
                          @NotNull @DecimalMin("0") @KwhBounds BigDecimal kwh) {}

    /** Number of stored readings, of all meters or of one meter; never negative. */
    public record ReadingCount(long count) {}

    /** Consumption of one meter on one UTC date; kwh is the sum of that date's readings, 0 if none. */
    public record DailyConsumption(LocalDate date, BigDecimal kwh) {}

    /** Health of one registered meter; statuses is ["OK"] or a non-empty subset of ["SILENT", "SPIKE"] in that order. */
    public record MeterHealth(String meterId, List<String> statuses) {}

    static final Duration SILENT_AFTER = Duration.ofHours(24);
    static final String STATUS_OK = "OK";
    static final String STATUS_SILENT = "SILENT";
    static final String STATUS_SPIKE = "SPIKE";
    static final int SPIKE_WINDOW = 10;                              // readings before the latest
    static final BigDecimal SPIKE_FACTOR = BigDecimal.valueOf(3);    // latest > 3 x mean

    static final int MAX_RANGE_DATES = 31;
    // strict yyyy-MM-dd; STRICT rejects 2026-02-30, the pattern rejects 2026-1-5, offsets and times
    static final DateTimeFormatter ISO_DATE_STRICT =
            DateTimeFormatter.ofPattern("uuuu-MM-dd").withResolverStyle(ResolverStyle.STRICT);

    static final String CSV_HEADER = "meterId,timestamp,value";
    // explicit UTF-8: StringHttpMessageConverter would otherwise default to ISO-8859-1
    static final MediaType TEXT_CSV_UTF8 = new MediaType("text", "csv", StandardCharsets.UTF_8);

    private final List<Reading> readings = new CopyOnWriteArrayList<>();
    // guards every write to readings (POST and DELETE); reads use snapshot iterators without it
    private final Object writeLock = new Object();
    private final MeterService meters;
    private final int maxReadings;

    static final String MAX_READINGS_PROPERTY = "meter.limits.max-readings";

    public ReadingController(MeterService meters,
                             @Value("${" + MAX_READINGS_PROPERTY + ":10000}") int maxReadings) {
        if (maxReadings < 0) {
            throw new IllegalArgumentException(MAX_READINGS_PROPERTY + " must not be negative: " + maxReadings);
        }
        this.meters = meters;
        this.maxReadings = maxReadings;
    }

    @Override
    public List<Reading> readingsOf(String meterId) {
        return readings.stream().filter(r -> r.meterId().equals(meterId)).toList(); // snapshot iterator
    }

    @PostMapping("/readings")
    public ResponseEntity<Reading> add(@Valid @RequestBody Reading reading) {
        meters.find(reading.meterId()); // throws MeterNotFoundException (404) before anything is stored
        synchronized (writeLock) { // check and add are one step under concurrent posts
            Optional<Reading> stored = readings.stream()
                    .filter(r -> r.meterId().equals(reading.meterId()) && r.takenAt().equals(reading.takenAt()))
                    .findFirst();
            if (stored.isEmpty()) {
                // cap only on a real add, so retries of stored readings stay 200/409 in a full store
                if (readings.size() >= maxReadings) {
                    throw new ReadingStoreFullException(maxReadings);
                }
                readings.add(reading);
                return ResponseEntity.status(HttpStatus.CREATED).body(reading);
            }
            if (stored.get().kwh().compareTo(reading.kwh()) == 0) {
                return ResponseEntity.ok(stored.get());
            }
            throw new ReadingConflictException(stored.get());
        }
    }

    @GetMapping("/readings")
    public List<Reading> list(@RequestParam(required = false) String meterId,
                              @RequestParam(required = false) Instant from,
                              @RequestParam(required = false) Instant to,
                              @RequestParam(defaultValue = "0") @Min(0) int page,
                              @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) {
        // Stream.sorted is stable on an ordered stream, so equal takenAt keep insertion order.
        return readings.stream()
                .filter(r -> meterId == null || r.meterId().equals(meterId))
                .filter(r -> from == null || !r.takenAt().isBefore(from))
                .filter(r -> to == null || !r.takenAt().isAfter(to))
                .sorted(Comparator.comparing(Reading::takenAt))
                .skip((long) page * size)
                .limit(size)
                .toList();
    }

    @GetMapping("/readings/count")
    public ReadingCount count(@RequestParam(required = false) String meterId) {
        if (meterId == null) {
            return new ReadingCount(readings.size());
        }
        meters.find(meterId); // throws MeterNotFoundException (404) for an unregistered meter
        return new ReadingCount(readings.stream().filter(r -> r.meterId().equals(meterId)).count());
    }

    @GetMapping("/readings/latest")
    public Reading latest(@RequestParam String meterId) {
        meters.find(meterId); // registration first: 404 meter-not-found even if readings exist under that id
        // on equal takenAt the one posted last wins, matching the end of GET /readings (spec open question 1)
        return readings.stream()
                .filter(r -> r.meterId().equals(meterId))
                .reduce((a, b) -> b.takenAt().isBefore(a.takenAt()) ? a : b)
                .orElseThrow(() -> new ReadingNotFoundException(meterId));
    }

    @GetMapping("/meters/health")
    public List<MeterHealth> health() {
        Instant now = Instant.now(); // one "now" for every meter in this response
        // registry before readings: add() checks the registry before storing, so every listed meter's earlier readings are in the snapshot
        List<Meter> registered = meters.findAll();
        Map<String, List<Reading>> byMeter = new HashMap<>();
        for (Reading r : readings) { // snapshot iterator: consistent under concurrent writes
            if (!r.takenAt().isAfter(now)) {
                byMeter.computeIfAbsent(r.meterId(), k -> new ArrayList<>()).add(r);
            }
        }
        return registered.stream()
                .map(m -> {
                    List<Reading> own = byMeter.getOrDefault(m.id(), List.of()).stream()
                            .sorted(Comparator.comparing(Reading::takenAt).reversed())
                            .toList();
                    Reading latest = own.isEmpty() ? null : own.get(0);
                    List<BigDecimal> before = own.stream().skip(1).limit(SPIKE_WINDOW).map(Reading::kwh).toList();
                    return new MeterHealth(m.id(), statuses(latest == null ? null : latest.takenAt(), now,
                            spike(latest == null ? null : latest.kwh(), before)));
                })
                .toList();
    }

    /**
     * True iff before.size() >= SPIKE_WINDOW and latest x SPIKE_WINDOW > SPIKE_FACTOR x sum(first SPIKE_WINDOW of before).
     * before holds the readings immediately before the latest, newest first. latest null -> false.
     */
    static boolean spike(BigDecimal latest, List<BigDecimal> before) {
        if (latest == null || before.size() < SPIKE_WINDOW) {
            return false;
        }
        BigDecimal sum = before.stream().limit(SPIKE_WINDOW).reduce(BigDecimal.ZERO, BigDecimal::add);
        // exact comparison without division: latest > FACTOR x mean  <=>  latest x WINDOW > FACTOR x sum
        return latest.multiply(BigDecimal.valueOf(SPIKE_WINDOW)).compareTo(SPIKE_FACTOR.multiply(sum)) > 0;
    }

    /** ["OK"] when neither applies; else ["SILENT"], ["SPIKE"] or ["SILENT", "SPIKE"], in that order. */
    static List<String> statuses(Instant latestNotAfterNow, Instant now, boolean spike) {
        List<String> result = new ArrayList<>(2);
        if (STATUS_SILENT.equals(status(latestNotAfterNow, now))) {
            result.add(STATUS_SILENT);
        }
        if (spike) {
            result.add(STATUS_SPIKE);
        }
        return result.isEmpty() ? List.of(STATUS_OK) : List.copyOf(result);
    }

    /** SILENT if latest is null or more than SILENT_AFTER before now; otherwise OK. */
    static String status(Instant latestNotAfterNow, Instant now) {
        return latestNotAfterNow == null || latestNotAfterNow.isBefore(now.minus(SILENT_AFTER))
                ? STATUS_SILENT : STATUS_OK;
    }

    @GetMapping("/meters/{id}/consumption")
    public List<DailyConsumption> consumption(@PathVariable String id,
                                              @RequestParam String from,
                                              @RequestParam String to) {
        // parameters before registration: same order as Spring's missing-parameter check (spec open question 2)
        LocalDate start = parseDate("from", from);
        LocalDate end = parseDate("to", to);
        if (start.isAfter(end)) {
            throw new InvalidQueryParameterException("from", "must not be after to");
        }
        if (ChronoUnit.DAYS.between(start, end) + 1 > MAX_RANGE_DATES) {
            throw new InvalidQueryParameterException("to", "range must not exceed " + MAX_RANGE_DATES + " dates");
        }
        meters.find(id); // throws MeterNotFoundException (404) for an unregistered meter
        Map<LocalDate, BigDecimal> sums = new HashMap<>();
        for (Reading r : readings) { // snapshot iterator: consistent under concurrent writes
            LocalDate date = LocalDate.ofInstant(r.takenAt(), ZoneOffset.UTC);
            if (r.meterId().equals(id) && !date.isBefore(start) && !date.isAfter(end)) {
                sums.merge(date, r.kwh(), BigDecimal::add);
            }
        }
        return start.datesUntil(end.plusDays(1))
                .map(d -> new DailyConsumption(d, sums.getOrDefault(d, BigDecimal.ZERO)))
                .toList();
    }

    /** Strict YYYY-MM-DD; throws InvalidQueryParameterException(field, "must be a date YYYY-MM-DD"). */
    static LocalDate parseDate(String field, String value) {
        try {
            return LocalDate.parse(value, ISO_DATE_STRICT);
        } catch (DateTimeParseException e) {
            throw new InvalidQueryParameterException(field, "must be a date YYYY-MM-DD");
        }
    }

    @GetMapping("/readings/export")
    public ResponseEntity<String> export() {
        StringBuilder csv = new StringBuilder(CSV_HEADER).append("\r\n");
        for (Reading r : readings) { // snapshot iterator: consistent under concurrent writes
            csv.append(csvField(r.meterId())).append(',')
               .append(csvField(r.takenAt().toString())).append(',')
               .append(csvField(r.kwh().toPlainString())).append("\r\n");
        }
        return ResponseEntity.ok().contentType(TEXT_CSV_UTF8).body(csv.toString());
    }

    /** RFC 4180 field: quoted iff it contains ',', '"', CR or LF; inner '"' doubled. */
    static String csvField(String raw) {
        if (raw.indexOf(',') < 0 && raw.indexOf('"') < 0 && raw.indexOf('\r') < 0 && raw.indexOf('\n') < 0) {
            return raw;
        }
        return '"' + raw.replace("\"", "\"\"") + '"';
    }

    @DeleteMapping("/readings")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteByMeter(@RequestParam String meterId) {
        synchronized (writeLock) {
            readings.removeIf(r -> r.meterId().equals(meterId));
        }
    }
}
