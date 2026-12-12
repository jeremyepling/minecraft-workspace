package org.lwjgl.glfw;

import java.util.HashMap;
import java.util.Map;

/** Stand-in for the native boundary. No test touches the real window manager or cursor. */
public final class GLFW {
    static final Map<Integer, Integer> hints = new HashMap<>();
    static int calls;
    public static void glfwWindowHint(int hint, int value) { hints.put(hint, value); }
    public static long nglfwCreateWindow(int w, int h, long title, long monitor, long share) { return monitor; }
    public static void glfwShowWindow(long window) { calls++; }
    public static void glfwFocusWindow(long window) { calls++; }
    public static void glfwSetWindowMonitor(long window, long monitor, int x, int y, int w, int h, int hz) { calls++; }
    public static void glfwSetInputMode(long window, int mode, int value) { calls++; }
    public static void glfwSetCursorPos(long window, double x, double y) { calls++; }

    public static void main(String[] args) {
        boolean hidden = args[0].equals("hidden");
        boolean capture = args[0].equals("capture");
        long monitor = nglfwCreateWindow(800, 600, 0L, 23L, 0L);
        if (monitor != (capture ? 23L : 0L)) throw new AssertionError("fullscreen");
        if (!capture) {
            for (int hint : new int[]{0x20001, 0x20009, 0x2000C}) {
                if (hints.get(hint) != 0) throw new AssertionError("focus or centering");
            }
            if (hidden != hints.containsKey(0x20004)) throw new AssertionError("visibility");
        }
        glfwShowWindow(1);
        glfwFocusWindow(1);
        glfwSetWindowMonitor(1, 1, 0, 0, 800, 600, 60);
        glfwSetCursorPos(1, 200, 300);
        glfwSetInputMode(1, 0x33001, 0x34003);
        glfwSetInputMode(1, 0x33005, 1);
        if (calls != (capture ? 6 : hidden ? 0 : 1)) throw new AssertionError("native calls " + calls);
        glfwSetInputMode(1, 0x33002, 1);
        if (calls != (capture ? 7 : hidden ? 1 : 2)) throw new AssertionError("unrelated input blocked");
        System.out.println("PASS " + args[0]);
    }
}
