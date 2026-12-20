package net.j40climb.workbench.sequences;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import net.j40climb.toolkit.input.TapHoldGesture;
import net.j40climb.toolkit.input.TapHoldGesture.Action;

public final class HammerSequence {
    private enum Input {
        PRESS, RELEASE, LATERELEASE, CLICK, DOUBLECLICK, REPEAT, SAMPLE,
        WAITNEAR, WAITEDGE, WAITPAST, HOLDEARLY, HOLDEDGE, HOLDPAST, RESET;

        boolean allowed(boolean down) {
            return switch (this) {
                case PRESS, CLICK, DOUBLECLICK -> !down;
                case RELEASE, LATERELEASE, REPEAT -> down;
                default -> true;
            };
        }

        boolean downAfter(boolean down) {
            return switch (this) {
                case PRESS -> true;
                case RELEASE, LATERELEASE, RESET -> false;
                default -> down;
            };
        }

        int elapsed() {
            return switch (this) {
                case WAITNEAR -> 249;
                case WAITEDGE -> 250;
                case WAITPAST -> 251;
                case HOLDEARLY -> 299;
                case HOLDEDGE, LATERELEASE -> 300;
                case HOLDPAST -> 301;
                default -> 0;
            };
        }

        int clicks() {
            return switch (this) {
                case CLICK, PRESS, REPEAT -> 1;
                case DOUBLECLICK -> 2;
                default -> 0;
            };
        }
    }

    // Model the contract as a tap deadline and a physical press. A second press
    // claims the pending tap immediately, even if that press ends in a hold.
    private static final class ExpectedGesture {
        private Long tapDeadline;
        private long pressedAt;
        private boolean secondPress;
        private boolean holdReported;

        List<Action> sample(long now, boolean wasDown, boolean down, int clicks) {
            List<Action> expected = new ArrayList<>();
            if (tapDeadline != null && now > tapDeadline) {
                expected.add(Action.TAP);
                tapDeadline = null;
            }
            if (down) {
                if (!wasDown) {
                    pressedAt = now;
                    secondPress = tapDeadline != null;
                    tapDeadline = null;
                    holdReported = false;
                }
                if (!holdReported && now >= pressedAt + 300) {
                    expected.add(Action.HOLD);
                    holdReported = true;
                }
            } else {
                if (wasDown && now < pressedAt + 300) {
                    if (secondPress) expected.add(Action.DOUBLE_TAP);
                    else tapDeadline = now + 250;
                }
                for (int click = 0; click < clicks; click++) {
                    if (tapDeadline != null) {
                        expected.add(Action.DOUBLE_TAP);
                        tapDeadline = null;
                    } else {
                        tapDeadline = now + 250;
                    }
                }
            }
            return expected;
        }
    }

    public static void main(String[] args) throws IOException {
        try (var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            String line;
            while ((line = input.readLine()) != null) {
                System.out.println(check(line));
            }
        }
    }

    private static String check(String line) {
        if (line.isEmpty()) return "INVALID";
        List<Input> sequence = new ArrayList<>();
        boolean down = false;
        for (String token : line.split(",", -1)) {
            Input input;
            try {
                input = Input.valueOf(token);
            } catch (IllegalArgumentException invalid) {
                return "INVALID";
            }
            if (!input.allowed(down)) return "INVALID";
            sequence.add(input);
            down = input.downAfter(down);
        }

        var gesture = new TapHoldGesture();
        var expectedGesture = new ExpectedGesture();
        down = false;
        long now = 0;
        for (Input input : sequence) {
            boolean wasDown = down;
            down = input.downAfter(down);
            now += input.elapsed();
            if (input == Input.RESET) {
                gesture.reset();
                expectedGesture = new ExpectedGesture();
            } else {
                List<Action> actual = new ArrayList<>();
                List<Action> expected = expectedGesture.sample(now, wasDown, down, input.clicks());
                gesture.update(down, input.clicks(), now, actual::add);
                if (!expected.equals(actual)) {
                    return "FAIL:" + label(input) + "-expected-" + labels(expected) + "-got-" + labels(actual);
                }
            }
            if (gesture.isDown() != down) return "FAIL:" + label(input) + "-press-state";
        }
        return "PASS";
    }

    private static String labels(List<Action> actions) {
        return actions.isEmpty() ? "none" : String.join("-", actions.stream().map(HammerSequence::label).toList());
    }

    private static String label(Enum<?> value) {
        return value.name().toLowerCase(Locale.ROOT).replace('_', '-');
    }
}
