"""
Lock duration maths, shared by the executor and the planner.

veBTC and veMEZO snap to week boundaries differently and have very different
ceilings. This lived inline in vebtc.lock_btc / vemezo.lock_mezo; it is extracted so
the unsigned tx we hand the user to sign uses byte-identical parameters to the tx the
operator would have sent. If these drift, the UI promises a duration the chain won't
honour.
"""

WEEK = 7 * 24 * 60 * 60

# veBTC caps at 4 weeks (28 days).
VEBTC_MAX_WEEKS = 4
# veMEZO caps at 208 epochs (~4 years).
VEMEZO_MAX_EPOCHS = 208


def btc_lock_duration_seconds(block_timestamp: int, duration_days: int) -> int:
    """
    Round the requested duration up to the next week boundary, then clamp to veBTC's
    4-week ceiling. Returns seconds from `block_timestamp`.
    """
    ts = int(block_timestamp)
    raw_unlock = ts + int(duration_days) * 24 * 60 * 60
    unlock_time = (raw_unlock // WEEK) * WEEK + WEEK
    return min(unlock_time - ts, VEBTC_MAX_WEEKS * WEEK)


def mezo_lock_duration_seconds(block_timestamp: int, duration_days: int) -> int:
    """
    Snap to the next epoch start (Thursday 00:00 UTC), hold for the requested number of
    whole epochs, then clamp to veMEZO's 208-epoch ceiling. Returns seconds from
    `block_timestamp`.
    """
    ts = int(block_timestamp)
    next_epoch_start = ts + (WEEK - (ts % WEEK))
    epochs_to_lock = max(1, min(round(int(duration_days) / 7), VEMEZO_MAX_EPOCHS))
    unlock_time = next_epoch_start + (epochs_to_lock - 1) * WEEK
    return min(unlock_time - ts, VEMEZO_MAX_EPOCHS * WEEK)


def effective_days(duration_seconds: int) -> float:
    """What the chain will actually honour, for UI copy."""
    return duration_seconds / 86400


def week_start(timestamp: int) -> int:
    """
    Start of the epoch containing `timestamp` — Thursday 00:00 UTC, since the Unix
    epoch itself began on a Thursday and `WEEK` divides cleanly from there.

    Mezo Earn's voting epochs use the same boundary the locks snap to, so the Voter
    logic asks this rather than keeping a second, drifting definition of "this week".
    """
    return (int(timestamp) // WEEK) * WEEK
