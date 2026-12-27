package com.example.meter;

/** A new reading would exceed meter.limits.max-readings; mapped to 507 /problems/store-full. */
public class ReadingStoreFullException extends RuntimeException {
    private final int maxReadings;

    public ReadingStoreFullException(int maxReadings) {
        super("The reading store holds the maximum of " + maxReadings + " readings; delete readings to free room");
        this.maxReadings = maxReadings;
    }

    public int maxReadings() {
        return maxReadings;
    }
}
