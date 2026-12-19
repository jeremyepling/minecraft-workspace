package org.lwjgl.sdl;

public final class SDLVideo {
    public static long SDL_CreateWindow(CharSequence title, int w, int h, long flags) { return flags; }
    public static boolean SDL_ShowWindow(long window) { return false; }
    public static boolean SDL_RestoreWindow(long window) { return false; }
    public static boolean SDL_RaiseWindow(long window) { return false; }
    public static boolean SDL_SetWindowFullscreen(long window, boolean on) { return false; }
    public static boolean SDL_SetWindowMouseGrab(long window, boolean on) { return false; }
    public static boolean SDL_SetWindowKeyboardGrab(long window, boolean on) { return false; }
}
