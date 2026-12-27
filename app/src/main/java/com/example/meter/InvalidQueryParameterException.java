package com.example.meter;

/** A query parameter is malformed or breaks a rule across parameters; mapped to 400 /problems/validation-failed. */
public class InvalidQueryParameterException extends RuntimeException {
    private final FieldError error;

    public InvalidQueryParameterException(String field, String message) {
        super(field + " " + message);
        this.error = new FieldError(field, message);
    }

    public FieldError error() {
        return error;
    }
}
