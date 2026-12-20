"""Generated sequences for FloraFauna's 1.21.1 NeoForge transfer journal."""

from random import Random


_TRANSACTION = (
    "versions/1.21.1-neoforge/target/java/net/j40climb/florafauna/"
    "platform/transfer/transaction"
)
SOURCES = tuple(
    f"{_TRANSACTION}/{name}.java"
    for name in ("Transaction", "TransactionContext", "SnapshotJournal")
)
MAIN = "net.j40climb.florafauna.platform.transfer.transaction.FloraSequence"
_MUTATIONS = ("DEPOSITLEFT", "DEPOSITRIGHT", "MOVELEFT", "MOVERIGHT")
ACTIONS = set((*_MUTATIONS, "OPEN", "NEST", "COMMIT", "ABORT"))
SCOPE = (
    "1.21.1 NeoForge transfer journal with two integer-backed FloraFauna-owned slots. "
    "Covers nested commit and rollback, original values, and commit callbacks. "
    "Live item stacks, external inventory providers, loaders and world saves are outside this case."
)


def generate(seed, steps):
    random = Random(seed)
    actions = []
    depth = 0
    for _ in range(steps):
        if depth == 0:
            choices = ("OPEN",)
        else:
            choices = (*_MUTATIONS, "COMMIT", "ABORT")
            if depth < 4:
                choices += ("NEST",)
        action = random.choice(choices)
        actions.append(action)
        if action in ("OPEN", "NEST"):
            depth += 1
        elif action in ("COMMIT", "ABORT"):
            depth -= 1
    return actions
