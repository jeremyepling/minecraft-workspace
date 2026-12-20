package net.j40climb.frenchies.common.entity.frenchie.logistics;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** Runs the live pickup retry policy with two fixed loose-item identities. */
public final class FrenchiesSequence {
    private enum Action {
        TARGETA, TARGETB, SCAN, WAIT, WAITLONG, NUDGE, APPROACH, STALL, ABANDON
    }

    private enum Item {
        A(1), B(2);

        private final UUID id;

        Item(long number) {
            id = new UUID(0, number);
        }
    }

    private final PickupAttempts attempts = new PickupAttempts();
    private final long[] stalledAt = {-100, -100};
    private long tick;
    private Item target;
    private long lastProgress;
    // Use exact eighth-block units and stop at two blocks, outside pickup range.
    private int distance;
    private int nudgeRemainder;
    private String firstFailure;

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = input.readLine()) != null;) {
            System.out.println(new FrenchiesSequence().run(line));
        }
    }

    private String run(String line) {
        for (String token : line.split(",", -1)) {
            Action action;
            try {
                action = Action.valueOf(token);
            } catch (IllegalArgumentException e) {
                return "INVALID";
            }
            // Keep validating later actions after recording the first mismatch.
            // A reduced sequence with an illegal suffix cannot reproduce it.
            if (!step(action)) return "INVALID";
        }
        return firstFailure == null ? "PASS" : "FAIL:" + firstFailure;
    }

    private boolean step(Action action) {
        if (target == null) {
            switch (action) {
                case TARGETA, TARGETB -> {
                    Item selected = action == Action.TARGETA ? Item.A : Item.B;
                    if (!eligible(selected)) return false;
                    scan();
                    target = selected;
                    distance = 160;
                    nudgeRemainder = 0;
                    lastProgress = tick;
                    sample(0);
                }
                case SCAN -> scan();
                case WAIT -> tick += 10;
                case WAITLONG -> tick += 100;
                default -> { return false; }
            }
        } else {
            switch (action) {
                case NUDGE, APPROACH -> {
                    int moved = action == Action.NUDGE ? 1 : 2;
                    if (distance - moved < 16) return false;
                    tick += 10;
                    sample(moved);
                }
                case STALL -> {
                    while (target != null) {
                        tick += 10;
                        sample(0);
                    }
                }
                case ABANDON -> target = null;
                default -> { return false; }
            }
        }
        return true;
    }

    private boolean eligible(Item item) {
        return tick - stalledAt[item.ordinal()] >= 100;
    }

    private void scan() {
        if (firstFailure != null) return;
        attempts.startSearch(tick);
        for (Item item : Item.values()) {
            boolean expected = eligible(item);
            if (attempts.available(item.id) != expected) {
                firstFailure = expected ? "eligible-item-unavailable" : "stalled-item-retried-early";
                return;
            }
        }
    }

    private void sample(int moved) {
        distance -= moved;
        nudgeRemainder += moved;
        if (nudgeRemainder >= 2) {
            lastProgress = tick;
            nudgeRemainder = 0;
        }
        boolean withinBudget = tick - lastProgress < 60;
        if (firstFailure == null && attempts.keepTrying(target.id, distance / 8.0, tick) != withinBudget) {
            firstFailure = withinBudget ? "detour-stopped-early" : "detour-kept-stalled-target";
        }
        if (!withinBudget) {
            stalledAt[target.ordinal()] = tick;
            target = null;
        }
    }
}
