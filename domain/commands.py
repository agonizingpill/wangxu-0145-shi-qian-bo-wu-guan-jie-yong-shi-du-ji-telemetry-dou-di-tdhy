"""CLI and HTTP command table for 湿签 · 博物馆借用湿度计遥测兜底."""
from domain import billing, cabinets, loggers, loans, schemas, rosters

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'display-cabinet': (cabinets.apply, TEAM),
    'inspect-display-cabinet': (cabinets.inspect, ALL),
    'history-display-cabinet': (cabinets.history, TEAM),
    'withdraw-display-cabinet': (cabinets.withdraw, ADMIN),
    'list-display-cabinet': (cabinets.available, ALL),
    'humidity-logger': (loggers.apply, TEAM),
    'inspect-humidity-logger': (loggers.inspect, ALL),
    'history-humidity-logger': (loggers.history, TEAM),
    'withdraw-humidity-logger': (loggers.withdraw, ADMIN),
    'list-humidity-logger': (loggers.available, ALL),
    'logger-loan': (loans.apply, TEAM),
    'inspect-logger-loan': (loans.inspect, ALL),
    'history-logger-loan': (loans.history, TEAM),
    'withdraw-logger-loan': (loans.withdraw, ADMIN),
    'list-logger-loan': (loans.available, ALL),
    'rh-contract': (schemas.apply, TEAM),
    'inspect-rh-contract': (schemas.inspect, ALL),
    'history-rh-contract': (schemas.history, TEAM),
    'withdraw-rh-contract': (schemas.withdraw, ADMIN),
    'list-rh-contract': (schemas.available, ALL),
    'rh-roster': (rosters.apply, TEAM),
    'inspect-rh-roster': (rosters.inspect, ALL),
    'history-rh-roster': (rosters.history, TEAM),
    'withdraw-rh-roster': (rosters.withdraw, ADMIN),
    'list-rh-roster': (rosters.available, ALL),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-display-cabinet',
    'history-display-cabinet',
    'withdraw-display-cabinet',
    'list-display-cabinet',
    'inspect-humidity-logger',
    'history-humidity-logger',
    'withdraw-humidity-logger',
    'list-humidity-logger',
    'logger-loan',
    'inspect-logger-loan',
    'history-logger-loan',
    'withdraw-logger-loan',
    'list-logger-loan',
    'rh-contract',
    'inspect-rh-contract',
    'history-rh-contract',
    'withdraw-rh-contract',
    'list-rh-contract',
    'rh-roster',
    'inspect-rh-roster',
    'history-rh-roster',
    'withdraw-rh-roster',
    'list-rh-roster',
})


from domain import humidity_features
OPERATIONS['read-cabinet-humidity'] = (humidity_features.online, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'read-cabinet-humidity'}


OPERATIONS['record-humidity-sample'] = (humidity_features.ingest, TEAM)
NO_REPLAY = NO_REPLAY | {'record-humidity-sample'}


OPERATIONS['post-storage-bill'] = (billing.post_storage_bill, TEAM)
OPERATIONS['settle-storage-bill'] = (billing.settle_storage_bill, TEAM)
OPERATIONS['inspect-storage-bill'] = (billing.inspect_storage_bill, ALL)
NO_REPLAY = NO_REPLAY | {'inspect-storage-bill'}
