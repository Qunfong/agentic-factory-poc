package com.example.meter;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/meters")
public class MeterController {

    // "health" would collide with GET /meters/health; (?s) and \z keep every other id (also with line breaks) valid
    public record RegisterMeterRequest(@NotBlank
                                       @Size(max = 64, message = "must be at most 64 characters")
                                       @Pattern(regexp = "(?s)(?!health\\z).*", message = "is reserved")
                                       String id,
                                       @NotNull MeterType type) {}

    public record MeterResponse(String id, MeterType type, String unit) {
        static MeterResponse from(Meter meter) {
            return new MeterResponse(meter.id(), meter.type(), meter.unit());
        }
    }

    private final MeterService service;

    public MeterController(MeterService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public MeterResponse register(@Valid @RequestBody RegisterMeterRequest request) {
        return MeterResponse.from(service.register(request.id(), request.type()));
    }

    @GetMapping
    public List<MeterResponse> list() {
        return service.findAll().stream().map(MeterResponse::from).toList();
    }

    @GetMapping("/{id}")
    public MeterResponse get(@PathVariable String id) {
        return MeterResponse.from(service.find(id));
    }
}
