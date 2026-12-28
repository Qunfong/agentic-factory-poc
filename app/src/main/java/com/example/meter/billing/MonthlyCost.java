package com.example.meter.billing;

import com.example.meter.ReadingController;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.DayOfWeek;
import java.time.Instant;
import java.time.LocalTime;
import java.time.YearMonth;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Collection;

/** Pure monthly-cost calculation. No binary floating point, no Spring. */
public final class MonthlyCost {
    public static final ZoneId ZONE = ZoneId.of("Europe/Amsterdam");
    static final LocalTime NIGHT_START = LocalTime.of(23, 0);   // inclusive
    static final LocalTime NIGHT_END = LocalTime.of(7, 0);      // exclusive

    public enum Band {
        DAY, NIGHT;

        public String wire() {
            return this == DAY ? "day" : "night";
        }
    }

    /** kwh and amount are exact (unrounded); rate as in the tariff. */
    public record BandTotal(Band band, BigDecimal kwh, BigDecimal rate, BigDecimal amount) {}

    /** kwh and unroundedAmount exact; amount = unroundedAmount rounded HALF_UP to scale 2. */
    public record Result(BigDecimal kwh, BigDecimal unroundedAmount, BigDecimal amount, BandTotal day, BandTotal night) {}

    private MonthlyCost() {
    }

    /** Calendar month of t in ZONE. */
    public static YearMonth localMonth(Instant t) {
        return YearMonth.from(t.atZone(ZONE));
    }

    /** NIGHT iff the local day in ZONE is SATURDAY or SUNDAY, or local time >= NIGHT_START or < NIGHT_END. */
    public static Band band(Instant t) {
        ZonedDateTime local = t.atZone(ZONE);
        DayOfWeek day = local.getDayOfWeek();
        LocalTime time = local.toLocalTime();
        boolean night = day == DayOfWeek.SATURDAY || day == DayOfWeek.SUNDAY
                || !time.isBefore(NIGHT_START) || time.isBefore(NIGHT_END);
        return night ? Band.NIGHT : Band.DAY;
    }

    /** Sign of the amounts. kwh and rate are never negated. */
    public enum Direction {
        CHARGE, CREDIT;

        /** CHARGE: value unchanged; CREDIT: value.negate() (BigDecimal has no -0, so zero stays "0.00"). */
        BigDecimal apply(BigDecimal value) {
            return this == CREDIT ? value.negate() : value;
        }
    }

    /** Same as calculate(month, rates, readings, Direction.CHARGE). */
    public static Result calculate(YearMonth month, Tariffs.Rates rates, Collection<ReadingController.Reading> readings) {
        return calculate(month, rates, readings, Direction.CHARGE);
    }

    /**
     * Keeps readings with localMonth(takenAt) == month and sums kwh and kwh x rate per band, exactly.
     * Band amount = direction.apply(kwh x rate); kwh and rate stay positive.
     * unroundedAmount = day.amount + night.amount; amount = unroundedAmount.setScale(2, HALF_UP),
     * so a half cent goes away from zero for charges and credits.
     */
    public static Result calculate(YearMonth month, Tariffs.Rates rates,
                                   Collection<ReadingController.Reading> readings, Direction direction) {
        BigDecimal dayKwh = BigDecimal.ZERO;
        BigDecimal nightKwh = BigDecimal.ZERO;
        for (ReadingController.Reading r : readings) {
            if (!localMonth(r.takenAt()).equals(month)) {
                continue;
            }
            if (band(r.takenAt()) == Band.DAY) {
                dayKwh = dayKwh.add(r.kwh());
            } else {
                nightKwh = nightKwh.add(r.kwh());
            }
        }
        // sum of kwh x rate equals (sum of kwh) x rate exactly, since BigDecimal add and multiply are exact
        BandTotal day = new BandTotal(Band.DAY, dayKwh, rates.day(), direction.apply(dayKwh.multiply(rates.day())));
        BandTotal night = new BandTotal(Band.NIGHT, nightKwh, rates.night(),
                direction.apply(nightKwh.multiply(rates.night())));
        BigDecimal unrounded = day.amount().add(night.amount());
        return new Result(dayKwh.add(nightKwh), unrounded, unrounded.setScale(2, RoundingMode.HALF_UP), day, night);
    }

    /** Wire form of an exact money value: plain, trailing zeros stripped, but at least 2 decimals ("3.00", "0.0225", "4.05"). */
    static String money(BigDecimal value) {
        BigDecimal stripped = value.stripTrailingZeros();
        return (stripped.scale() < 2 ? stripped.setScale(2) : stripped).toPlainString();
    }

    /** Wire form of energy: trailing zeros stripped, scale never negative (15, not 1.5E+1 or 15.000; 0, not 0E-30). */
    static BigDecimal energy(BigDecimal value) {
        BigDecimal stripped = value.stripTrailingZeros();
        return stripped.scale() < 0 ? stripped.setScale(0) : stripped;
    }
}
