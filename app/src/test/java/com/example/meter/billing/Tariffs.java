// factory-test-stub
package com.example.meter.billing;

import com.example.meter.MeterType;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;

public final class Tariffs {
    public record TariffVersion(YearMonth effectiveFrom, Map<MeterType, Rates> rates) {}
    public record Rates(BigDecimal day, BigDecimal night) {}

    public static Tariffs parse(String yaml, String source) {
        throw new UnsupportedOperationException("Tariffs not implemented");
    }

    public static Tariffs loadFromClasspath() {
        throw new UnsupportedOperationException("Tariffs not implemented");
    }

    public List<TariffVersion> versions() {
        throw new UnsupportedOperationException("Tariffs not implemented");
    }
}
