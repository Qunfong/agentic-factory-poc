package com.example.meter;

import static java.lang.annotation.ElementType.FIELD;
import static java.lang.annotation.ElementType.PARAMETER;
import static java.lang.annotation.ElementType.RECORD_COMPONENT;
import static java.lang.annotation.RetentionPolicy.RUNTIME;

import jakarta.validation.Constraint;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;
import jakarta.validation.Payload;
import java.lang.annotation.Retention;
import java.lang.annotation.Target;
import java.math.BigDecimal;

/** kwh has at most 12 integer digits and at most 30 decimal places; null is valid (@NotNull covers it). */
@Target({FIELD, PARAMETER, RECORD_COMPONENT})
@Retention(RUNTIME)
@Constraint(validatedBy = KwhBounds.Validator.class)
public @interface KwhBounds {
    int INTEGER_DIGITS = 12;
    int FRACTION_DIGITS = 30;

    String message() default "must have at most 12 integer digits and 30 decimal places";
    Class<?>[] groups() default {};
    Class<? extends Payload>[] payload() default {};

    class Validator implements ConstraintValidator<KwhBounds, BigDecimal> {
        @Override
        public boolean isValid(BigDecimal value, ConstraintValidatorContext ctx) {
            if (value == null) {
                return true;
            }
            // long arithmetic: precision - scale overflows int for 1e2147483647 (the @Digits bug)
            long integerDigits = Math.max(0L, (long) value.precision() - value.scale());
            long fractionDigits = Math.max(0, value.scale());
            return integerDigits <= INTEGER_DIGITS && fractionDigits <= FRACTION_DIGITS;
        }
    }
}
