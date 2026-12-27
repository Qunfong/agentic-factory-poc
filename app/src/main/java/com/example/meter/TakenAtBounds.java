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
import java.time.Instant;

/** takenAt lies in [0000-01-01T00:00:00Z, 9999-12-31T23:59:59Z], both ends inclusive; null is valid. */
@Target({FIELD, PARAMETER, RECORD_COMPONENT})
@Retention(RUNTIME)
@Constraint(validatedBy = TakenAtBounds.Validator.class)
public @interface TakenAtBounds {
    String message() default "must be between 0000-01-01T00:00:00Z and 9999-12-31T23:59:59Z";
    Class<?>[] groups() default {};
    Class<? extends Payload>[] payload() default {};

    class Validator implements ConstraintValidator<TakenAtBounds, Instant> {
        static final Instant MIN = Instant.parse("0000-01-01T00:00:00Z");
        static final Instant MAX = Instant.parse("9999-12-31T23:59:59Z");

        @Override
        public boolean isValid(Instant value, ConstraintValidatorContext ctx) {
            return value == null || (!value.isBefore(MIN) && !value.isAfter(MAX));
        }
    }
}
