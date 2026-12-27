### Problem or question

Operators notice too late that a meter stopped reporting or suddenly uses far more than usual. How should the service signal silent and unusual meters?

### Context

The proposal is drawn in `docs/design/inputs/meter-health.png`. Read that picture first: it is part of this idea and holds the rules and constraints. It touches the meter registry, the reading store and the HTTP API.

### Your own hunch (optional)

Keep it small. Split it into features that can each ship on their own.
