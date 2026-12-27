package com.example.meter;

/** A reading with the same meterId and takenAt but a different kwh is already stored; mapped to 409 /problems/reading-conflict. */
public class ReadingConflictException extends RuntimeException {
    private final ReadingController.Reading stored;

    public ReadingConflictException(ReadingController.Reading stored) {
        super("Meter '" + stored.meterId() + "' already has a reading at " + stored.takenAt()
                + " with a different kwh");
        this.stored = stored;
    }

    public ReadingController.Reading stored() {
        return stored;
    }
}
