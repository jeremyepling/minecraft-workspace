package net.j40climb.florafauna.platform.transfer.transaction;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Deque;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.SequencedSet;

public final class FloraSequence {
    private enum Action {
        OPEN, NEST, DEPOSITLEFT, DEPOSITRIGHT, MOVELEFT, MOVERIGHT, COMMIT, ABORT
    }

    private enum EventType { RESTORE, NOTIFY }

    private record Event(EventType type, int slot, int original) {}

    // The two holders keep the actual state. Production captures, restores, and
    // commits their snapshots via the journal's normal callbacks.
    private static final class Slot extends SnapshotJournal<Integer> {
        private final int id;
        private final List<Event> events;
        private int amount;

        Slot(int id, int amount, List<Event> events) {
            this.id = id;
            this.amount = amount;
            this.events = events;
        }

        void change(int delta, Transaction transaction) {
            updateSnapshots(transaction);
            amount += delta;
        }

        @Override
        protected Integer createSnapshot() {
            return amount;
        }

        @Override
        protected void revertToSnapshot(Integer original) {
            amount = original;
            events.add(new Event(EventType.RESTORE, id, original));
        }

        @Override
        protected void onRootCommit(Integer original) {
            events.add(new Event(EventType.NOTIFY, id, original));
        }
    }

    // The oracle saves both holder amounts at each opening. First write order
    // is tracked separately to check notification and restoration order.
    private record Savepoint(int[] amounts, SequencedSet<Integer> written) {
        Savepoint(int[] amounts) {
            this(amounts.clone(), new LinkedHashSet<>());
        }

        void write(int slot, int[] amounts, int delta) {
            amounts[slot] += delta;
            written.add(slot);
        }
    }

    public static void main(String[] args) throws IOException {
        try (var input = new BufferedReader(new InputStreamReader(System.in))) {
            for (String line; (line = input.readLine()) != null;) {
                try {
                    System.out.println(run(line));
                } catch (RuntimeException failure) {
                    System.out.println("FAIL:transaction-exception");
                }
            }
        }
    }

    private static String run(String line) {
        Action[] actions;
        try {
            actions = Arrays.stream(line.split(",", -1)).map(Action::valueOf).toArray(Action[]::new);
        } catch (IllegalArgumentException invalidAction) {
            return "INVALID";
        }

        int depth = 0;
        for (Action action : actions) {
            if (action == Action.OPEN ? depth != 0 : depth == 0) {
                return "INVALID";
            }
            switch (action) {
                case OPEN, NEST -> depth++;
                case COMMIT, ABORT -> depth--;
                default -> { }
            }
        }

        Deque<Transaction> transactions = new ArrayDeque<>();
        Deque<Savepoint> savepoints = new ArrayDeque<>();
        List<Event> events = new ArrayList<>();
        List<Event> expectedEvents = new ArrayList<>();
        int[] balances = {4, 4};
        Slot[] slots = {new Slot(0, 4, events), new Slot(1, 4, events)};

        for (Action action : actions) {
            switch (action) {
                case OPEN -> {
                    transactions.push(Transaction.openRoot());
                    savepoints.push(new Savepoint(balances));
                }
                case NEST -> {
                    transactions.push(Transaction.open(transactions.element()));
                    savepoints.push(new Savepoint(balances));
                }
                case DEPOSITLEFT, DEPOSITRIGHT -> {
                    int destination = action == Action.DEPOSITLEFT ? 0 : 1;
                    slots[destination].change(1, transactions.element());
                    savepoints.element().write(destination, balances, 1);
                }
                case MOVELEFT, MOVERIGHT -> {
                    int destination = action == Action.MOVELEFT ? 0 : 1;
                    int source = 1 - destination;
                    if (slots[source].amount > 0) {
                        slots[source].change(-1, transactions.element());
                        slots[destination].change(1, transactions.element());
                    }
                    if (balances[source] > 0) {
                        savepoints.element().write(source, balances, -1);
                        savepoints.element().write(destination, balances, 1);
                    }
                }
                case COMMIT -> {
                    transactions.pop().commit();
                    Savepoint committed = savepoints.pop();
                    if (savepoints.isEmpty()) {
                        for (int slot : committed.written()) {
                            expectedEvents.add(new Event(EventType.NOTIFY, slot, committed.amounts()[slot]));
                        }
                    } else {
                        savepoints.element().written().addAll(committed.written());
                    }
                }
                case ABORT -> {
                    transactions.pop().close();
                    Savepoint aborted = savepoints.pop();
                    balances = aborted.amounts();
                    for (int slot : aborted.written().reversed()) {
                        expectedEvents.add(new Event(EventType.RESTORE, slot, balances[slot]));
                    }
                }
            }
            for (Slot slot : slots) {
                if (slot.amount != balances[slot.id]) {
                    return action == Action.ABORT ? "FAIL:rollback-balance" : "FAIL:slot-balance";
                }
            }
            if (!events.equals(expectedEvents)) {
                return switch (action) {
                    case COMMIT -> transactions.isEmpty() ? "FAIL:commit-callback" : "FAIL:early-commit-callback";
                    case ABORT -> "FAIL:rollback-callback";
                    default -> "FAIL:early-callback";
                };
            }
            events.clear();
            expectedEvents.clear();
        }
        return "PASS";
    }
}
