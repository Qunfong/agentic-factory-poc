package com.example.meter.billing;

import com.example.meter.InvalidQueryParameterException;
import com.example.meter.Meter;
import com.example.meter.MeterService;
import com.example.meter.MeterType;
import com.example.meter.ReadingSource;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.EnumSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

@RestController
public class CostController {
    /** Types priced by GET /meters/{id}/cost. */
    static final Set<MeterType> PRICED_TYPES = EnumSet.of(MeterType.ELECTRICITY, MeterType.EV_CHARGER, MeterType.SOLAR);
    /** Priced types whose amounts are credits (negated). Must be a subset of PRICED_TYPES. */
    static final Set<MeterType> CREDIT_TYPES = EnumSet.of(MeterType.SOLAR);
    static final Pattern MONTH = Pattern.compile("[0-9]{4}-(0[1-9]|1[0-2])");

    /** Money values are pre-formatted strings; kwh is a plain JSON number. */
    public record CostResponse(String meterId, String month, String tariffVersion, String currency,
                               BigDecimal kwh, String unroundedAmount, String amount, List<BandCost> bands) {}

    /** bands: day first, then night. */
    public record BandCost(String band, BigDecimal kwh, String rate, String amount) {}

    private final MeterService meters;
    private final ReadingSource readings;
    private final Tariffs tariffs;

    /** Tariffs are loaded here, not injected (proposed-tariff-file-loading, consequence for feature 2). */
    public CostController(MeterService meters, ReadingSource readings) {
        this.meters = meters;
        this.readings = readings;
        this.tariffs = Tariffs.loadFromClasspath();
    }

    @GetMapping("/meters/{id}/cost")
    public CostResponse cost(@PathVariable String id, @RequestParam String month) {
        YearMonth ym = parseMonth(month);                                   // 400
        Meter meter = meters.find(id);                                      // 404
        if (!PRICED_TYPES.contains(meter.type())) {
            throw NoTariffException.forMeterType(meter.type());            // 422
        }
        Tariffs.TariffVersion version = tariffs.versionFor(ym).orElseThrow(
                () -> NoTariffException.forMonth(ym, tariffs.versions().get(0).effectiveFrom()));
        Tariffs.Rates rates = version.rates().get(meter.type());
        if (rates == null) {
            throw NoTariffException.forMeterTypeInMonth(meter.type(), ym);
        }
        MonthlyCost.Direction direction = CREDIT_TYPES.contains(meter.type())
                ? MonthlyCost.Direction.CREDIT : MonthlyCost.Direction.CHARGE;
        MonthlyCost.Result c = MonthlyCost.calculate(ym, rates, readings.readingsOf(id), direction);
        return new CostResponse(id, ym.toString(), version.effectiveFrom().toString(), Tariffs.CURRENCY,
                MonthlyCost.energy(c.kwh()), MonthlyCost.money(c.unroundedAmount()), c.amount().toPlainString(),
                List.of(band(c.day()), band(c.night())));
    }

    private static BandCost band(MonthlyCost.BandTotal total) {
        return new BandCost(total.band().wire(), MonthlyCost.energy(total.kwh()),
                MonthlyCost.money(total.rate()), MonthlyCost.money(total.amount()));
    }

    /** Strict YYYY-MM via MONTH then YearMonth.parse; else InvalidQueryParameterException("month", "must be a month YYYY-MM"). */
    static YearMonth parseMonth(String value) {
        if (!MONTH.matcher(value).matches()) {
            throw new InvalidQueryParameterException("month", "must be a month YYYY-MM");
        }
        return YearMonth.parse(value);
    }
}
