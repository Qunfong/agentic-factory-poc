package com.example.meter;

import java.util.List;

/** Read-only view of the stored readings, for consumers outside ReadingController (D122 4e). */
public interface ReadingSource {
    /** Snapshot of every stored reading of this meter, in no particular order; empty if none. Never null, unmodifiable. */
    List<ReadingController.Reading> readingsOf(String meterId);
}
