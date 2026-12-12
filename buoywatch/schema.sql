-- Safe to run again and again: it only creates what is missing.

CREATE TABLE IF NOT EXISTS readings (
    buoy_id            text             NOT NULL,
    measured_at        timestamptz      NOT NULL,
    wave_height_m      double precision,
    wave_max_m         double precision,
    wind_speed_ms      double precision,
    wind_gust_ms       double precision,
    wind_direction_deg double precision,
    air_temp_c         double precision,
    water_temp_c       double precision,
    PRIMARY KEY (buoy_id, measured_at)
);

-- One row per buoy per check, so we can tell a silent buoy from a check that failed.
CREATE TABLE IF NOT EXISTS collector_runs (
    id              bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    buoy_id         text        NOT NULL,
    started_at      timestamptz NOT NULL,
    finished_at     timestamptz NOT NULL,
    ok              boolean     NOT NULL,
    rows_received   integer     NOT NULL,
    values_rejected integer     NOT NULL,
    error           text
);

CREATE INDEX IF NOT EXISTS collector_runs_by_buoy ON collector_runs (buoy_id, started_at DESC);
