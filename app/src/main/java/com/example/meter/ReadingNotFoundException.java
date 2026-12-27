package com.example.meter;

public class ReadingNotFoundException extends RuntimeException {
    public ReadingNotFoundException(String meterId) {
        super("Meter '" + meterId + "' has no readings");
    }
}
