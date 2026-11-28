"""All simulation constants in one place."""

SEED = 42

# Simulation timing
SIM_DURATION_S = 300
DRAIN_TIME_S = 5.0

# Traffic
ROUTINE_INTERVAL_S = 60.0   # one reading per minute, as in the original design (project_prompt.md)
ROUTINE_INTERVAL_HIGH_LOAD_S = 5.0  # secondary higher-load comparison
ALARM_PROB_PER_S = 0.01
ALARM_DEADLINE_S = 2.0

# Radio / MAC
TX_TIME_MS = 20
BACKOFF_MS = 10
MAX_ATTEMPTS = 4

# MRHOF
MRHOF_CHECK_INTERVAL_S = 10.0
HYSTERESIS = 1.5
ETX_EWMA_ALPHA = 0.3
INITIAL_LINK_ETX = 2.0
DIO_BURST_SIZE = 3

# Local unreachability
UNREACHABLE_THRESHOLD = 3
RECOVERY_PROBE_INTERVAL_S = 30.0

# Probing
PROBE_INTERVAL_S = 15.0
PROBE_COST_UNITS = 1

# Battery
INITIAL_BATTERY = 5000
TX_COST = 1
DIO_COST = 1
RX_COST = 0

# MQTT
BROKER = "localhost"
PORT = 1883