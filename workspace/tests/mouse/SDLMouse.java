package org.lwjgl.sdl;

public final class SDLMouse {
    public static boolean SDL_SetWindowRelativeMouseMode(long window, boolean on) { return false; }
    public static boolean SDL_CaptureMouse(boolean on) { return false; }
    public static boolean SDL_WarpMouseGlobal(float x, float y) { return false; }
    public static void SDL_WarpMouseInWindow(long window, float x, float y) { throw new AssertionError("warp"); }
}
