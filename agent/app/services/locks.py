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


# Mezo Earn's voting windows, relative to the Thursday 00:00 UTC epoch start.
# Confirmed with Matchbox: outside these the Voter reverts, and an autonomous run that
# does not check them simply fails once a week.
DISTRIBUTE_WINDOW_SECONDS = 3600      # Thu 00:00-01:00 — vote, reset and poke closed
WHITELIST_WINDOW_SECONDS = 3600       # Wed 23:00-Thu 00:00 — whitelisted NFTs only


def epoch_start(timestamp: int) -> int:
    """Alias of week_start, named for the voting side of the same boundary."""
    return week_start(timestamp)


def in_distribute_window(timestamp: int) -> bool:
    """Thursday 00:00-01:00 UTC, when vote/reset/poke revert with DistributeWindow()."""
    return (int(timestamp) - epoch_start(timestamp)) < DISTRIBUTE_WINDOW_SECONDS


def in_whitelist_window(timestamp: int) -> bool:
    """The hour before an epoch rolls, when only whitelisted NFTs may vote."""
    into_epoch = int(timestamp) - epoch_start(timestamp)
    return into_epoch >= (WEEK - WHITELIST_WINDOW_SECONDS)


def voting_blocked_reason(timestamp: int) -> str | None:
    """
    Why voting would revert right now, or None when the window is open.

    Checked before broadcasting rather than after: both windows are predictable from
    the clock, so paying gas to discover them is avoidable.
    """
    if in_distribute_window(timestamp):
        reopens = epoch_start(timestamp) + DISTRIBUTE_WINDOW_SECONDS
        return (
            "voting is closed for the epoch distribution window (Thursday 00:00-01:00 "
            f"UTC); it reopens at {reopens}"
        )
    if in_whitelist_window(timestamp):
        opens = epoch_start(timestamp) + WEEK + DISTRIBUTE_WINDOW_SECONDS
        return (
            "only whitelisted positions may vote in the hour before the epoch rolls; "
            f"the next open window starts at {opens}"
        )
    return None


def seconds_until_votable(timestamp: int) -> int:
    """How long until voting opens. Zero when it is already open."""
    ts = int(timestamp)
    if in_distribute_window(ts):
        return epoch_start(ts) + DISTRIBUTE_WINDOW_SECONDS - ts
    if in_whitelist_window(ts):
        return epoch_start(ts) + WEEK + DISTRIBUTE_WINDOW_SECONDS - ts
    return 0
