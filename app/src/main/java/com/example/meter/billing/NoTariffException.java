package com.example.meter.billing;

import com.example.meter.MeterType;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.web.ErrorResponseException;

import java.net.URI;
import java.time.YearMonth;

/** 422 /problems/no-tariff. Extends Spring's ErrorResponseException, so MeterProblemHandler's base class renders it unchanged. */
public class NoTariffException extends ErrorResponseException {

    private NoTariffException(String detail) {
        super(HttpStatus.UNPROCESSABLE_ENTITY, problem(detail), null);
    }

    public static NoTariffException forMeterType(MeterType type) {
        return new NoTariffException("No tariff for meter type " + type.wire());
    }

    public static NoTariffException forMonth(YearMonth month, YearMonth firstTariffMonth) {
        return new NoTariffException("No tariff for month " + month + "; the first tariff applies from " + firstTariffMonth);
    }

    public static NoTariffException forMeterTypeInMonth(MeterType type, YearMonth month) {
        return new NoTariffException("No tariff for meter type " + type.wire() + " in month " + month);
    }

    private static ProblemDetail problem(String detail) {
        ProblemDetail problem = ProblemDetail.forStatusAndDetail(HttpStatus.UNPROCESSABLE_ENTITY, detail);
        problem.setType(URI.create("/problems/no-tariff"));
        problem.setTitle("No tariff");
        return problem;
    }
}
