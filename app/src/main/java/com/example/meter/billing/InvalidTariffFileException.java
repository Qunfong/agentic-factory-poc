package com.example.meter.billing;

/** The tariff file is invalid; the message names the file and the entry. Thrown at startup only. */
public class InvalidTariffFileException extends IllegalStateException {
    public InvalidTariffFileException(String message) {
        super(message);
    }
}
