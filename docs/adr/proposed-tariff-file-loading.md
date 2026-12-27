# Proposed: the tariff file is parsed with SnakeYAML's safe loader and loaded by the controller that serves it, not by a separate bean

- **Status:** Proposed (spec writer, F163); to be accepted at the plan gate
- **Modules:** `com.example.meter.billing` (`Tariffs`, `TariffController`), `app/src/main/resources/tariffs.yaml`
- **Builds on:** [proposed-tariff-file](proposed-tariff-file.md) (what the file is), [D122](../design/D122/design.md)

## Context

[proposed-tariff-file](proposed-tariff-file.md) settles *that* tariffs are a YAML file with quoted decimal rates, validated at startup. Two questions remain, and later features would have to undo the answers:

1. **How the YAML is read.** That ADR requires that "no YAML float parsing touches a rate" and that an unquoted rate is an error. Spring Boot's own YAML loading (`@ConfigurationProperties`, `YamlPropertySourceLoader`) turns every scalar into a string *after* SnakeYAML resolved it, so `0.30` and `"0.30"` look alike (`"0.3"` and `"0.30"`) and the quoted-string rule cannot be checked. `jackson-dataformat-yaml` is not on the classpath (adding it changes `app/pom.xml`, a protected change).
2. **Who holds the parsed tariffs.** The natural Spring shape is a `@Component Tariffs` injected into `TariffController`. However, four protected tests (`FieldValidationProblemTest`, `GlobalValidationProblemTest`, `OverviewPageTest`, `UnregisteredMeterReadingTest`) use a bare `@WebMvcTest`, which loads every `@Controller` but no plain `@Component`. An injected `Tariffs` bean would stop those tests from starting, and no factory role may edit them (the D68 failure class).

## Decision

1. `Tariffs.parse` uses SnakeYAML directly (already on the classpath through `spring-boot-starter`) with `SafeConstructor` and `allowDuplicateKeys=false`. It checks the *resolved* type: a rate and an `effectiveFrom` must be a `String`, so a plain `0.30` (resolved to `Double`) is rejected before any number is built. A rate becomes a `BigDecimal` only from its original text.
2. `TariffController` has a single no-argument constructor that calls `Tariffs.loadFromClasspath()`. The parsed `Tariffs` is an immutable value held by the controller, not a Spring bean. Startup fails because the controller bean cannot be constructed. The parsing and validation stay in `Tariffs` (pure, unit-tested with inline YAML), not in the controller.

## Alternatives

1. **`@ConfigurationProperties` bound from `tariffs.yaml`.** Idiomatic Spring, with free bean-validation annotations. But the original scalar type is lost, so "written as a string" cannot be enforced. It is also a plain bean that the bare slices would not load.
2. **`@Component Tariffs` injected into the controller.** Cleanest wiring, but it breaks four protected tests. This would be the right shape once those tests are narrowed to named controllers (a maintainer change).
3. **`ObjectProvider<Tariffs>` in the controller.** The slices would start, but `GET /tariffs` would fail at request time in those slices. Wiring that is optional just for tests hides a missing bean in production too.
4. **Jackson YAML (`jackson-dataformat-yaml`).** It maps the YAML straight to records, but needs a new dependency in `app/pom.xml`, and its float handling would still need the same type check.
5. **A static, lazily loaded singleton.** No constructor wiring, but global state that tests cannot reset, and loading would no longer be tied to startup.

## Consequences

- No `app/pom.xml` change, and no existing test changes.
- The four bare-`@WebMvcTest` slices now also parse the real `tariffs.yaml`. If the file is broken, they fail as well, which matches the app not starting.
- Tests cannot inject a different tariff set into `TariffController`. Behaviour on bad files is tested on `Tariffs.parse` instead. Feature 2's `CostController` faces the same constraint. It either loads `Tariffs` the same way (parsing twice at startup is cheap) or the maintainer narrows the four slices first, after which alternative 2 replaces this decision.
- The code uses SnakeYAML as an undeclared transitive dependency. A Boot upgrade that dropped it would fail compilation loudly.

## Re-evaluation triggers

- The four bare `@WebMvcTest` slices are narrowed to named controllers. Then move to an injected `Tariffs` bean.
- A second consumer of tariffs appears outside a controller (for example, a scheduled job).
- `jackson-dataformat-yaml` or another YAML library is added for another reason.
